"""OpenAI model adapter with bounded requests and safe public errors."""

import json
import queue
import threading
import time

from openai import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    RateLimitError,
)
from openai.types.chat import ChatCompletion

from sleeplens.config import Settings
from sleeplens.request_budget import BudgetError, RequestBudget


class ModelError(RuntimeError):
    """Safe public error: never display raw API bodies, headers or credentials."""


class ModelNotConfigured(ModelError):
    """No API key on this server, so every model answer will fail until one is set."""


def _response_input(messages):
    """Replay the app's conversation as stateless Responses API items."""
    items = []
    for message in messages:
        if message["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": message["tool_call_id"],
                          "output": message["content"]})
            continue
        if message.get("content"):
            items.append({"role": message["role"], "content": message["content"]})
        for call in message.get("tool_calls") or []:
            items.append({"type": "function_call", "call_id": call["id"],
                          "name": call["function"]["name"], "arguments": call["function"]["arguments"]})
    return items


def _completion(response):
    """Keep the agent's existing message and usage interface at this boundary."""
    if response.status not in {"completed", "incomplete"}:
        raise ModelError("OpenAI 未完成本次响应；本次未自动重试。")
    content, calls = [], []
    for item in response.output:
        if item.type == "function_call":
            calls.append({"id": item.call_id, "type": "function",
                          "function": {"name": item.name, "arguments": item.arguments}})
        elif item.type == "message":
            for part in item.content:
                if part.type == "output_text":
                    content.append(part.text)
                elif part.type == "refusal":
                    content.append(part.refusal)
    message = {"role": "assistant", "content": "\n".join(content) or None}
    if calls:
        message["tool_calls"] = calls
    usage = response.usage
    return ChatCompletion(
        id=response.id, object="chat.completion", created=int(response.created_at), model=response.model,
        choices=[{"index": 0, "message": message,
                  "finish_reason": "length" if response.status == "incomplete" else "tool_calls" if calls else "stop"}],
        usage={"prompt_tokens": usage.input_tokens, "completion_tokens": usage.output_tokens,
               "total_tokens": usage.total_tokens} if usage else None,
    )


class OpenAIClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._budget = RequestBudget(settings.budget_db, request_limit=settings.request_limit, max_concurrent=settings.max_concurrent)
        # No implicit retries: keep model spending bounded.
        self.client = OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=settings.timeout_seconds,
            max_retries=0,
        )

    def complete(self, messages: list[dict], tools: list[dict], timeout: float):
        deadline = time.monotonic() + min(timeout, self.settings.timeout_seconds)
        if timeout <= 0:
            raise ModelError("本轮剩余时间不足，未发送模型请求。")
        if len(json.dumps({"messages": messages, "tools": tools}, ensure_ascii=False)) > self.settings.max_input_chars:
            raise ModelError("对话内容超过服务输入上限，请清空历史后重试。")
        budget = getattr(self, "_budget", None)  # __new__ is used only by offline adapter fixtures.
        try:
            reservation = budget.reserve() if budget else None
        except BudgetError as exc:
            raise ModelError(str(exc)) from None
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            if budget:
                budget.finish(reservation, "not_sent_deadline")
            raise ModelError("等待服务额度时已超时，未发送模型请求。")
        result_queue = queue.Queue(maxsize=1)
        expired = threading.Event()

        def request():
            status = "error"
            outcome = None
            try:
                if expired.is_set() or time.monotonic() >= deadline:
                    status = "not_sent_deadline"
                    return
                tool_options = {"tools": [{"type": "function", **tool["function"], "strict": False}
                                          for tool in tools], "tool_choice": "auto"} if tools else {}
                response = self.client.responses.create(
                    model=self.settings.model, input=_response_input(messages), **tool_options,
                    max_output_tokens=1200, reasoning={"effort": "none"},
                    store=False, timeout=max(.001, deadline-time.monotonic()))
                status = "completed_after_timeout" if expired.is_set() else "completed"
                outcome = (True, _completion(response))
            except Exception as exc:
                outcome = (False, exc)
            finally:
                if budget:
                    budget.finish(reservation, status)
                if outcome is not None:
                    result_queue.put(outcome)

        threading.Thread(target=request, daemon=True, name="sleeplens-model-request").start()
        try:
            try:
                success, value = result_queue.get(timeout=max(.001, deadline-time.monotonic()))
            except queue.Empty:
                expired.set()
                raise ModelError("模型请求达到等待时限；迟到结果将丢弃，本次不自动重试。") from None
            if success:
                return value
            raise value
        except AuthenticationError:
            raise ModelError("OpenAI 认证失败，请在本地检查 OPENAI_API_KEY。") from None
        except RateLimitError:
            raise ModelError("OpenAI 请求受限（429），请检查项目额度、账单或稍后重试。") from None
        except APITimeoutError:
            raise ModelError("OpenAI 请求超时；本次未自动重试。") from None
        except APIConnectionError:
            raise ModelError("无法连接 OpenAI，请检查网络。") from None
        except APIStatusError as exc:
            if exc.status_code == 402:
                raise ModelError("模型服务余额不足，请检查当前平台账户余额。") from None
            if exc.status_code == 403:
                raise ModelError("当前平台拒绝访问（403），请检查该密钥的模型权限及额度。") from None
            if exc.status_code == 404:
                raise ModelError("OpenAI 模型不存在或当前项目无权使用，请检查 OPENAI_MODEL 和项目模型权限。") from None
            raise ModelError(f"OpenAI 返回 HTTP {exc.status_code}；本次未自动重试。") from None
        except APIError:
            raise ModelError("OpenAI 响应无法正常解析；本轮验证未通过。") from None
        except ModelError:
            raise
        except Exception:
            raise ModelError("模型服务请求异常；本次未自动重试。") from None

    def close(self):
        self.client.close()
