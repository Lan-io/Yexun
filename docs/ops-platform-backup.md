# 平台状态加密备份（LAN-277）

本文说明如何在开发机上备份、验证、轮换密钥，以及在另一台机器、另一个 Windows 用户下恢复。工具没有默认的平台根目录。本票不在生产机上执行备份或恢复，不改账号、权限或密钥，也不注册计划任务。

生产机上的真实恢复演练要另开窗口，由负责人指定恢复位置、密钥和执行时间。下面的步骤是操作说明，不是本次已经执行过的生产操作。

## 归档格式

归档是单个 AES-256-GCM 密文，扩展名建议 `.aionbak`。

| 区段 | 内容 |
| --- | --- |
| 8 字节 | 魔数 `AIONBAK1` |
| 4 字节 | 头部长度，大端 |
| 头部 | UTF-8 JSON。字段有 `v`、`key_id`、`kdf`、`n`、`r`、`p`、`salt`、`nonce` |
| 其余 | 密文和 16 字节认证标签 |

头部的原始字节就是 GCM 的关联数据。改 `key_id`、格式版本或 KDF 参数都会使认证失败。口令用标准库 `hashlib.scrypt` 派生。新归档是格式版本 2，参数为 N=2^17，r=8，p=1。版本 1 的旧归档仍按原来的 N=2^15，r=8，p=1 解密，不会被悄悄改成版本 2。打开时先按未认证的 `v` 查固定白名单，不认识的版本直接拒绝，不会拿头部里的 `n`、`r`、`p` 去跑 scrypt。认证通过后再核对头部的 `v`、`kdf`、`n`、`r`、`p` 与该档完全一致。`SCRYPT_MAXMEM` 为 256 MiB。OpenSSL 3 在 maxmem 正好等于 `128 * N * r` 时会报 memory limit exceeded，所以余量必须留在这个精确值之上。

明文载荷以 `AIONPLD1` 开头，后面是清单 JSON 和按清单顺序拼接的文件字节。清单记录纳入的路径、层级、SHA-256、SQLite 表行数，以及排除、缺失和空目录。清单里没有文件正文，也没有口令，也没有主机上的绝对路径。

AES-256-GCM 来自 `cryptography` 的 `AESGCM`。不自写算法，也不使用 CBC 加自制 HMAC。单份归档的明文硬上限是 512 MiB（`512 * 1024 * 1024` 字节），低于 AES-GCM 的 2^31-1 字节上限。采集按已经纳入的明文累计，下一个文件在读取前就会被拒绝。`open_sealed()` 在解密之后再检查明文长度，所以校验和恢复也会拒绝超限归档。错误是 `BackupError`，不是 `OverflowError`。

## 备份哪些文件

平台根由 `--root` 指定。数据根的优先级是环境变量 `AION_DATA_ROOT`，然后有效 settings 里的 `paths.data_root`，都没有时就是 `--root`。`--bind settings=<文件>` 时，这份文件就是有效 settings，即使它在平台根之外；其中的 `paths.data_root` 同时用于采集，以及禁止把归档、口令文件和 keyring 放进该数据根。相对的数据根按平台根展开。`config/`（含 `device-inventory.json`、`settings.yaml`、`config/holds`）、`auth/`、`gate/`、`tls/`、`ssh/` 从平台根读取。`data/`、`reports/`、`backups/` 从解析后的数据根读取。

显式配置了独立数据根时，该路径不存在、不是目录、是符号链接或重解析点、或不可读，备份直接失败。这种错误不会被记成 missing。

默认按下面的相对路径收集。活文件若在根外，用 `--bind 逻辑名=路径` 显式指出，工具不会自己去猜生产路径，也不会去读 `~/.ssh`。

