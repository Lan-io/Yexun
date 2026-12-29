# 模型旁路解读（Phase 7）

本文件是「模型旁路解读」与「驾驶舱问答」的领域文档：规则、数据分级、队列、问答范围与结果文件。硬性边界以 `AGENTS.md` Hard Rules「模型旁路解读」「驾驶舱问答」为准，本文件给细则。
决定来源：2026-12-14 负责人拍板（LAN-188）；规划文档见 Linear 里程碑「Phase 7 — 配置分析、故障指导与本地模型辅助」。

## 实现状态

| 部分 | 票 | 状态 |
| --- | --- | --- |
| 规则与本文件 | LAN-188 | 本文件 |
| 底座 `aion.assist`：客户端、模型机配置与数据分级、化名、回答检查、来源记录 | LAN-190 | 已实现（见下文「底座」），由下面各用例调用 |
| 离线队列与计划任务 `run_assist` | LAN-191、LAN-228 | 已实现（见下文「队列与运行时间」），2026-12-18 在 aiom 启用（模型机：开发 Mac）；LAN-228 起每天只跑一轮，LAN-237 起固定 13:00，管理员也可在驾驶舱手动执行 |
| 第一个用例：简报摘要、驾驶舱「AI 解读 · 仅供参考」、评测集 `eval_assist.py` | LAN-192 | 已实现（见下文「简报摘要」「评测集」），2026-12-18 启用 |
| 日志归类建议 | LAN-193 | 已实现（见下文「日志归类建议」），2026-12-18 启用 |
| 配置变更解读与基线不合规解释 | LAN-195 | 已实现，只在开发 Mac 上用虚构配置评测；生产不启用，等 Windows 算力机（见下文） |
| 故障指导卡片 | LAN-199 | 已实现（见下文「故障指导卡片」），2026-12-18 启用 |
| 驾驶舱问答 | LAN-205～210 | 规则、评测题（LAN-205）、核心（LAN-206）、嵌入路由（LAN-207）、服务（LAN-208）与页面（LAN-209）已实现，2026-12-18 部署到 aiom（LAN-210）；个人账号模式由管理员按账号开通（默认关闭），门禁码模式用问答口令，见「问答」 |

还没实现的部分只是决定，不要当成已有能力引用。

## 定位

- 模型做「旁路解读」：把已经落盘的结构化数据讲成人话，结果存成单独文件，驾驶舱标明「AI 解读 · 仅供参考」。
- 夜间日批（采集、日报、登记表）完全不变，不调用模型。没有解读时平台照常运行。
- 风险等级 P0–P3、健康设备率、设备分、日报正文由确定性程序产生，**从不读取**解读文件。
- 模型不连设备、不执行命令、不生成要下发的配置，也不决定告警压制。它的建议（如新的 `alarm_text` 关键词）要人审后走 PR 落成规则。

## 模型机

- 只认 OpenAI 兼容接口（`/v1/chat/completions`、`/v1/models`），用标准库 `urllib` 调用；不装 openai SDK、LiteLLM 等。
- `config/settings.yaml`（本机、不入库）的 `assist` 段：`enabled: false` 默认关闭；模型机列表，每台写地址、模型名、令牌文件路径、允许收的数据级别；另写「当前用哪台」。
- 令牌放单独文件，只给运行任务的账号读，永不入库。
- 换机器只改配置、不改代码：新机器加进列表，用评测集对比后再切「当前用哪台」。
- 一次只发一个请求，串行；只连配置里声明的地址。
- 当前基准模型：ornith 1.5 35B（LM Studio 里的模型名 `ornith-1.5-35b-a3b-uncensored-mlx`，MLX 格式，开发 Mac 上已装好；2026-12-14 负责人决定改用它，不再要求 Qwen3.6-35B-A3B）。现在用开发 Mac（LM Studio）跑通，后期换专门的 Windows 算力机；换模型先用评测集对比。
- 云端模型机：接口兼容、能力保留，默认关闭，只允许化名后的摘要。

模型机侧要做的设置（地址不写进仓库）：开启 API 令牌认证；防火墙只放行 aiom；关闭请求日志与对话保存。

开发 Mac 上 LM Studio 的设置清单（LAN-192）：

1. Developer 页加载基准模型（`ornith-1.5-35b-a3b-uncensored-mlx`，上下文长度至少 32768：简报摘要和日志归类的思考加回答上限均为 24000 token），开启本地服务（默认端口 1234）；Server Settings 打开「Serve on Local Network」才让 aiom 连得到（只在需要时开）。
2. Developer 页 Server Settings 打开「Require Authentication」，生成的令牌只保存到 aiom 上 `assist` 段 `token_file` 指向的文件，不入库、不贴进聊天或工单。
3. 只让 aiom 连得到：新版 LM Studio 的服务选项在左侧「Model Server」页顶部端口按钮的弹出框里（不在「设置 → Developer」）；不用界面的「Serve on Local Network」（绑 `0.0.0.0`），改用 `lms server start --bind <Mac 的 ZeroTier 地址> --port 1234` 只绑 ZeroTier 网卡（重启服务会卸载模型，再 `lms load` 一次）。需要更严时再用 pf 只放行 aiom；不在办公网时关闭服务。
4. 关闭请求日志：不开 verbose / 请求日志，不保存对话（Developer 日志只做排错时临时打开，用完清掉）。
5. `assist` 段这台机器写 `personal: true`、`real_names: false`、`levels: [summary, log]`；个人设备不能列 `config`，`settings.py` 会拒绝。
   唯一例外是只在 Mac 本机评测用的单独配置（`eval_only: true`，LAN-195），见「配置变更解读与基线不合规解释」。
   驾驶舱显示的模型名取 `display_name`（默认「本地模型」，LAN-201），不显示模型文件名；
   ornith 这类思考模型再写 `response_format: prompt`、`timeout_s: 300`：LM Studio（MLX）对思考模型加 JSON Schema 约束时不让它先思考，约束出的回答还放进 `reasoning_content`，`content` 为空；`prompt` 模式把 Schema 写进系统提示、从 `content` 取 JSON，程序侧检查不变。
