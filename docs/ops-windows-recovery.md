# Windows 日批手动恢复与漏窗恢复协调器（协调器暂不部署）

**2026-12-05 决定（LAN-110）：恢复协调器暂不部署。** 日批链的残余风险改为「驾驶舱只读监测 + 本文手动恢复」：

- 驾驶舱总览显示「今晚流水线 n/4」，任何一段不是完成就亮警示条并指向本文，见下文「今晚流水线（驾驶舱）」。
- 出问题时由人按下文「手动恢复」处置。驾驶舱不补跑，不自动采集，不跑 `--all`。
- 2026-12-12（LAN-186）起，锁冲突先有限等锁、basic 有硬时限，见下文「等锁与 basic 时限」。
  这样前一段晚结束时后一段不再直接跳过；只有等过上限仍拿不到锁，或 basic 被时限终止，才需要人处置。
  aiom 2026-12-12 部署 `d30e999`，首晚 2026-12-13 四段 `exit=0`、无等锁也无超时；负责人接受残余风险，Phase 6 收口。
- 重新考虑部署协调器的触发条件：某天出现 `skip=lock`，或 basic 时长超过 30 分钟。
  依据：aiom 2026-11-24 → 2026-12-05 共 48 段全部 `exit=0`，basic 约 4 分钟，离 standard 还有约 56 分钟。

协调器代码（LAN-130，`78b48d7`，PR #62）仍在 main，没有注册到任务计划程序，`config/recovery.yaml` 不存在，
仓库里只有未批准的 `config/recovery.example.yaml`。四个日批的名称、时刻（02:30 / 03:30 / 04:00 / 04:15）、
任务计划的执行时限和 `StartWhenAvailable` 都没有改，也没有 `EndBoundary`。basic 包装自己的 50 分钟硬时限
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

## 今晚流水线（驾驶舱，LAN-110）

驾驶舱 API `/api/pipeline` 在每次请求时现算采集机本地今天的四段状态（`src/aion/cockpit/pipeline.py`），
不写进索引（索引本身由可能被跳过的登记段重建）。它只读阶段日志 `logs/<前缀>-<日>.log` 和落盘产物，
完成与否用协调器同一套判定 `aion.recovery.state.classify_stage`。它不拿 pipeline 锁，不启动任何阶段，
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
- 包装在解析数据根之前写 `skip=lock`：设了 `$env:AION_DATA_ROOT` 就写那里的 `logs/`，否则写程序根的 `logs/`。
  驾驶舱两处都读。aiom 是未拆布局，两处是同一目录。

## 手动恢复（runbook）

先看驾驶舱「今晚流水线」哪一段不是完成，再按顺序处理：上游没完成，下游不要先补。所有操作在 aiom 上做，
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
   `start`：驾驶舱按最后一对 `start` / `exit` 与 summary 判定，协调器的严格判定仍视为含糊（它不部署）。
   不要直接跑 `collect.py --all`（绕过锁和阶段日志）。**不回采历史日期**：过了当天的漏采只记录，不补。
4. **含糊。** 不要补跑。先读阶段日志和 `data/<日>/summary_*.json`，弄清是中断、重复启动还是日志读不出，
   把结论记到 Linear 再由负责人决定。日志里有 `start` 无 `exit` 且早已结束的，是被中断的批次。
5. 处理完刷新驾驶舱，四段应为 4/4。在 Linear 记一笔（日期、哪一段、原因、做了什么）。
   出现 `skip=lock` 或 basic 超过 30 分钟时，按上文触发条件重新评估协调器。

## 协调器背景（代码已合并，暂不部署）

2026-10-19 的部署前只读预检结论是 `READY_FOR_OPERATOR_DECISION`。
现有配置和设备清单里没有可安全推荐的办公网探测锚点。
负责人没有批准 host、port、timeout，以及失败时是否允许备用目标。
该预检不是部署批准。这个锚点是为旧采集机 gw（会离开办公网的笔记本，2026-12-13 已退役）设计的；
现行采集机 aiom 常驻办公网，前提已经变了，重新考虑部署时应先重评是否还需要探测。

