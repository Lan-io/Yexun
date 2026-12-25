# 采集机换机：gw → aiom（2026-11）

这是这一次换机的手册：机器、闸门、顺序、验收、切换与 gw 退役。换机已于 2026-12-13 全部完成（阶段 D，LAN-187），gw 不再是回退目标。  
通用换机规则仍以 `docs/ops-windows-migrate.md` 为准，本文不重复，只记这一次的事实与 owner 决定。

## 机器

| 项 | gw（旧，2026-12-13 退役） | aiom（现行生产机） |
| --- | --- | --- |
| 系统 | Windows 11 | Windows Server 2022 21H2，VMware 虚拟机 |
| SSH 别名 | `ssh gw`（现在只作 ZeroTier 断开时到 aiom 的跳板） | `ssh aiom`（ZeroTier + 密钥，口令登录已关，默认 shell 为 pwsh 7） |
| 程序根 | `D:\ai-om-platform`（未拆布局；2026-12-13 已删除） | `C:\ai-om-platform`（未拆布局，同 gw） |
| 办公网地址 | — | 主机配置的 `OfficeIp`（设备侧 ACL 要放行的源地址；不入库，见「主机配置」），下文写作 `<aiom 办公网地址>` |
| 日批 | 2026-11-24 起停用，2026-12-13 四个任务已删除 | 2026-11-24 起启用，是唯一真源 |
| 驾驶舱 | 曾在本机手动启动 `127.0.0.1:8766` | `https://<aiom 办公网地址>/`，个人账号登录后进入（LAN-219），见「驾驶舱」 |

aiom 的系统准备记录（加固前配置备份、安装包、安装日志、私有 CA）在 `C:\ProgramData\aiom-setup\`，仅管理员与 SYSTEM 可读。  
部署模板在仓库 `deploy/aiom/`。

## 账户（owner 决定，2026-11-20）

| 账户 | 用途 | 权限 |
| --- | --- | --- |
| `Administrator` | 运维登录（SSH 密钥 / RDP 6688） | 管理员 |
| `aiomsvc` | 日批与日批后模型任务 | 非管理员；只能被任务计划调起（拒绝本地、RDP、网络登录）；只对运行时目录可写；`raw/` 只有它与管理员可读，`backups/` 另给 `aionweb` 只读 |
| `aionweb` | 驾驶舱 Web（nginx、登录、门禁、只读 API） | 非管理员；同上拒绝登录；对程序根、`data/`、`reports/` 只读；`backups/` 只读（LAN-170，供驾驶舱经 nginx 鉴权原样下载单个 `.cfg`）；`logs/` 只读（LAN-110，供总览「今晚流水线」读日批日志）；`config/holds/` 可写（LAN-230，挂起清单，不给整个 `config/` 写权限）；读不到 `raw/` 与 `aiomsvc` 的 `~/.ssh` |
| `aionqa` | 问答与嵌入服务（`AION-qa-*`） | 非管理员；同上拒绝登录；读取程序根、`C:\aion-qa`（嵌入服务与模型）、摘要与模型令牌；只写 `assist/qa/`（记录与模型锁）与 `C:\ProgramData\aion-qa\` |

任务登录方式为 **Password（不论用户是否登录都运行）**，不是 Interactive：服务器无人登录，补丁重启后 Interactive 任务就不跑了。  
本机替其他本地账户注册 S4U 任务会被拒绝（`E_ACCESSDENIED`），所以用存储口令：注册脚本每次生成随机口令，只交给任务计划程序，不显示、不落盘。  
重新注册一律跑脚本（它会同时重注册该账户的全部任务），不要在任务计划程序界面里单独改某个任务。

- 账户与目录权限：`deploy/aiom/setup_aiomsvc.ps1`（程序根、开发副本对 Users 只读，C 盘根默认的「任意用户可新建文件」已去掉）
- 日批与日批后任务：`deploy/aiom/register_aiom_tasks.ps1`（每次重注册四个阶段任务、`AI-OM-nightly` 与 `AI-OM-assist`，保留启停状态与阶段任务的触发器，`AI-OM-assist` 固定为每天 13:00、时限 2 小时（LAN-237，之前每天 03:00），注册完调用 `assist_run_acl.ps1` 把「启动这一个任务」的权限还给 `aionweb`；`-Test` 加跑临时数据根试跑；`-Sequential` / `-Fixed` 切换顺序日批与固定时刻；`-Enable` 仅切换时用；`-Disable` 回退用；`-EnableAssist` / `-DisableAssist` 开关日批后任务）
- Web：`deploy/aiom/setup_aion_web.ps1`（先要有本机主机配置，见下节）

## 主机配置（LAN-184）

aiom 的办公网地址、ZeroTier 地址、放行网段和主机名不写进仓库，只放在 aiom 本机 `C:\ProgramData\aiom-setup\aiom-host.psd1`（目录仅管理员与 SYSTEM 可读）。
`setup_aion_web.ps1` 每次运行先读它；文件缺失、有未知键或取值不是 IPv4 地址 / 网段 / 主机名时，在改动任何东西之前报错退出。
仓库只放模板 `deploy/aiom/aiom-host.example.psd1`（文档地址）。本文用 `<aiom 办公网地址>` 指代其中的 `OfficeIp`。

首次准备（在 aiom 上用管理员 PowerShell 做一次）：

```powershell
Copy-Item C:\ai-om-platform\deploy\aiom\aiom-host.example.psd1 C:\ProgramData\aiom-setup\aiom-host.psd1
notepad C:\ProgramData\aiom-setup\aiom-host.psd1
```

取值必须与现有私有 CA 和防火墙规则一致（CA 的名称约束只允许当初写进去的 IP 与主机名），可以这样读回：

```powershell
& 'C:\Program Files\Git\ucrt64\bin\openssl.exe' x509 -in C:\ProgramData\aiom-setup\ca\ca.crt -noout -ext nameConstraints
(Get-NetFirewallRule -DisplayName 'AIOM cockpit HTTPS 80/443 (trusted only)' | Get-NetFirewallAddressFilter).RemoteAddress
$env:COMPUTERNAME
```

名称约束里第一个 IP 是 `OfficeIp`，第二个是 `ZeroTierIp`（`127.0.0.1` 不用填），DNS 里 `localhost` 以外的是 `HostName`；`TrustedCidrs` 抄防火墙规则的远端地址，前缀写法（`/24`）或掩码写法（`/255.255.255.0`）都可以。

## 采集闸门

切换前 aiom 不得采集。两道闸相互独立，任一道都能挡住日批：

1. 四个 `AI-OM-*` 任务处于 **Disabled**。
2. inventory `ssh_key` 指向的只读账号私钥 **不在** `C:\Users\aiomsvc\.ssh\`。

解除任一道闸都等于切换，必须 owner 明确批准，按「阶段 C」走。切换前禁止在 aiom 手跑 `collect.py`（任何参数），gw 仍是唯一真源。

## 驾驶舱（owner 决定，2026-11-20）

aiom 上驾驶舱作为常驻服务，地址 `https://<aiom 办公网地址>/`（不带端口；`http://` 自动跳转）：