| 归档内路径 | 级别 | 缺失时 |
| --- | --- | --- |
| `auth/auth.db` | 1 | 失败，不写出归档 |
| `gate/gate.json` | 1 | 失败 |
| `tls/ca.key` | 1 | 失败 |
| 清单里每把公钥认证私钥 | 1 | `device-inventory.json` 中 `auth_method` 为 `publickey` 的设备，其 `ssh_key` 都要纳入。只写文件名时路径是平台根下的 `ssh/<文件名>`。缺一、不可读、越界或符号链接则失败。不需要 SSH 公钥认证的设备不强制要求私钥 |
| `ssh/known_hosts` 或设置里的相对路径 | 1 | `ssh.known_hosts` 未写或为空时用 `ssh/known_hosts`。`~`、绝对路径或任何带冒号的路径则失败 |
| `config/device-inventory.json` | 1 | 失败 |
| `config/settings.yaml` | 1 | 失败 |
| `settings.yaml` 里相对路径的 `token_file`，以及 `config/*.token` | 1 | 被引用却缺失则失败 |
| `tls/ca.crt`、`tls/server.key`、`tls/server.crt` | 1，有则纳入 | 记录缺失 |
| `config/license.json`、`auth/radius.json`、`auth/radius.secret` | 1，有则纳入 | 记录缺失 |
| `config/holds/`、`config/baseline-rules.yaml`、`gate/state.json` | 2 | 目录不存在则记录缺失；存在但读不出则失败 |
| `reports/`、`backups/`、`data/` | 2 | 从数据根读取。目录不存在则记录缺失；存在但读不出则失败 |

只有一把 SSH 私钥时，绑定名仍是 `ssh-key`。多把时，`ssh/id_ed25519` 仍用 `ssh-key`，其余用 `ssh-key:<相对路径>`，例如 `--bind ssh-key:ssh/readonly_rsa=<文件>`。`ssh_key`、`known_hosts`、`token_file` 共用同一套根内相对路径校验，并拒绝任何冒号。

`auth.db` 以及内容以 `SQLite format 3` 开头的库，只用 `sqlite3.Connection.backup()` 做热备，再跑 `PRAGMA integrity_check`。源库以只读 URI（`mode=ro`）打开，并设置 `PRAGMA query_only = ON`。只读目录里的冷 WAL 会先复制到私有临时目录再备份，避免往源目录写 `-shm`。禁止直接拷贝正在写入的数据库文件。失败时删掉半成品，不留下部分归档。

符号链接不跟随。一级资产若是符号链接，备份失败。二级树里的符号链接记入排除项，不读取目标。`logs/`、`temp/`、`.git/`、`.venv/`、`frontend/`、`src/` 若存在，只在清单里记为排除，不进入归档。SQLite 的 `-wal`、`-shm`、`-journal` 旁路文件同样排除。打开数据库之前，这三类现存旁路若是符号链接或 Windows 重解析点，直接 `Connection.backup()` 和冷 WAL 私有副本都拒绝，并且不读取链接目标。

`token_file` 必须是平台根内的相对路径。绝对路径直接失败，避免顺着配置读到根以外的文件。

独立数据根的清单仍使用归档内相对路径，例如 `data/day.json`，并加一条 `data-root` / `separate` 说明。说明里没有主机绝对路径。

## 密钥放在哪里

准备两份彼此独立的离线恢复凭据，记为 Copy A 和 Copy B。两份放在不同介质或不同目录，不要做成同一份文件的链接。两份彼此独立，并且都与加密归档严格隔离。

口令至少 12 个字符、至少 5 种不同字符，写在单独文件里，权限仅本人可读。命令行、脚本、Git 和计划任务里都不写口令。日志和命令输出里也不出现口令。

密钥环是一份 JSON，只保存 `key_id` 和口令文件的路径，不保存口令本身。`rotate-key` 把新的 `key_id` 标成当前，旧的 `key_id` 留着。新归档用当前密钥。旧归档仍用它自己的 `key_id` 对应的口令文件，轮换不会使历史备份失效。交互输入的新口令先写入指定的独立私密口令文件（只创建、不覆盖已有文件），再把该路径记入密钥环。

口令文件和密钥环不得与归档放在同一目录，也不得放进平台根。存在独立数据根时，口令文件、密钥环和 `--output` 也不得放进数据根。归档目录与凭据目录还要双向隔开：凭据不能位于归档所在目录或其子目录，归档也不能写进凭据所在目录的子目录。工具会拒绝。没有口令文件、也没有密钥环、改由控制台输入口令时，这条隔离仍然生效。

换机器时不要依赖原机的 DPAPI：本工具不启用 DPAPI。恢复不依赖原 aiom 主机，也不依赖原来的 Windows 用户账号。把 Copy A 或 Copy B 经另一条路径带到新机器，恢复时用 `--passphrase-file` 指向仍完好的那一份。密钥环里的路径只在原环境有效；新机器以显式的口令文件为准。

