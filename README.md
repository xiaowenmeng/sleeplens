# SleepLens

睡眠记录分析与问答 agent，提供网页对话、逐夜记录、统计图表和知识库解释。内置数据为合成示例数据。

## 安装和启动

需要 Python 3.11 或以上版本。在项目目录打开 PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

macOS / Linux：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

在 `.env` 中填写自己的 API 密钥，并确认接口地址和模型名称与账号权限一致。已有 `.env` 时跳过复制，避免覆盖本地配置。

启动网页：

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

macOS / Linux 使用 `.venv/bin/python -m streamlit run app.py`。下文命令均以 Windows 写法为例，macOS / Linux 将 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python` 即可。

打开 http://127.0.0.1:8501 。浏览记录不调用模型；AI 问答会使用配置账号的 API 额度。

## 首次使用 / First visit

页面顶部介绍项目，并提供提问示例按钮；记录统计和说明可在“数据详情”与“关于 SleepLens / 使用说明”中查看。通过顶部语言选择切换中文或 English；数据、说明和示例跟随切换。展开左上角侧栏，可选择档案，选完立即生效，提问中的“我”就指这里选的人；也可选择单日、连续七天或连续十四天（完整的两周记录），以及看到哪一天为止（醒来日期，有记录的日子都能选），再点击“查看记录 / View records”。提问不会改变这里的选择：问过 P02 或某一晚之后，下一个问题仍按左侧的档案和日期来查。只有七天范围可以勾选“与前7夜比较”；查看十四天时，问“比上周多睡还是少睡”会比较这两周中较新的一周和较早的一周。修改查询会开启新对话；“清空对话 / Clear conversation”保留当前记录选择。

首页九个示例分三类：查记录（昨晚时长、前周比较或七天均值、最短的一晚）、看懂数字（完整睡眠阶段、深睡是否正常、深睡的含义）和求建议（怎么睡得更好、怎么更快入睡、洋甘菊茶有没有用）。日期和字段来自当前档案，数据不足时不提供相应示例。点击按钮**仅填入聊天框**；可编辑并确认发送，点击本身不初始化模型或产生模型费用。“课堂测试示例”单独收纳无记录日期、诊断边界和范围外请求，用于检查系统如何处理限制。

“数据详情”区分原始字段与计算指标，列出无记录、已存在但不可用、不完整和重复日期；日期按最终醒来日归档。缺失不补零，范围内不保证每日都有完整记录。没有入睡潜伏期、上床时间、分期时间线或诊断评分。来源与计算详情只在回答有实际可展示内容时出现，便于核查相应内容。

SleepLens 面向成年用户，提供记录查询、计算、近期比较及有资料支持的一般睡眠解释；不提供疾病诊断或个人用药方案，资料或记录不足时说明限制。合成档案不对应真实个人；现有测试未证明改善睡眠或临床效果。

**English:** Choose a language at the top. Open the sidebar to choose a profile, which takes effect at once and decides who "I" means in your questions. There you can also choose one night, seven days or the full fourteen days, and the last waking date to include, then press View records. Asking about another person or night doesn't change this selection. Only a seven-day range can be compared with the previous seven nights; while viewing fourteen days, asking how this week compares with the previous week compares the two weeks inside the view. Example buttons only prepare a question: review it and send explicitly. Data details distinguish recorded and calculated metrics, absent dates, unavailable records and incomplete fields. Each answer shows its thinking time (from sending the question to the finished answer), token use and estimated cost. You can refer back to earlier answers ("who was that for?", "which of the two slept longer?"). Changing the selection starts a fresh conversation; Clear conversation keeps the selection. SleepLens is for adult record interpretation and general sleep information, with no diagnosis, personal medication plans or established clinical benefit.

界面与以下离线命令复用同一数据概览和示例逻辑；日期、唯一日期数、有效夜数及缺失日期均按当前工具实际读取的文件生成，避免独立维护一份过时的概览：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m sleeplens.onboarding --language zh
.\.venv\Scripts\python.exe -X utf8 -m sleeplens.onboarding --language en
```

## 命令行

检查配置、查看知识库和分析数据均不调用模型：

