"""What a model request costs, from the published prices of the service that bills it.

Prices are CNY per million tokens outside peak hours, checked on 2026-12-11. Update them here when they change:
- DeepSeek: https://api-docs.deepseek.com/zh-cn/quick_start/pricing
- ChatAnywhere: https://chatanywhere.tech/pricing (1 CA = 1 CNY before top-up discounts; a paid key).
  "deepseek-v4-flash" is only in https://github.com/chatanywhere/GPT_API_free, without a cached price.
"""

from datetime import datetime, time
from zoneinfo import ZoneInfo

_OFFICIAL_FLASH = (1.0, 0.02, 4.0)  # input, cached input, output
_ANYWHERE_FLASH = (0.8, 0.016, 3.2)
PRICES = {
    "https://api.deepseek.com": {
        "deepseek-flash": _OFFICIAL_FLASH, "deepseek-v4-flash": _OFFICIAL_FLASH,  # The old name is billed as Flash.
        "deepseek-v4-pro": (4.5, 0.15, 13.5)},
    "https://api.chatanywhere.tech/v1": {
        "deepseek-v4.1-flash": _ANYWHERE_FLASH, "deepseek-v4.1-flash-1017": _ANYWHERE_FLASH,
        "deepseek-v4-flash": (1.2, None, 3.6)},
}
# Both services charge double at these times, Monday to Friday in China. Public holidays there are not known here.
PEAK = ((time(9), time(12)), (time(14), time(18)))


def is_peak(at):
    local = at.astimezone(ZoneInfo("Asia/Shanghai"))
    return local.weekday() < 5 and any(start <= local.time() < end for start, end in PEAK)


def cached_tokens(usage):
    """Input tokens billed at the cached price, under either service's name for them."""
    details = getattr(usage, "prompt_tokens_details", None)
    return getattr(usage, "prompt_cache_hit_tokens", None) or getattr(details, "cached_tokens", None) or 0


def cost_cny(settings, usage, at: datetime):
    """The price of one request, or None when its usage or price is not known."""
    price = PRICES.get(getattr(settings, "base_url", None), {}).get(getattr(settings, "model", None))
    if price is None or usage is None:
        return None
    new, cached, written = price
    hits = min(cached_tokens(usage), usage.prompt_tokens)
    total = (usage.prompt_tokens - hits) * new + hits * (new if cached is None else cached) + usage.completion_tokens * written
    return total * (2 if is_peak(at) else 1) / 1_000_000