- **归档格式**：载荷在 `PAYLOAD_MAGIC`（`AIONPLD1`）后带 4 字节大端清单长度前缀。`open_sealed()` 在运行 scrypt **之前**先按长度校验密文不超过明文上限。
- **排除规则**：`raw/` 不纳入备份。`data/` 下的派生索引 `data/cockpit.sqlite`（`derived-index`）、锁文件（如 `.cockpit.sqlite.lock`，`lock-file`）和 `.cockpit.sqlite.*.tmp`（`temp-file`）自动排除，恢复后由 `rebuild_cockpit_index.py --all-days` 重建。
- **Windows 介质说明**：Copy A / Copy B 若存放在 Windows 下，须使用支持 NTFS DACL 的卷（FAT32 / exFAT 无法满足权限检查）；或先复制到本机 NTFS 私有目录再使用。

没有给出 `--passphrase-file` 也没有给出 `--keyring` 时，`backup`（须同时指定 `--key-id`）、`verify`、`restore` 在控制台隐藏输入口令。`rotate-key` 的 `--keyring` 与 `--passphrase-file` 必填，仅在该口令文件尚不存在时隐藏输入两次并创建它。`backup` 以及 `rotate-key` 新建口令要输入两次，两次不一致就停止；`verify` 和 `restore` 输入一次。不是交互控制台，或无法关闭回显时，命令失败，不会改成明文显示。

PowerShell 5.1 的右键粘贴会带上末尾换行，工具在文件读取和控制台提示中均只去掉这一处末尾换行。如果窗口把口令回显出来，或者当前不是控制台，立刻停止。不要把口令粘进日志、脚本或命令行。

## 命令

在仓库根、使用本机虚拟环境：

```text
.venv/bin/python scripts/backup_platform_state.py backup \
  --root <平台根> \
  --output <归档目录>/platform.aionbak \
  --key-id k1 \
  --passphrase-file <密钥目录>/k1.txt
```

账号库不在平台根内时加上显式绑定，例如 `--bind auth.db=<账号库文件>`。若 `config/settings.yaml` 的 `ssh.known_hosts` 写成 `~/.ssh/known_hosts`，传入 `--bind known_hosts=<文件>` 会直接覆盖该校验并归档为 `ssh/known_hosts`；未传 `--bind` 时仍按根内相对路径严格拒绝。

常用 `--bind` 逻辑名：`auth.db`、`gate.json`、`ca.key`、`inventory`、`settings`、`ca.crt`、`server.key`、`server.crt`、`license.json`、`radius.secret`、`radius.json`、`baseline-rules`、`gate-state`、`known_hosts`、`ssh-key`（多把时 `ssh-key:<相对路径>`），以及 `token:<相对路径>`。

```text
.venv/bin/python scripts/backup_platform_state.py verify \
  --archive <归档目录>/platform.aionbak \
  --passphrase-file <密钥目录>/k1.txt
```

```text
.venv/bin/python scripts/backup_platform_state.py restore \
  --archive <归档目录>/platform.aionbak \
  --dest <空的恢复目录> \
  --passphrase-file <密钥目录>/k1.txt
```

```text
.venv/bin/python scripts/backup_platform_state.py rotate-key \
  --keyring <密钥目录>/keyring.json \
  --key-id k2 \
  --passphrase-file <密钥目录>/k2.txt
```

`rotate-key` 的 `--passphrase-file` 必须给出。该文件已存在就读取；尚不存在就交互输入两次并创建它。不要在参数里写口令。

Windows 包装脚本是 `scripts/run_platform_backup.ps1`。它只转交上面这些显式参数，不注册计划任务，脚本里没有口令。不要在测试里执行任何 `run_*.ps1`。

`verify` 子命令会解密、校验认证标签、在私有临时目录里解包、逐文件核对 SHA-256、对所有 SQLite 成员以只读方式做 `PRAGMA integrity_check`（其中 `auth.db` 额外核对 `accounts`、`sessions`、`attempts`、`locks`、`audit` 的行数），再检查一级 YAML 和 JSON 能否解析（二级历史 JSON/YAML 语法异常记入清单 `notes`，不阻断备份与校验）。结束时删除临时明文，异常退出也删除。解包拒绝绝对路径、`..` 和符号链接。删除临时文件前会分块覆写磁盘上的文件字节。这只覆盖磁盘上的临时副本，不能说明进程内存里的口令已经消失。

## 另一台机器上的恢复

恢复不依赖原 aiom 主机是否还在，不依赖原来的 Windows 用户账号，也不启用 DPAPI。只要还有一份完好的离线口令，任何一台装好依赖的机器都可以解密。