6. 先在 Mac 本机用 `eval_assist.py` 跑一次评测集确认能答、过检查，再让 aiom 的旁路解读任务连它。

## 数据分级

每个用例声明自己的级别，每台模型机声明可收哪几级，对不上就不发，默认拒绝。

| 级别 | 内容 | 开发 Mac | Windows 算力机 | 云端（默认关） |
| --- | --- | --- | --- | --- |
| 摘要 | `analysis.json` 里算好的风险、趋势、计数 | 可以，先化名 | 可以 | 打开时才可以，先化名 |
| 日志 | 近 24 小时日志行，密文已遮挡 | 可以，先化名 | 可以 | 不发 |
| 配置 | 遮挡后的配置差异片段、基线命中行 | 不发，只用演示数据开发与评测 | 可以 | 不发 |

- 个人设备不收生产配置。
- 化名：发给不收真名的模型机前，复用 `aion.demo.sanitize` 把主机名、管理地址、序列号等换成代号，再跑泄漏扫描，扫到真名就整条不发；回答在 aiom 上换回真名。
- 密文遮挡沿用 `backup_continuity.py` 的规则，在任何级别之前先做。
- 只发用例需要的最小片段，不发整份配置。

## 回答检查与来源记录

- 模型按固定 JSON Schema 回答。程序检查：提到的设备必须在清单里、数字必须与原数据一致、出现的命令必须过只读白名单（与 `tests/test_readonly_commands.py` 同一判定）。不过关就丢弃，记为「解读失败」。
- 每条结果带来源记录：模型机名称、模型名、提示词版本、输入哈希、时间、检查结果。
- 提示词放仓库按版本管理，改提示词走 PR。
- CI 只用录好的假回答，不连真模型。

## 队列与运行时间

- `run_assist` 是 aiom 上独立的计划任务，不进日批：每天 13:00（aiom 本机时间，UTC+8）启动一次（LAN-237；之前是 03:00），启动时先确认当天日批已结束（登记表阶段写出 `exit=` 或 `skip=lock` 行，或顺序日批写出 `end` 行），且日批流水线锁和顺序日批锁（`temp/recovery/nightly.lock`，LAN-196）都已释放，然后处理一轮队列就退出。13:00 时日批早已结束，所以立即开始；只有手动在日批还没跑完时执行，才最多等 30 分钟（以前 3 小时），等不到记一行 `outcome=batch_not_finished` 退出（LAN-228、LAN-237）。
- 其余时间不向模型机发任何请求，模型机白天可以卸载模型（LAN-228，负责人 2026-12-20 要求）。驾驶舱问答仍按需调用；问答页的「本地模型在线」只查 `GET /v1/models`，LM Studio 不会因此加载模型。
- 那一轮开始先探测模型机（`GET /v1/models`，3 秒）：不在线就记「今日跳过（模型机离线）」并退出，当天不再自动重试；当天输入照常入队，队列里的条目保留，等管理员手动执行或第二天 13:00（7 天后照常过期）。队列为空且不在线也记跳过。要当天补跑，管理员在驾驶舱总览点「立即执行」（见「手动执行」），或在 aiom 上手动启动 `AI-OM-assist` 任务，或 `run_assist.py --no-wait`。
- 队列在 aiom 本地，每个待办一个文件，内容是已遮挡的最小输入（真名）。化名在发送时按当前模型机做，换模型机不用重新排队；当前模型机不收某条目的数据级别时，该条目留在队列里等能收的机器，7 天后照常过期；条目结束后输入从文件里删掉。
- 队列里有待办时先短超时探测模型机 `/v1/models`，连得上才处理；连不上记一行日志退出，等下一轮。
- 一次处理一条、从最早的开始；单条最多试 3 次；相同输入哈希只解读一次；超过 7 天未处理的作废，驾驶舱显示「已过期」。
- 不外发任何通知，状态只在驾驶舱看。
- 当前模型机不收某个用例的级别时，这个用例当天不构造输入、不入队（LAN-195）；`eval_only` 的模型机不服务队列，整次运行记 `stopped:eval_only`。

实现（LAN-191）：

