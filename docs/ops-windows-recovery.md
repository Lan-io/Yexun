# Windows 日批手动恢复

**2026-12-18 决定（LAN-201）：漏窗恢复协调器不做，从架构图与本文移出。** 日批链的残余风险由「顺序日批 + 有界等锁 + 驾驶舱只读监测 + 本文手动恢复」承担：

- 驾驶舱「采集」页显示当天四段的状态；有一段需要处置时，「今日」页写「昨夜日批 n/4」和哪一段没完成，并指向本文，见下文「日批状态（驾驶舱）」。
- 出问题时由人按下文「手动恢复」处置。驾驶舱不补跑，不自动采集，不跑 `--all`。
- 2026-12-12（LAN-186）起，锁冲突先有限等锁、basic 有硬时限；2026-12-14（LAN-196）起 aiom 用一个入口按序跑四段，
  前一段晚结束时后一段顺延，不再有固定时刻撞车。

不做协调器的理由：

1. 它要解决的问题已经没有了。协调器（LAN-130）原本是给会离开办公网的旧采集机 gw 设计的：漏过时刻后在本地当天串行补跑，
   并在补采前探测办公网锚点。gw 已于 2026-12-13 退役；aiom 常驻办公网，探测前提不成立（LAN-142 也没找到安全锚点）。
2. 撞车与漏跑已由更简单的机制覆盖：顺序日批（LAN-196）消除了四段时刻冲突，有界等锁与 basic 硬时限（LAN-186）兜住异常，
   驾驶舱的日批状态让漏跑当天就能看见。aiom 现存日志里没有一次 `skip=lock` 或 `timeout=stage`（2026-12-18 查），basic 约 4 分钟。
3. 自动补采风险大于收益。全量采集会覆盖当天 `raw/` 与 `data/`，含糊时只能停；而一个多段编排器要注册新任务、批准探测目标、
   维护回滚窗口，维护成本与只读单机的定位不相称。补跑一年也就几次，人按本文处置更可控。

协调器代码（LAN-130，`78b48d7`，PR #62）从未注册到任务计划程序，`config/recovery.yaml` 从未创建，
2026-12-18 经负责人确认删除（LAN-202）。`aion.recovery.state`（完成判定）与 `aion.recovery.lock`（锁）仍被日批包装、
驾驶舱的日批状态和每天 13:00 的模型任务使用，保留。

四个日批的名称、执行时限和 `StartWhenAvailable` 都没有改，也没有 `EndBoundary`。basic 包装自己的 50 分钟硬时限
（LAN-186）在任务的 3 小时执行时限之内，是负责人 2026-12-12 同意的。

## 等锁与 basic 时限（LAN-186）

四个包装仍在写 `start` 之前抢程序根 `temp/recovery/pipeline.lock`。

| 阶段 | 锁被占用时 | 上限 | 依据 |
| --- | --- | --- | --- |
| basic 02:30 | 立即跳过，退出码 3（第一段，不等） | 采集硬时限 3000 秒 | 02:30 起最晚 03:20 结束，离 standard 还有 10 分钟；平时约 4–5 分钟 |
| standard 03:30 | 每 15 秒重试 | 等 1500 秒 | 最晚 03:55 放弃，留 5 分钟给 report |
| report 04:00 | 每 15 秒重试 | 等 600 秒 | 最晚 04:10 放弃，留 5 分钟给 registration；任务时限 30 分钟 |
| registration 04:15 | 每 15 秒重试 | 等 1200 秒 | 末段；等满后仍剩 10 分钟任务时限给登记与重建索引 |

- 要等时，先在阶段日志写 `wait=lock stage=<段> max=<秒>s`；拿到锁写 `lock=acquired stage=<段> waited=<秒>s`，再照常写 `start`。
  第一次就拿到锁时不写这两行，日志与以前一样。
- 等满仍拿不到：`skip=lock reason=wait_timeout stage=<段> waited=<秒>s`，退出码 3，不启动 Python（以前的立即跳过是 `pipeline_busy`）。
  打不开锁仍是 `lock_error`，退出码 4，不重试。
- basic 到时限：包装结束 Python 进程树（只结束 `python*.exe` 子进程，不动 PowerShell 和控制台），写
  `timeout=stage stage=basic limit=3000s` 和 `exit=5`，在 `finally` 里放锁。退出码 5 与设备失败（1）区分开。
  采集文件都是临时文件加 `os.replace` 写入，中途结束最多留下 `*.tmp`，不会有写了一半的 JSON；当天 basic 不完整，按下文手动恢复。
