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

头部的原始字节就是 GCM 的关联数据。改 `key_id`、格式版本或 KDF 参数都会使认证失败。口令用标准库 `hashlib.scrypt` 派生（N=2^15，r=8，p=1），每份归档有自己的随机 salt 和 nonce。派生参数以代码里的固定值为准，不采用头部里被改过的 `n`，避免被人把成本调到无法计算。

明文载荷以 `AIONPLD1` 开头，后面是清单 JSON 和按清单顺序拼接的文件字节。清单记录纳入的路径、层级、SHA-256、SQLite 表行数，以及排除、缺失和空目录。清单里没有文件正文，也没有口令。

AES-256-GCM 来自 `cryptography` 的 `AESGCM`。不自写算法，也不使用 CBC 加自制 HMAC。

## 备份哪些文件

平台根由 `--root` 指定。默认按下面的相对路径收集。活文件若在根外，用 `--bind 逻辑名=路径` 显式指出，工具不会自己去猜生产路径。

| 归档内路径 | 级别 | 缺失时 |
| --- | --- | --- |
| `auth/auth.db` | 1 | 失败，不写出归档 |
| `gate/gate.json` | 1 | 失败 |
| `tls/ca.key` | 1 | 失败 |
| `ssh/id_ed25519` | 1 | 失败。这是采集账号的 SSH 私钥 |
| `ssh/known_hosts` | 1 | 失败 |
| `config/device-inventory.json` | 1 | 失败 |
| `config/settings.yaml` | 1 | 失败 |
| `settings.yaml` 里相对路径的 `token_file`，以及 `config/*.token` | 1 | 被引用却缺失则失败 |
| `tls/ca.crt`、`tls/server.key`、`tls/server.crt` | 1，有则纳入 | 记录缺失 |
| `config/license.json`、`auth/radius.json`、`auth/radius.secret` | 1，有则纳入 | 记录缺失 |
| `config/holds/`、`config/baseline-rules.yaml`、`reports/`、`backups/`、`data/`、`gate/state.json` | 2 | 目录不存在则记录缺失；存在但读不出则失败 |

`auth.db` 以及内容以 `SQLite format 3` 开头的库，只用 `sqlite3.Connection.backup()` 做热备，再跑 `PRAGMA integrity_check`。禁止直接拷贝正在写入的数据库文件。失败时删掉半成品，不留下部分归档。

符号链接不跟随。一级资产若是符号链接，备份失败。二级树里的符号链接记入排除项，不读取目标。`logs/`、`temp/`、`.git/`、`.venv/`、`frontend/`、`src/` 若存在，只在清单里记为排除，不进入归档。SQLite 的 `-wal`、`-shm`、`-journal` 旁路文件同样排除。

`token_file` 必须是平台根内的相对路径。绝对路径直接失败，避免顺着配置读到根以外的文件。

## 密钥放在哪里

口令至少 12 个字符、至少 5 种不同字符，写在单独文件里，权限仅本人可读。命令行、脚本、Git 和计划任务里都不写口令。

密钥环是一份 JSON，只保存 `key_id` 和口令文件的路径，不保存口令本身。`rotate-key` 把新的 `key_id` 标成当前，旧的 `key_id` 留着。新归档用当前密钥。旧归档仍用它自己的 `key_id` 对应的口令文件，轮换不会使历史备份失效。

口令文件和密钥环不得与归档放在同一目录，也不得放进平台根。工具会拒绝。换机器时不要依赖原机的 DPAPI：本工具不启用 DPAPI。把口令文件经另一条路径带到新机器，恢复时用 `--passphrase-file` 指向它。密钥环里的路径只在原环境有效；新机器以显式的口令文件为准。

## 命令

在仓库根、使用本机虚拟环境：

```text
.venv/bin/python scripts/backup_platform_state.py backup \
  --root <平台根> \
  --output <归档目录>/platform.aionbak \
  --key-id k1 \
  --passphrase-file <密钥目录>/k1.txt
```

账号库不在平台根内时加上显式绑定，例如 `--bind auth.db=<账号库文件>`。门禁、CA 私钥、SSH 私钥和 `known_hosts` 同样可以用 `--bind`。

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

Windows 包装脚本是 `scripts/run_platform_backup.ps1`。它只转交上面这些显式参数，不注册计划任务，脚本里没有口令。不要在测试里执行任何 `run_*.ps1`。

`--verify` 会解密、校验认证标签、在私有临时目录里解包、逐文件核对 SHA-256、对 `auth.db` 做 `PRAGMA integrity_check` 并核对 `accounts`、`sessions`、`attempts`、`locks`、`audit` 的行数，再检查 YAML 和 JSON 能否解析。结束时删除临时明文，异常退出也删除。解包拒绝绝对路径、`..` 和符号链接。

## 另一台机器上的恢复

1. 在新机器安装 Python 3.11 虚拟环境。离线安装时带上 `cryptography` 的 Windows x64 CPython 3.11 wheel，以及它已经依赖的 `cffi` wheel 和纯 Python 的 `pycparser`。
2. 只把 `.aionbak` 拷到新机器的归档目录。
3. 口令文件走另一块介质、另一个目录。不要和归档放在一起。
4. 先 `verify`。认证失败就停，不要继续恢复。
5. `restore` 到一个空目录。成功后该目录是归档内的相对布局，权限仅本人可读写。
6. 再由负责人把恢复目录里的文件放到新机器该放的位置。工具不带默认生产路径。对应关系：

   | 归档内路径 | 放到 |
   | --- | --- |
   | `auth/auth.db` | 新机器的账号库（位置见 `docs/accounts.md`） |
   | `gate/gate.json`、`gate/state.json` | 新机器的门禁目录 |
   | `tls/ca.key`、`tls/ca.crt`、`tls/server.key`、`tls/server.crt` | 新机器的本地 CA 与服务器证书目录 |
   | `ssh/id_ed25519`、`ssh/known_hosts` | 新采集账号的 `.ssh` 目录 |
   | `config/` 下的清单、设置、令牌、许可、holds、基线 | 新机器程序根的 `config/` |
   | `reports/`、`backups/`、`data/` | 新机器的数据根 |

   放置之前不要启动对外服务。
7. 用账号工具核对账号库能打开，并用 `PRAGMA integrity_check` 再确认一次。这一步属于经过批准的恢复演练，不是本票的一部分。

新的 Windows 用户同样使用口令文件，不使用原用户的 DPAPI。

## 密钥丢失

没有第二把钥匙，归档里也不藏恢复口令。口令文件和全部仍在密钥环里的历史口令都丢失时，对应归档无法解密，也无法恢复。不能靠改头部、换格式版本或在新机器上找原用户的 DPAPI 主密钥把数据救回来。

## 本票没有做的事

- 没有读取、备份或恢复生产机上的平台目录。
- 没有修改生产权限、账号、认证配置或密钥。
- 没有连接网络设备，没有上传生产 raw、配置或凭据。
- 没有注册 Windows 计划任务。无人值守加密若要使用 DPAPI，必须另案审批。