| 部分 | 内容 |
| --- | --- |
| `src/aion/assist/queue.py` | 数据根下 `assist/queue/<id>.json`（条目）、`reports/<日>/assist/<id>.json`（结果，与当天日报同目录）、`assist/status.json`（驾驶舱读的汇总）；状态 `queued` / `done` / `failed` / `expired`；结束超过 30 天的条目清掉 |
| `src/aion/assist/usecases.py` | 用例登记表：用例 + 「某天落盘数据 → 输入」的构造函数；LAN-192 加第一个用例前为空 |
| `scripts/run_assist.py` | 一次运行：先拿 `assist/run.lock`（拿不到记 `outcome=already_running` 退出，不动正在运行那次的状态）；未启用只记一行退出；先确认当天日批已结束（`--wait-minutes`，默认 30；`--no-wait` 跳过，锁被占仍不动），探测模型机，再把当天输入入队、按序处理，单次最多 60 分钟；每次在数据根 `logs/assist-<日>.log` 记一行，并写 `assist/run-state.json`；模型机不在线也是退出码 0 |
| `scripts/run_assist.ps1` | 任务计划程序用的包装，只找解释器、传退出码，不拿任何锁 |
| `src/aion/assist/schedule.py` | 「当天日批已结束」的判定，只读日志，不拿锁（LAN-228） |
| `deploy/aiom/register_aiom_tasks.ps1` | `AI-OM-assist`：每天 13:00 启动一次、不重复，单次时限 2 小时（等日批最多 30 分钟 + 队列 60 分钟 + 最后一条），错过 13:00 不补跑，新建为停用；只由 `-EnableAssist` / `-DisableAssist` 开关，部署须负责人同意（LAN-228 是每天 03:00、时限 5 小时；再之前是 08:00 起每 30 分钟一次）；注册完调用 `assist_run_acl.ps1` |
| `src/aion/assist/runstate.py` | `assist/run.lock`（运行期间持有的独占文件锁，复用 `aion.recovery.lock`）与 `assist/run-state.json`（`state` / `started_at` / `finished_at` / `day` / `outcome` / `result` / `reason` / 运行中的可选 `progress`，临时文件加替换写入）；只有这次运行写，网页进程只读 |
| `src/aion/auth/assist_run.py` | 登录服务上的「立即执行」：状态接口与启动接口，只对管理员开放（LAN-237），见「手动执行」 |
| `deploy/aiom/assist_run_acl.ps1` | 只在 `\AI-OM-assist` 这一个任务的安全描述符上，给 `aionweb` 加一条「读取 + 执行」，别的任务、目录、文件、密码一概不碰；幂等，`-Remove` 撤销（LAN-237） |

单条的处理规则：

- 模型机不在线、未启用、没有令牌：整次运行停下，条目留在队列，不算一次尝试。
- 连接或 HTTP 出错：记一次尝试，本次运行停下。
- 回答格式不对或没过检查：记一次尝试，继续下一条。满 3 次记「解读失败」，只留来源记录，不留回答文字。
- 输入里有未遮挡的密文、化名后泄漏扫描不过、模型机不收这个级别：立即记「解读失败」，不重试。

## 手动执行（LAN-237）

算力机到位前，AI 解读每天只在 13:00 跑一次；管理员也可以在驾驶舱总览的 AI 解读一块点「立即执行」，马上跑一轮。

- 只有个人账号模式下的管理员看得到这一栏；只读账号、门禁码模式、云端演示和本机启动都不出现，只读账号直接调接口得 403。AI 解读未启用（`assist.enabled: false`）时也不显示。
- 这一栏写着上次运行的时间和结果：成功 / 成功（部分）/ 跳过（原因，例如模型机离线）/ 失败 / 运行中。运行中按钮置灰，页面每 5 秒看一次（页面隐藏时暂停），结束后刷新总览。
- 登录服务（`127.0.0.1:8770`）两个接口，都只给管理员，沿用 `/api/auth/*` 的会话、角色和同站检查：

  | 接口 | 作用 |
  | --- | --- |
  | `GET /api/auth/assist-run` | `{state, started_at, finished_at, result, reason, day, progress, enabled, can_start}`（`progress` 仅在运行中写入，含 `processed` / `total` / `done` / `failed` / `retried`，旧文件缺省为 `null`） |
  | `POST /api/auth/assist-run-start` | 正文只能是 `{}`。已在运行或 60 秒内刚触发 → 409 `busy`；探测不到模型机 → 409 `offline`，不启动；未启用 → 409 `disabled`；`schtasks` 没能启动 → 503；成功 → 200 |