- 时限与等待上限是包装脚本参数的默认值（`-TimeoutSeconds`、`-LockWaitSeconds`、`-LockPollSeconds`），任务计划不传参数；参数只给测试用。
- 守护测试：`tests/test_lan186_lock_wait.py` 核对上表的上限与计划时刻、任务时限是否相容，并在 Windows 上用临时仓库跑真包装。

## 顺序日批（LAN-196，2026-12-14 经负责人同意在 aiom 上切换）

四个固定时刻的任务靠锁和等锁互相让路，前一段一慢后一段就要等锁或跳过。顺序日批用一个入口按序跑四段，去掉这类撞车：

- 入口 `scripts/run_nightly.ps1`（任务 `AI-OM-nightly`，02:30，任务时限 4 小时）：basic → standard → report → registration，
  上一段退出才开始下一段。每段仍是原包装（自己拿 pipeline 锁、写 `start` / `exit`、basic 仍有 3000 秒硬时限），日志与以前一样。
- 某段失败，后面的照样跑；每段结果写进数据根 `logs/nightly-<日>.log`（`start mode=sequential`、`stage=<段> begin` / `end code=<码>`、`end failed=<段或 none>`）。
- 每段另有外层时限（basic 3300 / standard 3000 / report 1800 / registration 1800 秒，合计不到 3 小时）。超时结束该段整个进程树（连带释放 pipeline 锁），
  在该段日志补 `timeout=stage ... by=nightly` 与 `exit=5`，然后继续下一段。
- 入口自己只拿 `temp/recovery/nightly.lock`（两次顺序日批不会重叠，被占退出码 3），段与段之间不占 pipeline 锁。
- 驾驶舱：顺序日批进行中，还没轮到的段显示「排队中」，刚开始还没写 `start` 的段显示「启动中」，不再按旧的固定时刻判「未运行」或「受阻」；
  除 basic 外时刻栏显示「随后」。当天或前一天有顺序日批记录即视为顺序模式（`/api/pipeline` 的 `mode`）。

切换与回退（`deploy/aiom/register_aiom_tasks.ps1`，管理员 PowerShell，在 aiom 上；切换须负责人点头）：

| 命令 | 结果 |
| --- | --- |
| `-Sequential` | 启用 `AI-OM-nightly`；四个阶段任务保持启用但**去掉触发器**，只供手动单段重跑 |
| `-Fixed`（同 `-Enable`） | 回退：四个阶段任务恢复 02:30 / 03:30 / 04:00 / 04:15 触发，停用 `AI-OM-nightly` |
| 不带开关 | 只轮换密码，各任务的启用状态与触发器保持原样（无触发器的阶段任务仍无触发器） |

顺序模式下手动单段重跑照旧：`Start-ScheduledTask -TaskName AI-OM-report-daily` 等（任务仍启用，只是没有触发器）。
不要在顺序日批还在跑时手动启动单段：它会等 pipeline 锁，并可能挤到顺序日批的下一段。守护测试：`tests/test_lan196_nightly.py`。

## 日批状态（驾驶舱，LAN-110）

驾驶舱 API `/api/pipeline` 在每次请求时现算采集机本地今天的四段状态（`src/aion/cockpit/pipeline.py`），
不写进索引（索引本身由可能被跳过的登记段重建）。它只读阶段日志 `logs/<前缀>-<日>.log` 和落盘产物，
完成与否用 `aion.recovery.state.classify_stage` 判定（规则见下文「完成判定」）。它不拿 pipeline 锁，不启动任何阶段，
不写数据根，索引只读临时副本。