```powershell
.\.venv\Scripts\python.exe -m sleeplens doctor
.\.venv\Scripts\python.exe -m sleeplens sources
# 最近七晚（含昨晚）：
.\.venv\Scripts\python.exe -m sleeplens analyze --profile P01 --start (Get-Date).AddDays(-6).ToString('yyyy-MM-dd') --end (Get-Date).ToString('yyyy-MM-dd') --compare-previous
```

## 文件说明

- `app.py`：网页启动入口，本地运行和 Streamlit Community Cloud 部署均使用它。
- `src/sleeplens/`：agent、工具、分析逻辑和网页界面。
- `src/sleeplens/resources/`：运行时读取的提示词、知识库和 Skill；其中的 Markdown 文件需要保留。
- `src/sleeplens/display_data.py`：网页、命令行和问答工具默认使用的展示数据，运行时按当天日期生成。
- `src/sleeplens/fixtures/display_sleep.json`：展示数据在固定日期（2026-11-26）的快照，供测试和离线检查使用。
- `src/sleeplens/fixtures/synthetic_sleep.json`：保留的固定回归数据；已有脚本回复和规范示例中的数值以此为准。
- `scripts/build_display_dataset.py`：写入或核对上述快照。
- `scripts/check_current.py`：当前版本的离线对话、双语回复、引用及上下文加载检查。
- `tests/`：当前实现的离线测试，覆盖计算、缺失数据、回答边界、安全、来源和聊天流程。
- `artifacts/`：运行时按需生成的聊天诊断、分享日志及离线检查结果，不是启动入口。
- `pyproject.toml`：项目元数据和运行依赖；`requirements.txt` 通过 `-e .` 安装本项目及其依赖。
- `.env.example`、`.streamlit/config.toml`：环境变量模板和网页配置。

本地 `.env`、`.venv/`、`.state/` 和 `artifacts/` 不随源码分享。额度账本和运行日志会在需要时自动生成。交给组员的源码包括根目录入口与配置模板、`src/`、`scripts/` 和 `tests/`；各自在本机安装依赖并配置密钥。

展示数据版本为 `display-sleep-v1`，始终覆盖截至今天（Europe/Berlin）的最近14个醒来日期，包括今天醒来的昨晚，因此数据不会过期。同一天内页面、工具和问答看到的记录完全一致；日期变化后整个窗口向前滚动，同一日历日期的数值可能与前一天看到的不同，已打开的页面会自动切换到新窗口并开始新对话。当前各档案的确切覆盖和缺口见页面“数据详情”或上方概览命令。P01作息有波动，偶尔出现较短的一晚；P02时间变化较大，有分散的记录缺口；P03相对稳定，但每晚时长、夜醒和分期也有变化。生成器使用固定种子 `20261124`，结合各档案的作息基线、相邻夜晚相关的时间波动、周末偏移和少量不规则事件；参数用于展示，未按真实人群拟合，也不代表某种睡眠模式的发生率。记录没有附加咖啡、压力等未经观察的原因。所有分期和时间戳均经过原有完整性校验，时刻保留柏林夏令时切换时的实际偏移。

“昨晚”和“昨天”都指今天早上醒来的那一晚（今天的醒来日期），“前天”指昨天醒来的那一晚；“今晚”属于明天的醒来日期，尚不能查询。