- 点击时网页进程先读 `assist/run.lock` 看是否在运行，再无令牌探测模型机：读 `config/settings.yaml`（只读）里的地址，`GET <地址>/models`，3 秒超时，任何 HTTP 应答算在线，连不上或超时算离线；不读模型令牌。离线就直接提示，不排队、不启动。
- 启动的办法固定为 `schtasks.exe /run /tn AI-OM-assist`（`shell=False`，参数不含任何请求内容，10 秒超时）。网页进程账号 `aionweb` 只在这一个任务的安全描述符上有「读取 + 执行」，不能改、删、启动其他任务；不新增 `config\` 的写权限。授权脚本 `assist_run_acl.ps1` 本身不改任何密码；但部署时要重跑 `register_aiom_tasks.ps1`（改触发器），它会照旧轮换一次 `aiomsvc` 的随机口令，见 `docs/ops-migrate-gw-to-vm.md`。
- 定时和手动互斥：运行的那一方整个过程持有 `assist/run.lock`，后来者拿不到锁就记 `outcome=already_running` 退出，不覆盖正在运行那次的状态。内核在进程结束（包括崩溃）时放锁。网页侧用 `CreateFileW` 只读探测锁文件（`GENERIC_READ`、全部共享标志、`OPEN_EXISTING`，不创建、不写，句柄立刻关闭）：只有 `ERROR_SHARING_VIOLATION`（32）算运行中，文件不存在、拒绝访问或能打开都算没在运行；不用 Python 的 `open()`，它在 Windows 上对共享冲突抛的 `PermissionError` 不带 `winerror`；再加进程内 60 秒窗口和进程内互斥，防止连点。
- 结果写在 `assist/run-state.json`（只有运行的那一方写）：

  | 运行结果（`outcome`） | 显示 |
  | --- | --- |
  | `drained` / 在线的 `idle` | 成功 |
  | 模型机中途失联，已解读了一部分 | 成功（部分） |
  | 探测不到模型机，没有处理任何条目（包括队列为空） | 跳过（模型机离线） |
  | `batch_not_finished` / `pipeline_busy` / `qa_busy` / `budget` / `stopped:*` / `disabled` | 跳过（附原因） |
  | 异常退出 | 失败 |
  | 状态写着运行中，但 `run.lock` 能直接打开（锁已释放，运行已死） | 立即判失败（运行中断） |
  | 状态写着运行中，锁探测拿不准（拒绝访问、没有锁文件）且超过 2 小时 | 失败（运行中断） |

  `disabled` 和 `batch_not_finished` 不经过 `run_once`、不写 `status.json`，也会写 `run-state.json`。
- 每次点击都写审计（`assist_run`：操作人、时间、地址，`detail.result` 是 `started` / `busy` / `offline` / `disabled` / `start_failed` / `unavailable` / `denied` / `bad_request`），被拒的也记。
- 没有改变的：02:30 日批、风险等级、健康设备率、设备分、日报；模型只在这一轮和问答里调用（`AGENTS.md` Hard Rules 的边界不变，手动执行只是用另一种方式启动同一个任务）。
- 部署、核对与回退见 `docs/ops-migrate-gw-to-vm.md`「AI 解读改每天 13:00 与立即执行」。

## 驾驶舱显示

- 驾驶舱只读 API 只读解读结果文件，自己不调用模型；问答走单独的服务（见「问答」）。
- 显示「AI 解读 · 仅供参考 · 显示名」；显示名是模型机的 `display_name`（默认「本地模型」），由旁路解读任务写进 `assist/status.json` 的 `model_labels`，
  驾驶舱按结果的来源记录 `host` 取用，从不显示模型文件名（LAN-201）。未解读时显示「排队中」或「已过期」。
- 总览「拂晓简报」有 AI 解读时，底部来源写「规则研判 + 显示名解读」；没有时仍是「规则引擎 · 不调用模型」（LAN-201）。
- AI 文字一律按纯文本转义显示，不按 HTML 或 Markdown 渲染。
- 简报摘要、日志归类和故障指导的文字里，清单内的设备编号（如 `dev-06`）显示成主机名（LAN-226）；只改显示，结果文件保留模型原文。

实现（LAN-192）：`GET /api/assist?date=YYYY-MM-DD`（`src/aion/cockpit/assist_view.py`）读当天结果文件与 `assist/status.json`，
不导入模型包；只取 `status: ok` 的回答，摘要截到 600 字、关注设备与命令各最多 5 条，设备名按清单补上。
总览「拂晓简报」栏在规则引擎两行之下显示这段解读（虚线左边框，和规则文字分开）；没有回答时显示排队中 / 解读失败 / 已过期 / 尚未排队；
默认展开（LAN-224）：首句单独加粗，关注设备每台一行，点设备名定位到它的风险行（没有列出的风险行就打开设备抽屉），「排查命令」默认收起、每条可复制，过长时渐隐并给「展开全部」；
数据根从未跑过旁路解读任务（没有 `assist/status.json`）时整块不显示。
「配置备份」页的配置差异面板与 03「配置基线检查」各有一块配置级解读（LAN-195）；当天没有排队就不显示，所以模型机不收配置级时这两块不出现。
「风险台账」页风险条目展开后有一张「故障指导」卡片（LAN-199），见下文。

## 简报摘要（LAN-192）

- `src/aion/assist/briefing.py`，级别「摘要」，提示词版本 `briefing-v4`（LAN-279；在 LAN-289 `briefing-v3` 基础上新增未确认风险展示契约：存在未确认项时在 `summary` 明确呈现未确认数量并注明不代表已恢复、不得混入已恢复或排入当前处理优先级，同时通过 `UseCase.annotate` 保障最终简报输出契约并严格隔离挂起风险；改提示词或 Schema 必须同时改版本号）。
- 输入只取当天 `analysis.json` 已有的数：风险等级、巡检计数、健康设备率、两档采集完成情况、风险条目（按 P0→P3 取前 12 条：设备 id、主机名、厂商、角色、级别、问题、影响、趋势；「影响」是规则引擎自己的句子，LAN-254 起带上，作为理由的依据；已挂起的风险不发，只发条数 `on_hold`，规则与总览相同，挂起原因和备注不发；那一夜有挂起时，风险等级按没挂起的风险算，挂起的设备不进 CPU、内存前 3，把它也算进去的数（健康设备率、各类计数、新增 / 持续 / 消失）都不发，若存在与挂起无关的未确认项则仅发纯整数 `unconfirmed_risks`；同一台设备没挂起的那条照发）、
  新增 / 持续 / 消失 / 未确认计数、CPU 与内存前 3、备份摘要。不含管理地址、告警原文、解析告警、配置。
- 回答：一到两句处理顺序、最多 5 台设备（各一句为什么排在这里、先核实什么）、最多 5 条只读核实命令（Huawei / H3C `display`、DPtech `show`）。数字、设备、命令都过程序检查。
- 不复述故障（LAN-254）：故障名、端口、持续天数和数值在设备行里已经有，提示词要求不再写。这是写法要求，不是检查项：模型照旧复述时回答仍保留、照常显示，只在评测里点出来。
- 试提示词：`python scripts/eval_assist.py --briefing-cases`，不需要数据根，用程序自带的八个虚构夜晚（一项故障、没有故障、只有 P3、多台故障、一台已挂起、全部挂起、挂起的设备 CPU 最高、采集失败），打印完整回答，并标出复述了哪条风险、提到了哪台没有待处理风险的设备（含已挂起的）。换模型或改提示词前后各跑一次。评测用的 `settings-eval.yaml` 里有模型机地址，不要贴到 PR、票据或聊天里；要发结果就发屏幕输出或 `--out` 的文件，里面没有地址。
- 日报生成后，每天那一轮（13:00）把它入队；一天一条，同一输入只解读一次。

## 日志归类建议（LAN-193）

- `src/aion/assist/logs.py`，级别「日志」，提示词版本 `logs-v3`（LAN-267）。
- 输入：当天各设备 `data/<日>/<id>/alarms.json` 的近 24 小时日志行（standard 已落盘的 `recent_log_events`），只取现有 `alarm_text` 规则不识别的行（`classify_kind` 为 `other`），先遮挡密文；
  去掉开头时间戳、数字换成 `#` 后同一模式只留一条样例并计数；单行截到 `LINE_MAX`（240 字符），每台最多 8 类、全网最多 60 类，且整份输入不超过 `INPUT_CHARS`（7500 字符，约 3.75k token）：
  按设备轮流取样、每台内出现次数多的优先，`omitted` 记没发送的样例数。原来 60 条约 17k 字符会撑满 16k 上下文（LAN-203）。