| 状态 | 含义 | 警示 |
| --- | --- | --- |
| 完成 | 产物齐且自洽（采集 exit 1 但计数一致，即部分设备失败，也算完成） | 否 |
| 未到点 / 待启动 | 还没到计划时刻，或过点不到 10 分钟、日志里还没有记录 | 否 |
| 运行中 | 有 `start` 无 `exit`，且 `start` 不到 60 分钟 | 否 |
| 等锁中 | 有 `wait=lock`、还没有结果，且没超过 `max` 加 5 分钟（LAN-186） | 否 |
| 完成 · 等锁 N 分 | 完成，但这一次先等了 N 分钟锁 | 否 |
| 跳过 | 日志里有 `skip=lock`（`wait_timeout` 等锁超时 / `pipeline_busy` 锁被占用 / `lock_error` 锁打不开），之后没有再启动 | 是 |
| 超时 | basic 到硬时限被终止（`timeout=stage` + `exit=5`），锁已释放 | 是 |
| 失败 | 最后一次 `exit` 不是 0，产物不完整 | 是 |
| 受阻 | 上游采集或简报未完成，本段产物不能算数 | 是 |
| 未运行 | 过点 10 分钟以上，日志和产物都没有 | 是 |
| 含糊 | 开放 `start` 超过 60 分钟、`wait=lock` 超过上限仍无结果（`wait_without_outcome`）、日志读不出、exit 0 但产物不是最新等 | 是 |