检查快照与生成器一致且数据有效，不会改写文件：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/build_display_dataset.py --check
```

不带 `--check` 可重新写入快照；修改生成参数后需要更新快照。固定回复回归测试显式加载原始回归数据，展示数据另有网页、工具与问答一致性测试。更新后的网页会重建当前对话以避免混用两份数据，保留已选档案和日期。

### 记录分析与建议

问两个指标的关系时，应用只配对同一晚有效的观测值。睡眠阶段占比逐晚计算。入睡时刻以午夜为中心展开，避免把凌晨误排到前一天晚上之前。至少有四晚配对记录时，程序在接近中位数的位置分组，同值不拆开，每组至少两晚。回答同时给出均值差和 Spearman 秩相关。相关系数绝对值小于 0.3 或方向与分组差异不一致时，提示方向不明确。这是短窗口描述规则，不能用来证明因果或预测下一晚。

查找偏离平时最多的一晚时，程序使用各晚共有的指标。每项与中位数的绝对距离除以该项平均绝对偏差后相加，恒定项不计分，并列日期一并列出。优先关注项则依据睡眠时长、夜间清醒和作息变化筛选。两种方法都不提供临床风险评分。

建议的执行天数与分析的记录日期分别处理。程序根据记录、用户表达的困扰与偏好，从带出处的建议中选择行动。可展开回答下方的计算详情核查所用数据。运行 `python -m pytest tests/test_record_insights.py tests/test_unlimited_request_budget.py` 检查相关功能。

### 费用 / Cost

每条回答下方显示估算费用（人民币）。`pricing.py` 按实际使用的服务（DeepSeek 官网或 ChatAnywhere）、模型、输入、缓存输入和输出用量，以及是否处于高峰时段（中国时间周一至周五 9:00–12:00、14:00–18:00，价格翻倍）逐次计算。单价核对于 2026-12-11，来源写在文件开头；价格变动时需手动更新。未考虑中国法定节假日和充值优惠，免费 Key 也会显示按付费单价折算的金额，实际扣费以服务商账单为准。ChatAnywhere 目前的价格页没有列出 `deepseek-v4-flash`，用的是其 GitHub 说明中的价格，高峰价按两倍推算，缓存输入按原价计算，因此可能偏高。没有单价的模型显示“暂无数据”。

### 主动建议 / Coaching

`coaching.py` 用同一套流程处理所有情况：发现变化 → 询问是否需要建议 → 问一个问题 → 给出一两条建议。目前有两种：“最近明显睡得晚”（连续至少3晚比本人平时晚1小时以上）和“最近明显睡得少”（连续至少3晚比平时少睡1小时以上，且通常不足7小时）。两种都需要之前至少有7晚记录可供比较，同一段日子只提一次。最近通常睡不到4小时的，只建议看医生，不给小建议。建议由应用预先写好并附来源，不调用模型，不推荐药物，不判断原因。新增一种情况，只需在 `PATTERNS` 里加一条判断规则和提示语；新增建议加在 `SUGGESTIONS` 里，并在 `resources/knowledge/` 补上来源。示例档案 P04 和可下载的示例文件会触发“睡得晚”，P05 会触发“睡得少”。

问“怎么才能睡得更好”（可以点名 P02 等档案）时，应用先说明最近两周记录里最突出的一点（偏短、入睡时间不固定、夜里醒着较久，或没有明显问题），再给两条建议，不调用模型。其他求建议的问题仍由模型回答；模型的回答没通过核对时，改用同一套有来源的建议，并说明手上没有针对那一点的资料。

### 敏感话题 / Sensitive topics

`sensitive.py` 在调用模型和给出任何建议之前运行：毒品、酒精、尼古丁、助眠药和补充剂、心理健康、疾病、未成年人、连续几天没睡和故意熬夜，都只给固定回复，不给建议。提到心理健康、疾病、未成年或几天没睡之后，本次对话不再提供建议，也不再主动提出；查询记录不受影响。例外是日常说法的情绪低落（如“最近心情一直不好”）：给两条温和的小习惯，同时说明不一定有用、不能代替专业帮助，以及什么时候该找医生；出现“每天都想哭”“对什么都没兴趣”等更重的说法时仍不给建议。同一模块还会检查模型生成的回答，拦下推荐或称赞这些东西的内容。规则按措辞识别，少见的说法仍可能漏掉。

### 我的记录 / My records

页面上方的“我的记录”可以填写自己的睡眠：醒来日期、睡着和醒来的时刻（必填），夜醒次数、清醒分钟数，以及选填的深睡和 REM 分钟数。总时长和浅睡由应用计算，填错时给出原因，不会保存。已填的夜晚可修改、删除，也可下载为 CSV。P01–P05 只能查看。

也可以上传手表或健康应用导出的文件（`watch_import.py`）：CSV、TXT、TSV、JSON、Apple 健康 `export.xml`，或整个导出的 ZIP。应用按列名含义识别睡着、醒来、清醒时长和睡眠阶段，先显示预览，确认后才保存。每个醒来日期只保留主要的一次睡眠；文件没写的内容记为未知，不当作 0；读不了的行会说明原因。Fitbit、Garmin、Apple 健康等格式是按公开的格式说明编写和测试的，尚未用真实导出文件验证。页面提供一份虚构的示例文件供试用。

“关于你”可选填年龄、体重和每周运动天数。年龄用于判断参考范围是否适用；三项都会作为用户自述提供给模型，用来让一般建议更贴合。应用不评价体重、不计算 BMI，也不据此推断睡眠变化的原因（`about_you.py`）。

问答中的“我”指左侧栏当前选择的档案：选“我的记录”（内部代号 `ME`）就是用户自己，选 P01 就是 P01。填写或上传记录后会自动切到“我的记录”，随时可以切换，刷新后保留选择。选着示例档案时，说“我自己填的记录”仍可查到自己的数据。记录改动后，应用会重新查询，不再使用之前的数值。没有填的阶段或日期会说明缺少，不估算。

共享模式仅在当前会话中使用记录，不读取或写入浏览器的本地存储。刷新、清空会话或退出登录前可下载睡眠记录 CSV。旧版本保存的浏览器副本不会自动删除，可通过浏览器的站点数据设置清除。本地非分享模式可在“备份或删除”中关闭浏览器记忆。上传的文件只在内存中读取，不保存。提问时，相关记录和“关于你”中填写的内容会发送给模型服务；本地非分享模式下，问答诊断（含所查记录）仍会写入 `artifacts/`。

`SLEEPLENS_REQUEST_LIMIT=0` 表示取消累计调用次数上限，账本仍保留调用历史，并发限制仍由 `SLEEPLENS_MAX_CONCURRENT` 控制。填写正整数可重新启用累计上限；修改配置后重启应用生效。

## 校验与回归

当前版本：**prompt-v2 / sleep-analysis 3.9.0 / sleep-knowledge-v2 / classified-replies-v4**。prompt 与 knowledge 从 v1 开始编号；提示词文件 `src/sleeplens/resources/prompts/system_v2.md` 由运行代码直接加载，必须保留。v2 调整了回答语气（像一位懂睡眠的朋友：亲切、直白，但不夸张也不随意安慰），数值、来源和安全规则不变。v1 基线对应提交 `c7b6e1e`，按评测计划测量 v1 时请使用该提交。

课程历史报告、改进证据、既有运行日志和 Git 历史仍保留各自的原始版本标识；这些记录不属于当前 v1 的评测结果。
首次使用测试时安装测试依赖：`.\.venv\Scripts\python.exe -m pip install -e ".[test]"`。
随后在项目根目录运行以下命令，均不调用付费模型：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 scripts/check_current.py
.\.venv\Scripts\python.exe -X utf8 scripts/build_display_dataset.py --check
```