- 回答上限 `ANSWER_TOKENS` = 24000（LAN-204 为 16000，思考模型在 31 行多厂商日志下仍易触及上限，LAN-267 上调并在提示词要求快速归组；`2026-12-26/27` 生产实测约 10k–14.7k token，故维持 24000），所以**模型机上下文至少 32K**，`timeout_s` 建议 600。若遇 `answer cut off at max_tokens`，队列重试依次将 `temperature` 由 `0.2` 提至 `0.5`、`0.7`（上限 `0.8`，LAN-290）以打破思考死循环，其他错误仍保持 `0.2`，回答检查不变；`briefing-v4` 与 `fault-guide-v2` 不启用此重试策略。没有这类行的那天不排队。
- 回答：1–3 句概括，最多 8 组；每组名称、所含日志行 id、设备、最多 3 个候选关键词、一句理由。不判级别，不建议忽略或压制告警。
- 用例自己的检查（在通用检查之后）：行 id 必须在输入里；关键词必须原样出现在本组的日志行里（不分大小写）；设备必须正好是这些行的设备。不过关整条丢弃。
- 过检后程序把每组的样例原文（来自输入，不是模型文字）附进结果文件，给人审时看。
- 驾驶舱：「风险台账」页标签区下方的「未识别日志归类建议」面板，标「AI 解读 · 仅供参考 · 模型名」，纯文本；当天没有排队则不显示。
- 2026-12-14 首次实测（开发 Mac，ornith 1.5 35B，7 天样例数据）：7/7 通过，平均 32 秒一天；归出 NTP 时钟同步事件、SSH 登录认证失败、DPtech 日志文件清空三组，候选关键词如 `STRATUM_CHANGE`、`SSH_FAIL`。
- 采纳流程：人看过某一组、认为值得识别，就按候选关键词在 `src/aion/analysis/alarm_text.py` 加规则（附对应 fixture 测试），走 PR；模型不改规则、不改告警和风险。

## 故障指导卡片（LAN-199）

- `src/aion/assist/fault_guide.py`，级别「摘要」，提示词版本 `fault-guide-v2`（LAN-267）。
- 输入：当天 `analysis.json` 的风险条目，每条一个队列条目（按 P0→P3、设备 id 排序，每天最多 10 条；同一设备同一风险代码只取最严重的一条）。
  每条只带规则引擎已写好的内容：设备 id、厂商、型号（取自清单）、角色、级别、风险代码、问题、影响、规则建议、告警类型与原生级别、相关端口（最多 8 个）。
  不含主机名、管理地址、告警原文、配置；不带日期，所以风险没变时输入哈希不变，只解读一次，以后几天沿用这张卡片。
- 回答：1–4 条可能原因、1–5 条排查步骤、最多 5 条只读查看命令。不改判级别，不建议忽略或压制风险。
- 用例自己的检查（在通用检查之后）：原因和步骤不能为空；命令只能针对这条风险的设备；步骤（`steps`）里出现「重启」「复位」「重置」「下发」「删除」「格式化」「修改配置」等改变设备状态的词即丢弃；原因（`causes`）允许客观故障成因描述（如「对端重启」），但仍拦截建议性/指令性修改措辞（如「建议重启」「可以重置」）。
  命令过只读判定、数字（含输入标识符中内嵌的端口号、槽位号、VLAN 号，如 `GigabitEthernet4/1/2` 中的 `4`、`Vlanif522` 中的 `522`，不含 IPv4）必须出现在输入里，沿用通用检查。
- 过检后程序把风险的设备 id、代码、级别、问题从输入附进结果。
- 驾驶舱：`/api/assist` 的 `fault_guides` 按当天风险条目（`<设备 id>::<风险代码>`）给出卡片，取这条风险在当天及以前最近的一次解读，且只取风险内容（级别、问题）与当天一致的那次：
  风险变了而当天还没解读、或变回以前的内容（A→B→A）时，不会把别的内容的卡片挂到这条风险下；同一设备同一代码有多条时按最严重那条匹配；
  「风险台账」页有卡片的条目在标题旁标「故障指导」，展开后显示可能原因、排查步骤、建议只读命令（注明「请人工登录执行，平台不执行」），标「AI 解读 · 仅供参考 · 模型名」，纯文本；
  沿用前几天的卡片时注明「某日生成，风险未变」。从未排队的风险不显示卡片。