`StartWhenAvailable` 开着，不等于四个独立任务会按依赖顺序自动补跑，也不是本协调器。
2026-10-15 的 standard、日报、登记没有被补上。16:46 与 2026-10-16 00:23，
`NumberOfMissedRuns` 仍为 1。任务计划程序操作日志当时关闭，没有事件证明引擎因某一确定原因跳过。
不要把空的 `EndBoundary` 写成已经证实的跳过原因。
2026-09-25、2026-09-26、2026-10-08 有多个日批同一秒启动，日报和索引的顺序是错的。
那几次启动早于 pipeline 锁。现在的包装抢不到锁就退出码 3，不会排队按顺序补跑。
不要为了让补跑生效而给四个日批加 `EndBoundary`。

这不是 `READY_FOR_PRODUCTION`。main 上的阅读器修改不证明现网 dev-05 的分页遗漏已经消失，
也不关闭 LAN-121。不回补 2026-10-15 已经落盘的 basic 产物，也不补造该日缺失的 standard、
日报、登记或索引。修改本文不是授权：不得据此注册恢复任务、修改任务计划程序，或回填 2026-10-15。
当天的手动补跑只按上文「手动恢复」的条件做。

## 两把锁

锁在程序根，不在数据根。冲突路径因此不必先启动 Python，也不必先解析数据根。

| 文件 | 谁拿 | 作用 |
| --- | --- | --- |
| `temp/recovery/pipeline.lock` | 四个日批包装，以及协调器真正跑某一段时 | 全链路同一时刻只进一个阶段 |
| `temp/recovery/coordinator.lock` | 协调器整段检查或 `--watch` | 同一时刻只允许一个协调器编排 |

实现是 Windows `CreateFileW` 独占打开（不共享），句柄可继承。不是写着 PID 和时间的普通文件，
也不在持有四小时后抢锁。旁边的 `*.note.json` 只记诊断，获取锁时不读它。遗留句柄、PID 重用、
异常退出都保持 fail-closed：打不开就停，不偷锁。

父 PowerShell 退出后，已经继承该句柄的采集子进程仍持有锁，直到该子进程结束。内核在最后一个
句柄关闭时释放。协调器在进程内跑阶段脚本，不调用四个包装脚本，避免父子再抢同一把锁。它先拿到
pipeline 锁，再重读当天产物：已经完成就跳过，含糊就停止。

周清理和驾驶舱启动脚本不拿这两把锁。

## 退出码

协调器：

| 码 | 含义 |
| --- | --- |
| 0 | 本轮没有要做的事：还没到点，或当天四段都已完成 |
| 1 | 不作为协调器自己的结果。采集批次 exit 1 且计数一致时，协调器把它当成已完成 |
| 2 | 用法错误 |
| 3 | 锁被占用而跳过，或开放 `start` 属于正持锁运行的活跃阶段（`stage_running`）。不是阶段失败，也不是完成。稍后的检查可以再试 |
| 4 | fail-closed：锁错误、跨本地午夜、探测未批准或失败、产物含糊（含阶段日志存在但读不出来的 `log_unreadable`）、跑完仍不完整、检查预算耗尽但当天仍有阶段未完成（`checks_exhausted`）、阶段输出日志无法落盘（`stage_log_open_error`） |

四个包装仍回传原来的 0 / 1 / 2。新增的 3 是 pipeline 忙（含等锁超时），4 是打不开锁。3 和 4 都写在正常
`start` 行之前，日志里是 `skip=lock`，不会看起来像阶段已经开始。5 只有 basic 会回传：到硬时限被终止（LAN-186）。

## 状态机