1. 在新机器安装 Python 3.11 虚拟环境。离线安装时带上 `cryptography` 的 Windows x64 CPython 3.11 wheel，以及它已经依赖的 `cffi` wheel 和纯 Python 的 `pycparser`。
2. 只把 `.aionbak` 拷到新机器的归档目录。
3. Copy A 和 Copy B 各走自己的介质和目录。不要和归档放在一起，两份也不要放进同一个目录。
4. 先 `verify`。认证失败就停，不要继续恢复。Copy A 打不开时，换 Copy B 再 `verify` 一次。不要改头部，也不要去找原用户的 DPAPI 主密钥。
5. `restore` 到一个空目录。成功后该目录是归档内的相对布局，权限仅本人可读写。工具没有 `--data-root`。分离布局要在恢复之后手工拆分，见下一步。
6. 再由负责人把恢复目录里的文件放到新机器该放的位置。工具不带默认生产路径。对应关系：

   | 归档内路径 | 放到 |
   | --- | --- |
   | `auth/auth.db` | 新机器的账号库（位置见 `docs/accounts.md`） |
   | `gate/gate.json`、`gate/state.json` | 新机器的门禁目录 |
   | `tls/ca.key`、`tls/ca.crt`、`tls/server.key`、`tls/server.crt` | 新机器的本地 CA 与服务器证书目录 |
   | `ssh/` 下恢复出来的私钥和 `known_hosts` | 新机器程序根的 `ssh/`。运行时若要给采集进程使用，再由负责人按账号文档放到该账号自己的位置 |
   | `config/` 下的清单、设置、令牌、许可、holds、基线 | 新机器程序根的 `config/` |
   | `reports/`、`backups/`、`data/` | 新机器的数据根。数据根与程序根分离时，这三项目录从恢复目录挪到数据根，不要连同 `config/` 一起挪走 |

   放置之前不要启动对外服务。
7. 用账号工具核对账号库能打开，并用 `PRAGMA integrity_check` 再确认一次。这一步属于经过批准的恢复演练，不是本票的一部分。

用两份凭据核对同一份归档时，各做一次端到端验证：

1. 用 Copy A 的口令文件执行 `verify`，再 `restore` 到空目录 A，核对标记文件和 `auth.db` 行数。
2. 用 Copy B 的口令文件对同一份 `.aionbak` 再执行 `verify`，再 `restore` 到另一个空目录 B，核对同一批字节。
3. Copy A、Copy B 和归档三者的目录互不相同。任一份口令文件损坏或读不出时，改用另一份，不要把坏文件和归档放在一起排查。

新的 Windows 用户同样使用口令文件，不使用原用户的 DPAPI。

## 体积和内存

明文上限是 512 MiB。本机（Darwin arm64，CPython 3.11.18，OpenSSL 3.5.9）只用合成数据测过，没有读取生产目录。`ru_maxrss` 在 macOS 上的单位是字节，下面每个数字来自独立进程。

| 项目 | 耗时 | 峰值 `ru_maxrss` |
| --- | --- | --- |
| scrypt N=2^17，r=8，p=1 | 0.159 秒 | 160694272（调用前增加 134381568） |
| scrypt N=2^15，r=8，p=3 | 0.111 秒 | 60112896（调用前增加 33734656） |
| 50 MiB 合成文件备份 | 0.204 秒 | 425967616 |
| 50 MiB 合成文件恢复 | 0.222 秒 | 373489664 |
| 200 MiB 合成文件备份 | 0.320 秒 | 1081720832 |
| 200 MiB 合成文件恢复 | 0.383 秒 | 1006108672 |

因此新归档采用 N=2^17，r=8，p=1。200 MiB 备份的进程峰值已经接近 1 GiB，因为当前格式要在内存里放下明文和密文。资产若进入 GB 级，需要以后改成流式加密格式。本票不引入那种格式。

## 密钥丢失

Copy A 损坏时改用 Copy B。Copy B 损坏时改用 Copy A。没有第三把钥匙，归档里也不藏恢复口令。两份凭据全部丢失，并且密钥环里的历史口令文件也都不可用时，对应归档无法解密，也无法恢复。不能靠改头部、换格式版本或在新机器上找原用户的 DPAPI 主密钥把数据救回来。

## 本票没有做的事

- 没有读取、备份或恢复生产机上的平台目录。
- 没有修改生产权限、账号、认证配置或密钥。
- 没有连接网络设备，没有上传生产 raw、配置或凭据。
- 没有注册 Windows 计划任务。无人值守加密若要使用 DPAPI，必须另案审批。
- 没有改成流式分块加密，也没有把口令交给操作系统的用户主密钥。