问题所需的档案和日期明确时，应用会先查好记录（需要建议或解释时也先检索资料），再请求模型作答，因此多数记录问题只需一次模型请求；模型仍可自行补充查询。档案或日期不明确时，先由模型判断。

每条模型回答在显示前都会经过本地检查（约几毫秒，不额外调用模型）：数值是否与记录一致、结论是否与记录矛盾（`conclusion_check.py`）、是否回答了所问的问题（`relevance.py`）。未通过时最多让模型重写一次，仍不合格则由应用根据记录和资料直接作答。这些检查基于规则，无法识别所有说法；`tests/fixtures/judged_answers.json` 中的句子参与过调试，不能用来估计准确率。

`pytest` 默认只收集 `tests/`。测试阻止真实模型调用与外部网络连接，保留框架内部需要的本机回环连接。

所有活动测试使用当前应用、提示词、业务规范和知识库。`synthetic_sleep.json` 继续用于可控的固定数值回归，`display_sleep.json` 用于当前展示与工具一致性，两者不混用。离线回放读取自包含输入，不依赖旧聊天日志、旧源码或历史哈希清单。

`check_current.py` 每次在 `artifacts/checks/` 新建结果目录，也可用 `--output` 指定新目录；已存在的目标会被拒绝，避免覆盖旧结果。检查中的回复均为人工候选，离线通过不等于真实模型生成质量已改善。