每次检查都重读采集机本地今天的产物，不复用上一次的快照。业务日在进入时冻结。检查过程中本地
日期变了就停，退出码 4，原因 `date_changed`。协调器在拿到 pipeline 锁之后、写 `start` 行与
执行阶段命令之前，还会再验一次本地日期：探测或锁等待跨过午夜时，不写任何标记，也不启动阶段。

未到原计划时刻的阶段不启动：basic 02:30、standard 03:30、report 04:00、registration 04:15。
顺序仍是 Basic、Standard、日报、登记加索引。

采集（basic / standard）：

- 完整批次可以带单台失败。恰好一对 start 与 exit，summary 的 profile、`mode=all`、日期和计数
  与 exit 一致：exit 0 且 `failed=0`，或 exit 1 且 `failed>0`（例如 21/22），都算完成，不再 SSH。
- 没有包装日志、但 summary 自洽，也算完成。
- 有 start 没有 exit 时先看 pipeline 锁：锁被别的进程持有，说明这个开放 start 属于正由活跃
  日批运行着的阶段，退出码 3（`stage_running`），睡一个间隔后重读，等它写出 exit；锁空闲的
  开放 start 是孤立现场，含糊停止，退出码 4（`start_without_exit`）。有 meta 没有 summary、
  出现第二次 start、summary 与日志矛盾：含糊，停止。不自动再跑会覆盖当天 `raw/` 与 `data/`
  的全量采集。
- 阶段日志文件存在但读不出来（被别的句柄独占或编码损坏）同样含糊（`log_unreadable`），不当作
  「没有日志」处理：即使旧 summary 自洽，也不能据此把该阶段判成完成。采集、日报、登记一律如此。

日报：

- 两段采集都完成之后才看日报。包装 exit 0 不够。
- `analysis.json` 与 `daily_inspection.html` 都要在。两个 profile 的 `present` 为真、
  `incomplete` 为假，`finished_at` 等于对应 summary，生成时间不早于两份 summary。
- 日志里没有未闭合的 start，并且此前已经收尾的 start 少于两次时，允许修一次。修完再分类。
  仍不完整则停，原因 `not_complete_after_run`，不进入登记。
- 已经有两次 start 而产物仍旧，视为含糊（`duplicate_start`），不再修。

登记与索引：

- 日报完成之后才看。不把 exit 0 当成完成。
- `registration.xlsx` 不早于 `analysis.json`。`day_index` 里 analysis、html、xlsx 三列都为有，
  `rebuilt_at` 不早于日报生成时间，八个 profile 计数与两份 summary 一致。
- 读不了索引视为含糊。修复次数与日报相同：最多一次，修完再分类，仍不对就停。

四段都完成之后，后续检查是 no-op，退出码 0，不再采集，也不再改写报告和索引。

`--watch` 默认每 300 秒重读一次，最多 72 次（约 6 小时，覆盖 00:00 启动经过 02:30 / 03:30 /
04:00 / 04:15 四个时刻的全部等待与执行，并留出锁重试余量）。这一整段持有 coordinator 锁。
还没到点就睡到到点或间隔，两者取较短。pipeline 忙则睡一个间隔再读；开放 `start` 属于活跃
阶段（`stage_running`）时同样睡一个间隔再读。

次数用尽时绝不把未完成冒充成功：最后一次仍是 pipeline 锁冲突则退出码 3、原因
`retries_exhausted`（日志带 stage），下次再启动协调器仍可补齐；仍有阶段未完成或未到点则
退出码 4、原因 `checks_exhausted`，日志带 `pending_until`。预算的最后一次检查不睡向目标
再退出，任何睡到点之后必有下一次状态检查。跨本地午夜立即停止（`date_changed`）。
单次检查遇到 pipeline 忙立刻退出码 3。

恢复只处理进入时的本地今天。阶段命令沿用各脚本的当天默认行为，不传历史日期，也不传重建全部
历史索引的开关。不回补 2026-10-15。

## 恢复阶段输出日志