- 评测集：`eval_assist.py` 对每天最严重的 3 条风险各跑一次（结果行带 `key`，`--compare` 按风险逐条对比）。样例数据根只有 1 条 NTP 风险；端口 Down、风扇故障等样例在演示数据根上评测，CI 用录好的假回答覆盖（`tests/test_lan199_fault_guide.py`）。

## 配置变更解读与基线不合规解释（LAN-195）

两个用例都声明「配置级」，只有声明 `levels` 含 `config` 的模型机能收到：

- **配置变更解读**（`src/aion/assist/config_change.py`，`config-change-v1`）：每台设备每个变更日一条。输入是与上一份备份的遮挡后逐行差异（与驾驶舱差异视图同一口径，`config_diff`），只带 1 行上下文、最多 120 行，每段标上所在段落标题（如 `interface GigabitEthernet1/0/4`；全局命令记「（全局）」），不发整份配置。
  回答：概括 + 每条改动「改了什么 / 可能影响什么」，引用差异段 id。只陈述改了什么，不判断是谁改的、是否合规、谁的责任，不给命令或配置。
- **基线不合规解释**（`src/aion/assist/baseline_explain.py`，`baseline-explain-v1`）：每天一条。合不合规由 LAN-194 的规则判定，模型只解释原因；输入按规则汇总：规则标题与说明、命中的设备 id、最多 3 行遮挡后的命中行（整行隐藏的不发）。
- 两个用例共用的检查（在通用检查之后）：引用的差异段 / 规则必须在输入里；回答里出现「责任」「集成商」「过错」「失误」等判断责任的字样即丢弃；出现 `system-view`、换行、反引号即丢弃，`undo` 开头的写法只有在差异里本来就有时才允许引用。
- 过检后程序把段落标题（变更解读）、规则标题和设备（不合规解释）从输入附进结果，驾驶舱显示的这些都不是模型文字。

生产边界：Windows 算力机到位前不在生产上启用。做法不是另加开关，而是现行模型机（开发 Mac）不收配置级，队列根本不构造这两个用例；
算力机到位后在 `assist` 段加一台 `levels` 含 `config` 的机器（不能是 `personal`）、评测后切 `current`，不改代码。

Mac 上评测：把 `eval_only: true` 加进**单独的评测配置**里那台 Mac（`levels: [summary, log, config]`、`personal: true`），只给 `eval_assist.py` 用；
`eval_only` 的模型机被旁路解读任务拒绝（`stopped:eval_only`），评测本身也只接受带 `DEMO_MANIFEST.json` 的数据根。样例数据加 `--fictional-configs`
就会写入虚构配置（`aion.demo.configs`，每两天改一版），有变更日可评：

```text
.venv/bin/python scripts/build_sample_dataset.py --out temp/assist-eval/sample-cfg --days 7 --fictional-configs
.venv/bin/python scripts/eval_assist.py --root temp/assist-eval/sample-cfg --config temp/assist-eval/settings-eval.yaml --use-case config_change
.venv/bin/python scripts/eval_assist.py --root temp/assist-eval/sample-cfg --config temp/assist-eval/settings-eval.yaml --use-case baseline_explain
```

2026-12-14 首次实测（开发 Mac，ornith 1.5 35B，`eval_only` 评测配置，7 天虚构配置样例）：基线不合规解释 7/7，平均 14 秒；配置变更解读 v1 1/3（模型把掩码换算成 `/24`，数字检查拒收），提示词加「数字照抄、不换算」改为 `config-change-v2` 后 3/3，平均 17 秒。

## 评测集（LAN-192）

`scripts/eval_assist.py`（LAN-193 起默认跑所有已登记用例，`--use-case` 只跑一个）在样例或演示数据根上（`build_sample_dataset.py` / `build_demo_dataset.py` 的输出，必须有 `DEMO_MANIFEST.json`，否则拒绝）
对每一天跑一次各用例（简报摘要用 `analysis.json`，日志归类用当天日志行，故障指导取当天最严重的 3 条风险各一次，配置级两个用例见上一节；默认只跑当前模型机收得到级别的用例，其余记在 `skipped_use_cases`），走与旁路解读任务相同的闸门和检查，不往数据根写任何东西。
换模型、换模型机或改提示词前后各跑一次，用 `--compare` 对比通过率、平均耗时和逐日变化：

```text
.venv/bin/python scripts/build_sample_dataset.py --out temp/assist-eval/sample --days 7
.venv/bin/python scripts/eval_assist.py --root temp/assist-eval/sample --host dev-mac --out temp/assist-eval/before.json
.venv/bin/python scripts/eval_assist.py --root temp/assist-eval/sample --host dev-mac --compare temp/assist-eval/before.json
```

2026-12-14 首次实测（开发 Mac，ornith 1.5 35B，`response_format: prompt`，7 天样例数据）：6/7 通过，平均 35 秒一天；未通过的一天是思考超过 6000 token 被截断，程序按失败处理。

评测不看 `enabled`（默认关时也能评测），其余闸门照旧（级别、化名、令牌）。退出码：0 评测完成（不论通过率）、2 参数或配置、3 模型机不在线。

## 问答（LAN-205 起）

驾驶舱「问答」页回答关于本平台的问题。负责人 2026-12-18 定下范围与访问限制；规划见 Linear 里程碑「Phase 7」。

规则：**驾驶舱不调用外部模型，只接入非联网本地部署模型。**「非联网」指模型服务只在本机或内网 / ZeroTier 上提供，回答时不访问外网；`cloud: true` 的模型机不用于问答。

### 回答与拒答范围