```text
浏览器 → nginx :80/:443（aionweb）→ 登录 serve_auth.py 127.0.0.1:8770（退回时为门禁 demo_gate.py 127.0.0.1:8767）→ serve_cockpit_api.py 127.0.0.1:8766
```

- 四个开机任务 `AION-web-nginx` / `AION-web-auth` / `AION-web-gate` / `AION-web-cockpit`，崩溃后每分钟重启。不是日批，不进 `AI-OM-*`。
- 三个 Python 服务只绑 `127.0.0.1`；对外只有 nginx，防火墙只放主机配置 `TrustedCidrs` 里的网段（ZeroTier 网段与办公网段）。
- 门禁与云端演示是同一套代码（`src/aion/demo/gate.py`）：同一地址输错 2 次即锁定；`AION-web-gate` 显式传入 `--mode prod` 显示夜巡内网生产门禁页（云端默认 `demo`）。配置与状态在 `C:\ProgramData\aion-gate\`。
- 配置备份下载（LAN-170，`/export/backup/<日>/<设备id>.cfg`）：`AION-web-cockpit` 是计划任务直接起 `python.exe`，它写到 stderr 的 `backup-download …` 行不落盘；aiom 上的下载记录以 nginx `C:\aion-web\nginx\logs\access.log` 为准（时间、来源地址、带日期与设备 id 的请求路径、状态码）；stderr 行里的 `ip` 来自 `X-Real-IP`，只作参考。已知边界：8766 不鉴权，本机账户可绕过 nginx 鉴权直连下载；aiom 上只有 Administrator、`aiomsvc`（本就能读 `backups/`）、`aionweb` 与 `aionqa`，服务账户拒绝交互 / RDP / 网络登录，不要再加可登录账户。
- 门禁码模式下未设门禁码时门禁服务起不来，页面返回 503「夜巡暂不可用」访客提示页，`/api/*` 返回 503 JSON，即默认拒绝；首次部署设置门禁码见下文命令。个人账号模式由 `serve_auth.py`（8770）鉴权，账号库不存在时同样一律 503，见下文「个人账号登录」。
- 访问端导入 CA 时要选「登录」或「系统」钥匙串；选 iCloud 会报 `-25294`（找不到钥匙串）。
- 证书：本机私有 CA（`C:\ProgramData\aiom-setup\ca\`，名称约束只允许主机配置里的两个 IP 与主机名）签发的服务器证书，825 天。到期前跑 `setup_aion_web.ps1 -RenewCert`。
- 访问端信任一次 CA：把 `C:\aion-web\aion-local-ca.crt` 导入本机信任（macOS：钥匙串 → 系统 → 始终信任）。

门禁码只由 owner 设置，不写进仓库、工单或文件。在 aiom 上以管理员运行（交互输入两次），然后启动门禁任务：

```powershell
C:\ai-om-platform\.venv\Scripts\python.exe C:\ai-om-platform\scripts\demo_gate.py --config C:\ProgramData\aion-gate\gate.json --state C:\ProgramData\aion-gate\state.json set-code
Start-ScheduledTask -TaskName AION-web-gate
```

同一组 `--config/--state` 参数配 `status`、`unlock --ip <地址>`、`revoke` 使用。

驾驶舱问答（LAN-207 / LAN-208；说明见 `docs/assist.md`「问答」）：

- 两个开机任务 `AION-qa-embed`（嵌入服务，`127.0.0.1:8768`）与 `AION-qa-service`（问答服务，`127.0.0.1:8769`），账户 `aionqa`，由 `deploy/aiom/setup_qa.ps1` 安装；不动 `AION-web-*` 与 `AI-OM-*` 任务。
- `config/settings.yaml` 的 `assist.qa.enabled: true` 才开启；改完重启 `AION-qa-service`。
- 门禁码模式下，问答口令只由 owner 设置，与门禁码分开。在 aiom 上以管理员运行（交互输入两次，不用重启服务）：

  ```powershell
  C:\ai-om-platform\.venv\Scripts\python.exe C:\ai-om-platform\scripts\demo_gate.py --config C:\ProgramData\aion-qa\gate.json --state C:\ProgramData\aion-qa\state.json set-code
  ```

- 个人账号模式不用问答口令；由管理员在「08 账号与审计」按账号开通，见下文「个人账号登录」。
- 停用：把 `assist.qa.enabled` 改回 `false` 并重启 `AION-qa-service`，或停掉该任务（页面显示不可用，其余页面不受影响）。

### 个人账号登录（LAN-218，2026-12-18 启用）

规则见 `docs/accounts.md`。下面是启用时的步骤，重装时照做；门禁码保留，随时可以退回。两个登录服务同时运行，切换只换 nginx 配置。

1. 按下文「升级驾驶舱」更新代码并重跑 `setup_aion_web.ps1`。它多注册一个 `AION-web-auth`（`127.0.0.1:8770`），建好 `C:\ProgramData\aion-auth\`（只有管理员和 `aionweb` 能读写），登录方式不变。
   问答服务的代码也变了，再重启一次 `AION-qa-service`。
2. 负责人在 aiom 上以管理员运行，建首个管理员（密码在提示处输入，不写进任何文件）：

   ```powershell
   C:\ai-om-platform\.venv\Scripts\python.exe C:\ai-om-platform\scripts\manage_accounts.py init-admin <用户名>
   ```

3. 切换，避开 02:30–04:30。新服务没准备好或 nginx 配置检查不过时不切；切换后驾驶舱应答不对会自动换回：

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\ai-om-platform\deploy\aiom\switch_login.ps1 -Mode accounts
   ```

4. 负责人登录，在「08 账号与审计」里建其他账号、按需开通问答；用一个只读账号确认看得到页面、下载返回 403。

退回门禁码（约几秒，所有人要重新登录；账号和审计保留）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\ai-om-platform\deploy\aiom\switch_login.ps1 -Mode gate
```

重跑 `setup_aion_web.ps1` 会保留当前的登录方式。代码退回 LAN-218 之前的提交再重跑它，就回到门禁码。

### AI 解读改每天 13:00 与「立即执行」（LAN-237）

规则见 `docs/assist.md`「手动执行」。下面是部署、核对和回退；部署须负责人同意，避开 02:30–04:30 和 13:00 前后，不动 `AI-OM-nightly` 与四个阶段任务。

1. 备份（管理员，Windows PowerShell 5.1；目录只有管理员与 SYSTEM 可读）：各 `AI-OM-*` 任务的 XML 和安全描述符，记下 aiom 当前的提交（回退用）。

   ```powershell
   $b = 'C:\ProgramData\aiom-setup\backup-lan237'; New-Item -ItemType Directory -Force $b | Out-Null
   $svc = New-Object -ComObject Schedule.Service; $svc.Connect()
   foreach ($t in Get-ScheduledTask -TaskName 'AI-OM-*') {
     Export-ScheduledTask -TaskName $t.TaskName | Set-Content (Join-Path $b "$($t.TaskName).xml") -Encoding utf8
     "$($t.TaskName) $($svc.GetFolder('\').GetTask($t.TaskName).GetSecurityDescriptor(4))" | Add-Content (Join-Path $b 'descriptors.txt')
   }
   git -C C:\ai-om-platform rev-parse HEAD | Set-Content (Join-Path $b 'commit.txt')
   ```

2. 开发机：合并后的 `main` 推到 aiom（`git push aiom main`），确认 aiom 上 `git -C C:\ai-om-platform rev-parse HEAD` 等于 `origin/main`、工作区干净。
3. aiom 上以管理员重跑 `register_aiom_tasks.ps1`（不带开关，保留各任务当前的启停状态）。这一步会轮换一次 `aiomsvc` 的随机口令（与 LAN-228 部署时相同；授权脚本本身不改密码）；`AI-OM-assist` 变为每天 13:00、时限 2 小时，之后脚本调用 `assist_run_acl.ps1` 授权。
   不要在任务计划程序界面或用 `Set-ScheduledTask` 单独改触发器：任务存的是 `aiomsvc` 的口令，直接改会报凭据错误。
4. 重跑 `setup_aion_web.ps1`（见下「升级」第 3 步）带上新的服务和 `frontend/dist`；它也调用 `assist_run_acl.ps1`（幂等，授权已在则「unchanged」）。授权步骤本身不改任何口令，也不新增 `config\` 的写权限。
5. 核对：
   - `AI-OM-assist` 只有一个每天 13:00 的触发器，没有重复，时限 2 小时，启停状态与部署前一致；`AI-OM-nightly` 仍是 02:30，四个阶段任务不变。
   - `assist_run_acl.ps1` 的输出写着授予 `aionweb`；用备份时的方法再取 `AI-OM-assist` 的描述符，多了一条 `aionweb` 的「读取 + 执行」：任务计划程序把写入的 `(A;;GRGX;;;<aionweb 的 SID>)` 存成等价的 `(A;;0x1200a9;;;<aionweb 的 SID>)`，两种写法都算授权成功；其余任务的描述符与备份相同。
   - 负责人用管理员账号登录总览，看到「AI 解读运行」一栏：模型机不在线时点「立即执行」得「模型机不在线」；在线时变「运行中」，结束后显示结果；用只读账号确认没有这一栏、直接调接口得 403；审计页出现「手动运行 AI 解读」。`aionweb` 不能登录，所以不要试图以它直接跑 `schtasks`，用上面的页面核对。
   - `assist\` 下出现 `run.lock`、`run-state.json`，`aiomsvc` 可写、`aionweb` 只读（`assist\` 原有的授权已够，没有新增）。

回退（顺序执行，各步独立）：

1. 去掉启动权限：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\ai-om-platform\deploy\aiom\assist_run_acl.ps1 -Remove`（只删 `aionweb` 在 `AI-OM-assist` 上的那一条；原描述符见备份的 `descriptors.txt`）。
2. 触发器改回 03:00、时限 5 小时：检出部署前的提交（备份里的 `commit.txt`）后重跑 `register_aiom_tasks.ps1`（会再轮换一次 `aiomsvc` 口令）。
3. 代码与前端（不强推）：在开发机对 LAN-237 合并后的提交做 `git revert <LAN-237 squash 合并后的提交>`（本仓库的 PR 一律 squash 合并，进 `main` 的是只有一个父提交的普通提交，所以不带 `-m`），生成新提交后普通 `git push origin main`、`git push aiom main`，确认 aiom 上 `git -C C:\ai-om-platform rev-parse HEAD` 等于该提交，再重跑 `setup_aion_web.ps1`。旧代码不读 `assist/run.lock`、`run-state.json`，留着无害，可以手动删除。
   不能先走 `main` 时的替代办法：在 aiom 上 `git -C C:\ai-om-platform checkout <备份里 commit.txt 的提交>`，再重跑 `setup_aion_web.ps1`。这会让工作区处于分离头指针，下次部署前必须先 `git -C C:\ai-om-platform checkout main`，否则开发机的 `git push aiom main` 不会更新到正在运行的代码。
4. 备份的 XML 只用来对照，不要直接 `Register-ScheduledTask -Xml` 导回（任务需要 `aiomsvc` 的当前口令）。

### 升级

升级驾驶舱（LAN-158；避开 02:30–04:30，不动 `AI-OM-*` 任务和门禁码）：

1. 开发机：`git pull` 合并后的 `main`，再 `git push aiom main`；确认 aiom 上 `git -C C:\ai-om-platform rev-parse HEAD` 等于 `origin/main`、工作区干净。
2. 本区间改过 `requirements.txt` 才在 aiom 上 `.venv\Scripts\python.exe -m pip install -r requirements.txt`；改过 `src/aion/cockpit/` 才 `rebuild_cockpit_index.py --all-days`。
3. aiom 上以管理员用 Windows PowerShell 5.1 重跑（不带 `-RenewCert`；换新模板、换 `aionweb` 随机密码、重注册并重启 `AION-web-*` 任务，保留当前登录方式，不碰 `C:\ProgramData\aion-gate\`）：

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\ai-om-platform\deploy\aiom\setup_aion_web.ps1
   ```

4. 验证：`AION-web-*` 任务都在 Running，`AION-web-gate` 参数含 `--mode prod`；8766 / 8767 / 8770 只绑 `127.0.0.1`；`gate.json` sha256 不变；
   `https://127.0.0.1/_gate/` 200 且是用户名密码登录页（门禁码模式下只有一个「门禁码」输入框），响应头 `X-Aion-Gate` 与当前方式一致，未登录 `/api/days` 401；
   `http://127.0.0.1:8766/` 的 `index.html` 与仓库 `frontend/dist/index.html` 是同一 blob（aiom `core.autocrlf=true`，按 `git hash-object` 比，不按文件哈希）。
   LAN-261 起再看两处（nginx 模板变了，要重跑第 3 步才生效）：未登录打开 `/next/history?date=<某天>`，跳到 `/_gate/?to=/next/history?date=<某天>`，登录后回到这一页；
   登录页一分钟内连点十几次「登录」，出现中文的「操作太频繁，请过一分钟再试。」，过一分钟恢复。用不存在的用户名试，不要用自己的账号，免得锁住。
   LAN-262 起 nginx 对同一地址放宽到同时 100 个请求、可突发 160 个（原来 40 / 100），登录的限速不变；同样要重跑第 3 步。核对：`Select-String 'limit_conn aion_conn|burst=' <nginx 目录>\conf\nginx.conf`；
   几个人清掉缓存后同时打开首页，`logs\access.log` 里没有 429。
5. owner 用自己的账号登录 `https://<aiom 办公网地址>/` 确认。

回退：升级前记下 aiom 当时的提交（问答上线前是 `655e732`）。验证不过时，开发机 `git push --force aiom <旧提交>:refs/heads/main`，再重跑第 3、4 步，nginx 模板随之回到旧版。
回到问答上线之前的提交时，另外停用 `AION-qa-service`、`AION-qa-embed`，并删掉 `config/settings.yaml` 里的 `assist.qa` 段。日批和门禁码不受影响。

### 切换到新界面（LAN-251）

负责人看过新界面并同意后才做。`/deck` 换成新界面，旧网址自动转过去；旧界面观察期内在 `/old`，`/wall` 照旧。

1. 记下 aiom 当时的提交，再按「升级」做完四步。
2. 逐个打开旧网址，核对落到的新页：`/`、`/deck/fleet` → 总览；`/deck/fleet?inspect=<设备编号>` → 这台设备；`/deck/timeline` → 历史；`/deck/ops` → 采集；`/deck/risks?tab=change` → 较前日变化；`/next/history` → `/deck/history`。
3. 打开 `/old` 和 `/wall`，都是旧界面。同一夜的设备台数、风险条数、健康设备率，新旧两边一致。用只读账号在新旧两边各看一次：没有下载按钮，直接打开 `/export/registration.xlsx?date=<某天>` 被拒。

退回，由轻到重：

- **只想看旧界面**：直接打开 `/old`，不用改任何东西。
- **把 `/deck` 换回旧界面**：在开发机对 LAN-251 合并后的提交做 `git revert <squash 合并后的提交>`，走 PR 合并，再 `git push aiom main`。只换了静态文件，刷新页面就生效，不用重启服务；新界面回到 `/next`。
  - 切换之后又合并过前端改动时，`git revert` 会产生冲突：冲突只在 `frontend/dist/` 时，源码按 revert 的结果留下，`dist` 不手工合，重新 `npm run build` 后整个提交再走 PR；源码也冲突时，按源码解决后同样重新构建。
  - 走 PR 要等检查跑完（约 7 分钟）；急用时先让大家打开 `/old`，或直接用下面的第三种退法。
  - 退回后，新界面独有的网址（`/deck/history`、`/deck/collect`、`/deck/risks/change` 等）和 `/old` 在旧界面里会显示「404 返回总览」，这是预期的；新界面在 `/next`。
- **整个版本退回**：按「升级」末尾的「回退」，退到第 1 步记下的提交，并重跑 `setup_aion_web.ps1`。登录页、限速和接口也一起回到旧版。

## 代码更新与开发

aiom 上**没有任何 GitHub 凭据**（个人账号密钥已删除，`gh` 未登录，git 无提交身份）。提交、推送、PR 只在开发机做。  
aiom 的代码由开发机直接推送（两个仓库都设了 `receive.denyCurrentBranch=updateInstead`，工作区有改动时推送会被拒绝）：

| 开发机远程 | 目标 | 用途 |
| --- | --- | --- |
| `aiom` | `aiom:C:/ai-om-platform` | 生产程序根：只推已合并的 `main` |
| `aiom-dev` | `aiom:C:/dev/ai-om-platform` | 开发副本（自带 `.venv`）：推分支跑 Windows 专属测试，或 IDE Remote-SSH 打开 |

两个远程都要设 `uploadpack = git upload-pack`、`receivepack = git receive-pack`（Windows 端 git 的子命令不在 PATH）。  
生产更新：开发机 `git pull` 合并后的 `main`，再 `git push aiom main`。不要在 `C:\ai-om-platform` 里直接改代码或做开发。

## 日报与登记表署名（`settings.report`）

公开仓库不再写单位全称和联系电话。日报页脚（HTML + 调试 Markdown）和 `registration.xlsx` 第 2 行、打印页脚的署名，
从程序根 `config/settings.yaml`（gitignore）的 `report` 段读取，字段说明见 `config/settings.example.yaml`：

| 字段 | 说明 |
| --- | --- |
| `report.org_name` | 单位全称 |
| `report.team_name` | 团队名，缺省 `网络运维团队` |
| `report.contact_phone` | 联系电话；必须加引号，否则按数字读入，报配置错误（退出码 2） |

aiom 现有 `settings.yaml` 没有这一段。部署这次改动前，owner 先在 aiom 的 `config/settings.yaml` 补上真实值（三个值都加引号），
否则当晚日报与登记表只显示「网络运维团队」、不带电话（照常生成，不报错）。
填好后，日报页脚与登记表署名和改动前完全一致。

## 阶段 A：备机就位（2026-11-20 完成）

- 系统：补丁更新到 2026-11 累积更新，防火墙入站默认拒绝、管理端口与 ICMP echo 只放可信网段，账户锁定与审计策略，关 SMB1 / LLMNR / NetBIOS / TLS 1.0–1.1。
- 组件：Python 3.11.9（全用户）、Git 2.56、PowerShell 7.6、OpenSSH 10.4（MSI；系统自带的 OpenSSH.Server 可选功能已移除，见踩坑）、nginx 1.30.7（官方包，PGP 签名已核）。
- 程序：`main` 克隆到程序根；`.venv` 用 Python 3.11.9 建，`requirements.txt` 与开发工具版本同 gw。
- `config/settings.yaml`：按 `config/settings.example.yaml` 现写（gw 那份取值与 example 相同，没抄）。
- 运行时目录：`raw/ data/ reports/ backups/ logs/` 从 gw 流式拷贝，不含 `data/cockpit.sqlite` 与 `temp/`。
- `C:\Users\aiomsvc\.ssh\known_hosts`：只预置 22 台设备的公钥行（取自 gw，覆盖全部 inventory）；校验不关，见 `docs/ops-ssh-hostkeys.md`。
- gw 上 3 个旧 stash 导成补丁，放在 aiom `C:\aiom-migration\gw-stash\`，不入库。
- 驾驶舱索引：`rebuild_cockpit_index.py --all-days` 重建。

## 阶段 A 验收

| 检查 | 方法 | 结果 |
| --- | --- | --- |
| 数据完整 | 两端对 5 个目录逐文件 sha256，比对清单 | 56,884 个文件一致 |
| 测试 | `pytest tests` / `pyright src scripts tests` / `lint_markdown.py` | 全部通过，pyright 0 errors |
| 日报一致 | 临时数据根（`AION_DATA_ROOT`）复算 11-18 至 11-20，比对 gw 产出的 `analysis.json` | 只差 `generated_at` |
| 登记表一致 | 同上，逐格比对 `registration.xlsx` | 只差表头生成时间 |
| 包装脚本 | `register_aiom_tasks.ps1 -Test`：以 `aiomsvc` 跑 report / registration 包装脚本，数据根指向临时目录 | 退出码 0，正式目录未改 |
| 驾驶舱 | 开发机经 `https://<aiom 办公网地址>/`：未登录跳门禁、`/api/*` 401；临时码登录后 `/`、`/api/days`、静态资源 200 | 通过；测试码已删除 |

basic / standard 包装脚本**没有**在 aiom 上跑过（无设备访问，也不应采集），留到切换后首轮验证。

## 阶段 B：切换前追平数据

gw 每天还在出新数据。需要 aiom 追上时，在开发机执行（避开 02:30–04:30 日批窗口），全量拷一次约 1–2 分钟：

```bash
ssh gw 'tar -cf - -C D:/ai-om-platform --exclude "data/cockpit.sqlite*" raw data reports backups logs' | ssh aiom 'tar -xf - -C C:/ai-om-platform'
```

然后在 aiom 程序根跑 `rebuild_cockpit_index.py --all-days`。闸门关闭期间 aiom 不产生运行时数据，被 gw 覆盖是预期行为。

## 阶段 C：切换（需 owner 批准）

2026-11-24 已按下列步骤执行，记录见本节末「执行记录」。

前置条件：网络侧已放行 `<aiom 办公网地址>` 到 22 台设备的 TCP 22；选在当天四个日批都已结束之后的白天。

1. gw：确认当天四个任务 `LastTaskResult=0`，然后 `Disable-ScheduledTask` 四个 `AI-OM-*`（不删，留作回退）。
2. 开发机：按阶段 B 做最后一次全量同步，并重新比对 sha256 清单；aiom 跑 `--all-days`。
3. aiom：把私钥放到 `C:\Users\aiomsvc\.ssh\`，权限只留 `aiomsvc`、SYSTEM、Administrators。
4. aiom：只做端口连通检查（`Test-NetConnection <管理地址> -Port 22`），不登录、不采集。主机密钥在首轮日批由预置的 `known_hosts` 校验，不一致即失败。
5. aiom：`register_aiom_tasks.ps1 -Enable`。
6. 次日：四个任务 `LastTaskResult=0`；`summary_basic.json` / `summary_standard.json` 设备数对；日报、登记表、驾驶舱当天正常。

回退（只适用于阶段 D 之前）：aiom 跑 `register_aiom_tasks.ps1 -Disable` 并移走私钥，gw 重新启用四个任务。2026-12-13 gw 退役后这条路径已不存在。  
**同一天只能有一台在跑日批**，两台同时采集会重复登录设备，数据也分叉。

执行记录（2026-11-24，owner 批准）：

| 步骤 | 结果 |
| --- | --- |
| 网络放行 | aiom → 22 台：TCP 22、握手、主机密钥比对全部通过 |
| 1 gw 停用 | 当天四个任务 `LastTaskResult=0` 后停用 |
| 2 同步 | 全量同步后 59,648 个文件 sha256 一致；`--all-days` 重建 103 天；空 DACL 文件 0 |
| 3 私钥 | `nmclaw_rsa` / `nmclaw_ecdsa` 由 gw 管道直传（不落开发机），哈希一致，权限只留 `aiomsvc`、SYSTEM、Administrators |
| 4 检查 | 除端口外加做一次仅认证检查（认证后即断开，不开 shell、不执行命令）：22/22 认证成功，known_hosts 未改 |
| 5 启用 | `register_aiom_tasks.ps1 -Enable`：四个任务 Ready，首轮 11-25 02:30 |
| 6 次日验收 | 11-25：四个任务均为 0；basic / standard 22/22；日报、登记表已生成。owner 定 11-28 进入阶段 D |

## 阶段 D：gw 退役（2026-12-13 完成，LAN-187）

前置条件（已满足）：aiom 首轮日批验收通过，并连续观察至少 3 天后再动 gw；gw 是 owner 的办公机，只清 AI-OM 相关内容，其它软件、服务、密钥都不动，不关机。

每一步都由 owner 单独确认后执行。执行记录：

| 步骤 | 结果 |
| --- | --- |
| 盘点（只读） | 四个 `AI-OM-*` 任务停用中（最后运行 11-24）；无 AI-OM 进程、服务、监听端口或防火墙规则；gw 的代码停在 `54077b6`，且没有设备清单，已不能接班 |
| D1 归档 | owner 决定**不单独归档**：程序根里 2026-08-10 至 11-24 的 `raw/` `data/` `backups/` aiom 上都有，代码在 GitHub。旧仓库克隆备份（含重写前历史，内有真实清单）直接删，不归档、不推送到任何地方 |
| D2 任务 | 先把四个任务导出为 XML（gw 本机 `D:\yexun-gw-retire-20261213\scheduled-tasks\`），再注销；gw 上 `AI-OM-*` 剩 0 个，其它计划任务未动 |
| D3 密钥 | 删 gw 上的两把设备只读私钥与 GitHub 账号密钥（连同 `.pub`）；删前核对指纹与开发机 `~/.ssh/keys/` 的副本一致 |
| D4 清理 | 删程序根 `D:\ai-om-platform` 与旧仓库克隆备份目录；`~/.ssh/config` 先备份，再删去指向已删密钥的条目（设备与 `github.com`），其余条目原样保留 |
| 核对 | 开发机 `ssh gw`、`ssh -J gw aiom`、直连 `ssh aiom` 都正常；gw 上 sshd 与 ZeroTier 在运行 |

退役后的约定：

- aiom 是唯一采集机，**没有备用采集机**。aiom 出问题时按 `docs/ops-windows-recovery.md` 在 aiom 上恢复；要另起一台，按 `docs/ops-windows-migrate.md` 重新换机，不要指望 gw。
- gw 只保留一个用途：ZeroTier 到 aiom 不通时，开发机经 gw 跳到 aiom 的办公网地址（主机密钥按 aiom 的 ZeroTier 地址严格校验，见 `PROGRESS.md` 踩坑）。这条路不需要设备私钥。
- gw 上的任务 XML 只用于核对旧配置；不要据此在 gw 上重新注册日批。
- GitHub 账号 SSH 密钥（曾放在 gw，开发机现在仍用它推送）owner 决定暂不更换。若要更换：先把开发机的新公钥加到 GitHub，开发机改用新密钥并试连，再在 GitHub 上删掉旧密钥。

## 待决

- Windows 激活：KMS 客户端尚未激活，owner 暂缓。
- 清理任务（`docs/ops-windows-cleanup-schedule.md`）：aiom 不注册（gw 当年也没有注册）。

## 踩坑

- Server 2022 自带的 OpenSSH.Server 可选功能与 MSI 版共用服务名 `sshd`。累积更新重启时，可选功能从 Staged 转为 Installed，把 MSI 版的服务冲掉，22 端口失联。处置：移除该可选功能，只保留 MSI 版。
- OpenSSH 10.x 已不认 `GSSAPIAuthentication`，旧配置会让 sshd 一直停在启动中。升级 OpenSSH 前先跑 `sshd -t`。
- 通过 SSH（网络登录）调用 Windows Update 的 COM 接口会失败，要放进 SYSTEM 计划任务里跑。
- sshd 默认 shell 为 cmd 时，git over SSH 传来的 `'C:/…'` 单引号原样保留，仓库找不到；默认 shell 已改为 pwsh。cmd 下长命令也会超长。
- 替其他本地账户注册 S4U 任务被拒（管理员与 SYSTEM 都一样），改用 Password 登录类型。
- `icacls <目录> /inheritance:r /grant:r ...(OI)(CI)... /T` 会让目录下的**文件**变成空 DACL（谁都读不了）。只保护目录本身，再对子项 `icacls <目录>\* /reset /T`。
- 从 aiom 到设备 ping 通而 TCP 22 超时：是设备侧 SSH 放行（vty / 管理口 ACL、中间防火墙）没包含 `<aiom 办公网地址>`，不是 VM 问题。
- Windows PowerShell 5.1 往原生程序的 stdin 写 UTF-8 时会带 BOM（`$OutputEncoding`）。给 `demo_gate.py set-code --stdin` 喂码要用无 BOM 文件，或直接交互输入。
- 在 gw 上经 SSH 远程启动的 `ssh.exe`（连 `ssh -G` 与空配置）会一直挂住，不能用它在远程会话里校验 gw 的 `~/.ssh/config`；改用逐行比对或在 gw 本机终端里跑。
- aiom 上的代理 TUN 对 `github.com` 返回 fake-ip，ssh 检查主机 IP 时会卡住（现已不在 aiom 上访问 GitHub）。
- 复算对比要用 `AION_DATA_ROOT` 指向临时目录。`--root` 会把那个目录同时当程序根，读不到 `config/device-inventory.json`，角色列为空。临时目录还要带上 `backups/` 和前几天的 `reports/`，否则配置变更与环比对不上。
- 新版 llama.cpp 在 VC++ 运行库低于 14.40 的机器上一启动就崩（`0xC0000005`，出错模块 `MSVCP140.dll`，没有任何输出）；aiom 系统里是 14.29。`setup_qa.ps1` 把本机 Edge 自带的微软签名运行库复制到 `llama-server.exe` 同目录，不改系统运行库。