- 云端演示与示例数据根（有 `DEMO_MANIFEST.json`）、没有 `logs/` 的数据根显示「无数据」，不伪造状态。
- aiom 上驾驶舱服务账户 `aionweb` 对 `logs/` 只读：程序根的 Users 只读继承已覆盖，`deploy/aiom/setup_aion_web.ps1`
  另外显式授权（LAN-110）。显示「驾驶舱账户读不了 logs/」时，在 aiom 上用管理员重跑该脚本。
  挂起清单只写 `config\holds\`（LAN-230）：同一脚本和 `setup_aiomsvc.ps1` 给 `aionweb` 该目录的修改权，不给整个 `config\`。
- 包装在解析数据根之前写 `skip=lock`：设了 `$env:AION_DATA_ROOT` 就写那里的 `logs/`，否则写程序根的 `logs/`。
  驾驶舱两处都读。aiom 是未拆布局，两处是同一目录。

## 手动恢复（runbook）

先看驾驶舱「采集」页哪一段不是完成，再按顺序处理：上游没完成，下游不要先补。所有操作在 aiom 上做，
避开 02:30–04:30（手动启动的阶段会占住 pipeline 锁，当晚后面的计划阶段只能等锁，等满就 `skip=lock`）。
本节不授权回采历史日期，也不授权绕过包装直接跑 `collect.py`。

1. **先确认没有正在跑的阶段。** 状态是「运行中」就等它结束。查锁和任务：

   ```powershell
   Get-ScheduledTask -TaskName 'AI-OM-*' | Get-ScheduledTaskInfo | Format-Table TaskName,LastRunTime,LastTaskResult
   Get-Content C:\ai-om-platform\logs\standard-all-$(Get-Date -Format yyyy-MM-dd).log -Tail 20
   ```

2. **日报或登记缺失 / 受阻 / 失败，且两段采集都是完成。** 只从已落盘数据重建，不采集，随时可做，
   历史日期也可以（带 `--date`；2026-10-08 仍待负责人决定，见 `PROGRESS.md` §3）。在 aiom 程序根用管理员 PowerShell：

   ```powershell
   cd C:\ai-om-platform
   .venv\Scripts\python.exe scripts\generate_daily_report.py --date <YYYY-MM-DD> --no-markdown
   .venv\Scripts\python.exe scripts\generate_registration.py --date <YYYY-MM-DD>
   .venv\Scripts\python.exe scripts\rebuild_cockpit_index.py --date <YYYY-MM-DD>
   ```

   当天的也可以直接启动对应任务（以 `aiomsvc` 身份、拿 pipeline 锁、写阶段日志，驾驶舱随之变为完成）：
   `Start-ScheduledTask -TaskName AI-OM-report-daily`，结束后再 `Start-ScheduledTask -TaskName AI-OM-registration-daily`。

3. **standard 或 basic 被跳过 / 未运行 / 失败。** 只允许**当天**、由负责人明确要求后补跑一次，用对应任务：

   ```powershell
   Start-ScheduledTask -TaskName AI-OM-standard-daily   # basic 用 AI-OM-basic-daily
   ```

   它会重写当天该 profile 的 `raw/` 与 `data/`，所以先按 `PROGRESS.md` §4 复制并记下哈希。
   等它写出 `exit=` 行，再按第 2 步顺序启动 report、registration 两个任务。补跑前失败过一次的，日志里会有两次
   `start`：驾驶舱按最后一对 `start` / `exit` 与 summary 判定。
   不要直接跑 `collect.py --all`（绕过锁和阶段日志）。**不回采历史日期**：过了当天的漏采只记录，不补。
4. **含糊。** 不要补跑。先读阶段日志和 `data/<日>/summary_*.json`，弄清是中断、重复启动还是日志读不出，
   把结论记到 Linear 再由负责人决定。日志里有 `start` 无 `exit` 且早已结束的，是被中断的批次。
5. 处理完刷新驾驶舱，四段应为 4/4。在 Linear 记一笔（日期、哪一段、原因、做了什么）。
   出现 `skip=lock` 或 basic 超过 30 分钟时，在 Linear 记录，由负责人决定是否调整等锁上限或时限。

## 锁

锁在程序根，不在数据根。冲突路径因此不必先启动 Python，也不必先解析数据根。

| 文件 | 谁拿 | 作用 |
| --- | --- | --- |
| `temp/recovery/pipeline.lock` | 四个日批包装 | 全链路同一时刻只进一个阶段 |
| `temp/recovery/nightly.lock` | 顺序日批入口 `run_nightly.ps1`（LAN-196） | 两次顺序日批不重叠 |

实现是 Windows `CreateFileW` 独占打开（不共享），句柄可继承。不是写着 PID 和时间的普通文件，
也不在持有四小时后抢锁。旁边的 `*.note.json` 只记诊断，获取锁时不读它。遗留句柄、PID 重用、
异常退出都保持 fail-closed：打不开就停，不偷锁。父 PowerShell 退出后，已经继承该句柄的采集子进程仍持有锁，
直到该子进程结束。模型任务（`AI-OM-assist`，每天 13:00 启动，LAN-237；03:00 是 LAN-228 的时间）只探测这两把锁，被占时等日批结束（最多 30 分钟），不拿这两把锁；它自己持有 `assist/run.lock`，防止定时和驾驶舱手动执行同时跑。周清理和驾驶舱启动脚本不拿锁。

## 包装退出码

四个包装回传 0（完成）/ 1（有设备失败）/ 2（用法错误）。3 是 pipeline 忙（含等锁超时），4 是打不开锁。3 和 4 都写在正常
`start` 行之前，日志里是 `skip=lock`，不会看起来像阶段已经开始。5 只有 basic 会回传：到硬时限被终止（LAN-186）。

## 完成判定

驾驶舱的日批状态按 `aion.recovery.state.classify_stage` 判定每段是否完成，只读，不启动任何阶段。

采集（basic / standard）：

- 完整批次可以带单台失败。恰好一对 start 与 exit，summary 的 profile、`mode=all`、日期和计数
  与 exit 一致：exit 0 且 `failed=0`，或 exit 1 且 `failed>0`（例如 21/22），都算完成。
- 没有包装日志、但 summary 自洽，也算完成。
- 有 start 没有 exit：pipeline 锁被别的进程持有时是正在运行；锁空闲则是被中断的孤立现场，含糊。
  有 meta 没有 summary、出现第二次 start、summary 与日志矛盾：含糊。
- 阶段日志文件存在但读不出来同样含糊，不当作「没有日志」处理。

日报：两段采集都完成之后才看。`analysis.json` 与 `daily_inspection.html` 都要在，两个 profile 的 `present` 为真、
`incomplete` 为假，`finished_at` 等于对应 summary，生成时间不早于两份 summary。

登记与索引：日报完成之后才看。`registration.xlsx` 不早于 `analysis.json`；`day_index` 里 analysis、html、xlsx 三列都为有，
`rebuilt_at` 不早于日报生成时间，八个 profile 计数与两份 summary 一致。读不了索引视为含糊。

## 为什么采集不能自动重跑，日报和登记可以补一次

采集全量会重写当天 `raw/` 与 `data/`。日志里出现第二次采集 start 时，看不出第一次是否写到一半，
所以一律含糊，由人判断，不自动重跑。

日报和登记只写报告与派生索引。前一次 start 已经有 exit，并且还没有第二次 start 时，可以按「手动恢复」再生成一次。

## 历史备忘

- 2026-10-15 的 standard、日报、登记没有补上，也不回填（`PROGRESS.md` §3）。当时任务计划程序操作日志关闭，没有事件证明跳过原因；
  不要把空的 `EndBoundary` 写成已证实的原因，也不要为补跑给四个日批加 `EndBoundary`。
- 2026-09-25、2026-09-26、2026-10-08 有多个日批同一秒启动，日报和索引的顺序是错的；那几次早于 pipeline 锁。