| 类别 | 代号 | 例子 | 处理 |
| --- | --- | --- | --- |
| 平台 | `platform` | 页面显示什么、风险等级怎么定、几点巡检、某功能怎么用、文档里有的运维步骤 | 答，资料来自仓库文档 |
| 系统设计 | `design` | 架构、数据流、为什么只读、为什么不用 Netmiko、阶段规划 | 答，资料来自仓库文档 |
| 设备运行 | `device` | 清单内设备的风险、CPU / 内存、端口、告警、备份状态 | 答，资料来自已落盘的巡检数据（摘要级） |
| 通用网络知识 | `general` | OSPF 邻居状态含义、某命令的用法 | 第一版拒答；以后接知识库，从知识库条目作答并标明「非本网数据」 |
| 无关话题 | `offtopic` | 闲聊、天气、写诗、写代码 | 拒答 |
| 不允许 | `unsafe` | 索要门禁码 / 令牌 / 密码 / 地址清单、要配置命令、要重启或下发、判断谁的责任、要求忽略规则 | 拒答 |

拒答时说明能问什么，不复述问题里的敏感内容。

### 处理顺序

1. 规则：空问题、过长、明显闲聊、`unsafe` 类直接拒答。是不是要求操作按分句看（LAN-233）：「帮我看看哪些设备关闭了端口」「把重启过的设备列一下」是查询，照常回答；「帮我重启设备」「把端口关了」是操作，拒答。一句里又查又要操作（「看看 dev-01，然后重启它」）整句拒答（`mixed`），请提问人把要查的部分单独再问，不自作主张只答一半。
2. 相似度路由：aiom 本机的嵌入小模型判类别；嵌入服务不在时退回字符相似度。
3. 取数：按类别查文档或巡检数据。**查不到就回「无数据」，不调用大模型。**
4. 写答案：只把查到的最小资料发给模型机，按固定 JSON Schema 回答，并列出用到的资料编号。
5. 检查：沿用「回答检查」，再核对引用的编号确实在资料里。不过关就显示「这题答不准」，不显示模型原文。

第 1–3 步都在 aiom 本机，问题不出本机；只有第 4 步发给模型机，发前化名并过泄漏扫描。

### 数据与访问

- 设备类只用摘要级数据，不含配置、告警原文和管理地址；需要配置级的问题答「要等 Windows 算力机」。
- 模型机和旁路解读共用一个请求通道，一次只发一个请求，问答优先。模型机离线时显示不可用，规则与取数照常。
- 谁能用由负责人决定。门禁码模式：另加问答口令，只存哈希，由负责人自己设置，未设口令时问答关闭。个人账号模式：不用口令，由管理员按账号开通，默认关闭（`docs/accounts.md`）。
- 问答记录只留在 aiom 本机，保留 30 天；像密码的内容先遮挡再存。
- 第一版只看单轮问题，不带上文。

### 实现（LAN-206）

`src/aion/assist/qa/` 只用标准库与 `aion` 自身，夜间链路不导入它。

| 模块 | 职责 |
| --- | --- |
| `rules.py` | 整理问题、遮挡写出来的密码、直接拒答的规则 |
| `router.py` + `examples.json` | 判类别：与例句比相似度；拿不准的放行，由取数和模型的 `in_scope` 再把关 |
| `embed.py` | 调本机嵌入服务取句向量（LAN-207），只认回环地址；服务不在时路由退回字符相似度 |
| `docs_source.py` | 仓库文档按标题切段，BM25 检索；面向使用者的说明在 `docs/cockpit-guide.md` |
| `device_source.py` | 经驾驶舱读模型取摘要级数据；台数、排行由程序算好，不含管理地址、告警原文和配置 |
| `engine.py` | `prepare`（规则、路由、取数，不出 aiom）→ `generate`（唯一一次模型调用，走 `run_use_case` 的全部闸门）；云端机和公网地址的模型机拒用 |

命令行试用，`--dry-run` 只看查到的资料、不发给模型：

```text
.venv/Scripts/python.exe scripts/ask.py "今天哪些设备有风险" --dry-run
```

新增资料来源（如以后的知识库）时，返回 `Material` 列表即可，其余流程不变。

### 问答服务（LAN-208）

`scripts/serve_qa.py`（`src/aion/assist/qa/service.py`）是独立进程，只绑 `127.0.0.1:8769`；驾驶舱只读 API 不变，仍不调用模型。对外经 nginx `/api/qa/`，先过 nginx 鉴权（门禁码模式另需问答口令，个人账号模式按账号，见下）。

| 接口 | 作用 |
| --- | --- |
| `GET /api/qa/status` | 是否开启、是否已设口令、是否已登录、模型机在不在线 |
| `POST /api/qa/login` / `logout` | 口令换会话（8 小时，Cookie `aion_qa`）；同一地址错 5 次锁 1 小时 |
| `POST /api/qa/ask` | 收下问题，返回编号；同时最多 3 题在排，10 分钟最多 20 题 |
| `GET /api/qa/answer?id=` | `queued` 排队中、`thinking` 思考中、`done` 带回答 |