四个包装把阶段 Python 的 stdout/stderr（`python -u ... 2>&1`）追加进日批日志，而日批日志同时
是状态机解析 `start` / `exit` 标记的日志。恢复路径不把未经规范化的原始阶段输出混进这份标记日志：
协调器在进程内跑阶段脚本时，把 `sys.stdout` 与 `sys.stderr` 指到独立的
`logs/recovery-{stage}-{day}.log`，内容是 `recovery begin stage=... day=...` 行、该段的
stdout 与 stderr、`recovery end stage=... exit=N` 行；协调日志里的 `stage_output` 行把阶段输出
与协调器执行记录关联。跨 fd 的裸输出（`os.write(1, ...)`）不采集；退出码与异常原样传递。

输出日志打不开时（`stage_log_open_error`，退出码 4）不跑该阶段、也不写 `start` 行，阶段保持
not_started，稍后可重试。收尾写失败只记 `stage_log_error`，不吞异常、不改退出码；完成与否始终
由产物分类判定，日志问题不会把未完成阶段判成完成。

## 为什么采集不能自动重跑，日报和登记可以修一次

采集全量会重写当天 `raw/` 与 `data/`。日志里出现第二次采集 start 时，看不出第一次是否写到一半，
所以一律含糊，不自动重跑。

日报和登记只写报告与派生索引。前一次 start 已经有 exit，并且还没有第二次 start 时，产物仍旧
可以再生成一次。跑完仍不对就停，不把下一段当成可以开始。

## 探测

模板是 `config/recovery.example.yaml`：`approved: false`，`targets` 为空。
`config/recovery.yaml` 在 `.gitignore` 里。该文件当前不存在，本文也不创建它。
在负责人另行批准目标，并且操作者写成该文件、把 `approved` 设为 true 之前，
协调器拒绝启动任何阶段，原因 `probe_unconfigured`，并且不调用探测函数。未到点的等待和已经完成
的 no-op 不探测。非法 YAML 或端口是 `probe_config_invalid`，退出码 4。

`allow_fallback` 默认 false，只探列表里的第一个目标。仓库里不写猜测的办公网地址、网关或设备。
测试用注入的探测函数，不打生产网络。

## 部署（暂不部署，2026-12-05 决定；本文不授权）

下列步骤是以后若负责人另行批准时要核对的记录，不是现在要做的事。
本文不注册任务，不创建 `config/recovery.yaml`，不改四个日批，不回填 2026-10-15。
2026-10-19 的预检没有可安全推荐的探测候选。不要从设备管理地址猜测主机或端口。

1. 负责人先书面批准稳定的办公网主机、端口、超时，以及第一个目标失败时是否允许备用
   （`allow_fallback`）。批准之后才写入 `config/recovery.yaml`，并把 `approved` 设为 true。
   不要提交该文件。
2. 为同一采集账户注册一条交互式登录任务，`MultipleInstances=IgnoreNew`。动作只跑
   `scripts/run_recovery_check.ps1`。有界轮询在脚本里。不要再加第二个重复触发，不要加 `EndBoundary`。
3. 不要给四个日批打开补跑。不要改它们的名称、时刻、时限或 `StartWhenAvailable`。
4. 这条登录任务不是第五个日批。周清理和驾驶舱仍不在这条链上。

本文不注册、不启动、不修改任何生产任务。

## 回滚

- 若曾经注册过恢复任务，注销该任务。不要删四个日批，也不要改它们的时刻或 `StartWhenAvailable`。
- 从四个包装脚本去掉对 pipeline 锁的调用，使它们回到加锁之前的行为。
- 不要删除 2026-10-15 的 basic 产物。

## 尚需现场确认

- 探测用哪一台稳定主机、哪一个端口、超时多少，以及失败时是否允许备用目标。
  2026-10-19 的只读预检没有可安全推荐的候选。这些值都还没有批准。
- 登录任务的注册窗口。本文不注册、不触发。
- 若上线后要回滚，从四个包装撤锁的维护窗口。
- 上述任何一项都不是本文已经授予的权限。