仍待人工验证的事项包括非数值主张的完整语义支持、真实模型表达、用户帮助程度与线上服务表现；合法引用和正确数值不能替代这些验证。

`tests/test_single_night_experience.py` 保护主观反馈与日期关联、双语界面及真实数据缺口；`tests/test_reply_intent_scope.py` 保护单项查询范围、正常性判断边界和诊断追问；`tests/test_stage_assessment_fallback.py` 保护相对日期、分母和失败处理。完整测试中也保留来源、安全、计算及聊天流程检查。

## 课堂演示与分享

课堂演示、组员测试及以后提交源码均使用根目录 `app.py` 和当前 `src/`。

选择 P01、新建对话，可依次测试：

- `昨晚的深睡占比是多少？`：只查询指定阶段。
- `昨晚的深睡占比正常吗？`：对照已发表的健康成年人范围（Boulos 等，2019），再与本人其他夜晚比较。浅睡没有合并范围，会说明依据不足。
- `查2026-01-05的深睡占比。`：区分无记录与查询失败（早于最近两周，没有记录）。
- `那我这算失眠吗？`：个人诊断边界。

普通问答可能调用配置模型；离线验证使用上方测试命令，不需要为演示故意破坏数据文件。

### 在线分享（Streamlit Community Cloud）

在线版本部署在 Streamlit Community Cloud，入口文件为 `app.py`，依赖由 `requirements.txt` 安装。配置写在应用的 **Settings → Secrets** 中，不要提交到仓库；顶层的 secrets 会作为环境变量提供给应用，与本地 `.env` 使用相同的名称：

```toml
DEEPSEEK_API_KEY = "..."
DEEPSEEK_BASE_URL = "https://api.chatanywhere.tech/v1"
DEEPSEEK_MODEL = "deepseek-v4-flash"
SLEEPLENS_SHARE_MODE = "1"
SLEEPLENS_SHARE_PASSWORD = "至少12个字符的访问密码"
SLEEPLENS_SHARE_LOG_DAYS = "7"
SLEEPLENS_REQUEST_LIMIT = "0"
SLEEPLENS_DAILY_REQUEST_LIMIT = "500"
```

公开链接任何人都能打开，因此建议开启分享模式：访客需输入访问密码，并在使用前确认说明（示例档案为合成数据、填写的记录仅在本次会话中使用、只用虚构情境、问题会发送给第三方模型服务、只保留不含对话内容的运行记录）。分享模式下只记录运行元数据，不保存问答内容。`SLEEPLENS_REQUEST_LIMIT` 设为正整数可限制模型调用总次数，避免额度被耗尽；调用账本保存在应用容器内，容器丢失本地数据时计数会重置。修改 secrets 后，在 Cloud 控制台中重启应用（Reboot app）以确保新配置生效。

共享模式下，`SLEEPLENS_DAILY_REQUEST_LIMIT` 默认每天 500 次，按柏林时间午夜重置，非共享模式默认为 0。共享模式开启日限额时默认不另设累计限制，其他情况下累计限制默认 200 次。显式配置的累计限制仍然有效，达到累计上限后跨日仍受限。侧栏显示剩余额度，单次提问可能多次调用模型。并发满时最多等待约两秒，等待不扣次数。

GitHub Actions 每六小时检查一次公开登录页，无需访问口令或付费调用。缺少模型配置、额度耗尽、账本不可用，或过去十二小时最近三次调用均失败时，页面提示服务可能不可用，检查也会报错。这项检查不能确认供应商当前是否可用。距离最近推送已满 50 天后，工作流会提示检查计划任务状态。第 50、57、59 天的首次凌晨检查会标记失败以提醒维护者。若 GitHub 暂停了计划任务，请在 Actions 中重新启用。定时访问不能保证应用始终在线。

本地也可以在 `.env` 中设置 `SLEEPLENS_SHARE_MODE=1` 和访问密码，预览同样的密码页和说明页。模型认证、余额、实际回答与公网可达性仍需在部署后单独验证。