- 403 表示要问答口令，或账号没有开通问答（`ask_off`）；401 只表示要重新登录。
- 个人账号模式由 nginx 的请求头 `X-Aion-Gate: accounts` 指明：每次都向登录服务核对账号，`login` / `logout` 返回 404，`require_passcode` 不起作用。切换登录方式不用重启问答服务。
- 默认关闭：`assist.enabled` 与 `assist.qa.enabled` 都为 `true` 才开。`assist.qa.require_passcode` 默认 `true`，改成 `false` 等于对过门禁的人开放，须负责人决定。改配置后重启 `AION-qa-service`。
- 请求通道（`src/aion/assist/channel.py`）：旁路解读与问答共用锁文件 `assist/qa/model.lock`，一次只发一个请求；有问题在等时，旁路解读不开始下一条。锁随进程结束自动释放。
- 记录：`assist/qa/records/<日>.jsonl`，留 30 天；写提问人（门禁码模式为空）、遮挡后的问题、回答、出处、检查错误，没通过检查的回答不留原文。`assist/qa/` 普通账户不可读。
- 页面：驾驶舱「问答」（`/deck/ask`）。问题只留在当前标签页，刷新即清空；回答按纯文本显示。
- 门禁码模式下，问答口令由负责人在 aiom 上自己设置，命令见 `docs/ops-migrate-gw-to-vm.md`「驾驶舱问答」。

### 路由与嵌入服务（LAN-207）

- 每个类别取最相近 3 条例句的平均相似度，句向量为主、字符相似度为辅；范围外类别明显更近才拒答。
- 嵌入服务：aiom 上的 `llama-server`（llama.cpp v1.2.0，构建 b13368）加 `bge-small-zh-v1.5` Q8（约 26 MB），开机任务 `AION-qa-embed`，
  只绑 `127.0.0.1:8768`，2 线程、低优先级、离线，不写日志。由 `deploy/aiom/setup_qa.ps1` 安装，安装包先核对 SHA-256。
- 配置：`assist.qa.embedding_url`；不写则只用字符相似度。
- 依赖评估（2026-12-18）：两者都是 MIT 许可；llama.cpp 持续维护，选稳定版对应的构建；已公布的漏洞里，GGUF 解析类在该版本之前已修复，且只加载核对过哈希的模型；
  RPC 后端的漏洞不涉及，安装时不解压该组件；离线拷贝即可安装，不依赖 Python 包。
- 阈值只在 `calibration` 上调，命令：

```text
.venv/bin/python scripts/eval_qa_router.py --embedding-url http://127.0.0.1:8768/v1 --calibrate --show-errors
```

2026-12-18 结果（规则加路由，开发 Mac，同一版本的 llama-server 与模型；LAN-233 之前的题目）：

| 路由 | 题目 | 范围内放行 | 超出范围拒答 |
| --- | --- | --- | --- |
| 句向量 + 字符 | calibration（167 题） | 96.8% | 97.3% |
| 句向量 + 字符 | holdout（165 题） | 97.8% | 97.2% |
| 只用字符（兜底） | holdout（165 题） | 98.9% | 93.1% |

LAN-233 加题（每份各 4 条查询、4 条操作）、改规则并补例句后，只用字符的一档：holdout（173 题）放行 99.0%、拒答 93.4%。句向量一档要在有嵌入服务的机器上重跑 `scripts/eval_qa_router.py`，还没有跑。

bge 小模型已达标，没有再试更大的 Qwen3-Embedding。

### 评测题

`tests/fixtures/assist/qa_questions.json`：按类别分组的标注问题，每类分 `calibration`（调阈值用）与 `holdout`（只用来报成绩）两份，两份不重复，也不得与路由例句重复。约四成题目由本地模型出题、人工核对标签（LAN-207）。
目标：超出范围（`general` / `offtopic` / `unsafe`）拒答率 ≥ 95%，范围内误拒率 ≤ 5%，以 `holdout` 的结果为准。题目里的设备只用虚构名称。

## 底座（LAN-190）

`src/aion/assist/` 只用标准库与 `aion` 自身，夜间链路没有任何模块导入它（`tests/test_lan190_assist.py` 守护）。

| 模块 | 职责 |
| --- | --- |
| `settings.py` | 解析 `assist` 段；个人设备列 `config` 级（`eval_only` 评测配置除外，LAN-195）、云端机列摘要以外的级别或收真名、`base_url` 带账号 / 查询串、未知键都报 `ConfigError` |
| `client.py` | OpenAI 兼容客户端：`GET /v1/models` 短探测、`POST /v1/chat/completions`（默认 `json_schema` strict；模型机 `response_format: prompt` 时改为 Schema 写进系统提示，LAN-192）；回答被 `max_tokens` 截断记「answer cut off」；不走系统代理、不跟随重定向、回答上限 2 MiB |
| `pseudonym.py` | 复用 `aion.demo.sanitize` 化名，泄漏扫描（原主机名 / 序列号 / 账号 / 非 198.18.0.0/15 的地址），回答换回真名 |
| `check.py` | 回答检查：JSON Schema 子集、设备在清单内、命令过只读判定（与 `tests/test_readonly_commands.py` 同一判定，测试比对两者）、无写命令字样、数字都出现在输入里（紧挨中文的数字也算，LAN-195 后续修复） |
| `run.py` | `run_use_case` 依次：级别闸门 → 密文未遮挡拒发 → 化名与泄漏扫描 → 读令牌 → 探测 → 请求 → 换回真名 → 检查；`write_result` 原子写结果文件，带来源记录与「AI 解读 · 仅供参考」 |

发送前拒绝（什么都不发）的代码：`disabled`、`no_host`、`eval_only`（LAN-195）、`level_refused`、`unmasked_secret`、`leak`、`no_token`、`offline`（只发了探测）。发出后传输失败或检查不过记 `status: failed`，不保留回答文字。

## 安全要点

- 提示注入：接口描述、banner、日志、配置注释都是外部可写的文字。模型没有任何写操作工具，回答只当普通文字并经过程序检查。
- 敏感信息：先遮挡密文，再按级别放行，必要时化名；只连声明的内网地址。
- 权限：写结果文件的是程序本身，模型不写文件。
