# Yexun Phase 8 开发路线图、驾驶舱演进评估与 Linear 任务建议

- **基线状态**：`Lan-io/Yexun` `main`（`b0c9b1d`），SQLite 索引基线 `SCHEMA_VERSION = "3"`（`src/aion/cockpit/index.py` L29）；Linear `P-LAN-1` 整体完成率 98.7%、Phase 7 里程碑完成率 96.9%（约 97%，2026-12-26 更新文本写「85% → 96%」），`LAN-252` 仍为 `In Progress` 未验收（不得建议关闭）、`LAN-240` 为 `In Review`、`LAN-198` 为 `Backlog`
- **本文定位**：
  1. 完成**方向 D：Cockpit Product Evolution**（以 `DESIGN.md` 和新版 `/deck` 为基线，不推倒重做）的完整 10 节技术评估
  2. 给出 Phase 8 的**正式命名、总体目标、优先级论证与里程碑划分**
  3. 提交**可直接审阅落地的 Linear 父子任务结构建议**（本次严格不自动建票、不改里程碑、不关旧票）与**并行/串行执行编排图**

---

## 第一部分：方向 D（Cockpit Product Evolution）技术评估

### 1. 当前实现状态

新版深色驾驶舱（`frontend/src/next/`，97 个 TS/TSX + 13 个 CSS）已于 `LAN-251`/`LAN-266` 正式取代旧版 `/old` 与 `/wall`，建立起克制、高辨识度的「墨黑底面 + 唯一橙灯（昨夜待处理）+ 单色斜纹（历史与挂起）」视觉语言，具备以下成熟基础：

- **设计系统完整**：`DESIGN.md` 与 `styles/base.css` 统一了深/浅双主题 Token、字体（`Host Grotesk` / `Hedvig Letters Serif` / `Yexun Mono`）、WCAG AA 对比度自动断言（`tests/test_lan260_browsers.py` `FAINT`）与 `prefers-reduced-motion` 支持。
- **3D 架构页工程过硬**：`pages/arch/scene.ts` 具备懒加载分包、无独显/软件 WebGL 自动回退静态图，以及完整的 `dispose()`（释放几何体、材质、贴图、灯光、`WebGLRenderTarget`、监听器并 `forceContextLoss()`）。
- **基础交互与无障碍起步良好**：全局 `⌘K`/`Ctrl+K` `Finder`（含 `role="combobox"`、`aria-activedescendant`）、`[`/`]` 跨夜快捷键、`HoldDialog` 原生 `<dialog>`、`Matrix` `Axis` `role="slider"` 键盘选夜。

### 2. 存在的问题及代码证据

按 7 项产品化维度逐一审计 `frontend/src/next/` 代码：

1. **4K（3840px）与超宽屏（2560px+）缺少宽度上限与比例约束**：
   - 全站最高响应式断点止步于 `@media (min-width: 1640px)`（`styles/base.css` L184、`styles/overview.css` L1184），`.stage` 和 `.board` **无任何 `max-width` 容器约束**。
   - 在 3840×2160 屏幕上，`.board` 24 列拉宽至 ~3760px，而 `--tall` 固定 `250px`、`--stage` 固定 `620px`，导致卡片极度扁平；`pages/overview/Matrix.tsx` L53 中 `line = Math.max(19, Math.min(22, step * 0.86))` 封顶行高 22px 而 `step` 随宽度无限放大，使矩阵格拉伸成 ~100px×19px 的细长条；`risks.css` L38 左侧列表固宽 `400px` 而右侧拉宽至 `3350px`。
   - `tests/test_lan260_browsers.py` L47–48 仅覆盖 `390x844`、`768x1024`、`1440x900`、`1920x1080`，未覆盖 `2560x1440` 或 `3840x2160`。
2. **移动端（390px）触控浏览与顶栏拥挤**：
   - `Matrix.tsx` L65（`if (event.pointerType === "touch") return;`）在触屏端跳过悬浮预览，点击某格直接切换设备，移动端无法查看特定历史夜状态。
   - `styles/shell.css` L505–533 在 `<= 900px` 顶栏需挤入品牌标、日期切换、「回到最新」、搜索按钮与「拂晓简报」下载按钮，`<= 379px` 甚至被迫隐藏品牌标。
3. **键盘操作与无障碍存在断层**：
   - `Shell.tsx` L50–59 仅提供 `[` / `]` 换夜与 `Ctrl+K` 找设备，缺少 `Risks` 列表与 `Overview` `Todo` 列表的 `j`/`k`（或上下方向键）快速巡检切换，也无 `?` 快捷键说明面板。
   - `pages/History.tsx` L281 的 `Bars` 仅设置 `role="img"` 与指针事件（`useNightPick`），**无 `tabIndex` 和键盘事件**，键盘用户无法查看历史柱状图具体夜晚。
   - `Matrix.tsx` L111 的 `.matrix-cells` 标记 `aria-hidden="true"` 且只支持鼠标点击，键盘无法聚焦或打开特定「设备 × 历史夜」。
   - `Shell.tsx` L73–86 左侧导航栏为纯图标模式，名称仅通过 CSS `[data-tip]:is(:hover, :focus-visible)` 悬浮显示；在平板横屏（如 1024px 触控屏）既无 `:hover` 又未切换底部栏，图标完全没有可见标签。
4. **设备 / 风险 / 历史 / 备份之间跨页关联不闭环**：
   - `pages/device/Problems.tsx` L106–148 在设备页列出了该设备的每条风险与 30 夜条带，但**没有直达 `/deck/risks/<id>/<code>` 的跳转链接**（无法一键看 AI 故障指导与判定依据），且**不能在设备页直接点「挂起」**（只有总览 `Focus` 和风险 `Detail` 传了 `onHold`）。
   - `pages/device/Hardware.tsx` L63 的「配置备份」链接仅跳到 `/deck/backups` 通用月历，不带 `?device=<id>` 定位或直开该设备最近一次差异。
   - `pages/History.tsx` 点击某一历史夜只刷新当前历史页终点，无法快速下钻查看「该夜相较前一夜具体是哪几台设备变差/恢复」。
5. **长时运行性能与轮询放大**：
   - `frontend/src/api/client.ts` L27–36 每 5 分钟执行 `refreshAll()` 清空整个内存缓存并同时重拉所有已挂载资源，**缺少 ETag/If-None-Match 或历史只读日期跳过机制**：即使页面停留在已固定的历史日期（`date !== latest`）或日批外时段（如 14:00），也会每 5 分钟全量重算并触发后端拷贝 `cockpit.sqlite` 与重读 150 个 JSON 文件。
   - `deploy/aiom/nginx-aion-aiom-accounts.conf` 未启用 `gzip`，导致 JS/CSS（尤其 578 KB `three.js`）明文传输。
6. **首次使用可发现性偏弱**：
   - 纯图标左侧栏无展开开关；「橙色=昨夜待处理、单色=历史、斜纹=已挂起/P2、空心框=采集失败」这套精炼视觉语法仅在 `Matrix` 底部有图例，在 `Overview` 顶部指标和 `History` 堆叠砖块上缺乏轻量提示，新运维人员首次上手需猜。
7. **真实运维工作流效率细节缺口**：
   - `Device.tsx` 页头无一键复制「设备名 + 管理 IP」按钮；`Overview` `Todo` 列表无快速过滤；日后 Phase 8 方向 A/C 的质量评分与端口/复发洞察需要清晰但不破坏极简视觉的承载位。

### 3. 根本原因分析

1. Phase 7 驾驶舱重做（`LAN-240`）首要目标是「按 `DESIGN.md` 在规定周期内完整交付 12 个页面并稳定切换 `/deck`」，重点保了 `1440px` / `1920px` 桌面与 `390px` 手机基线，尚未针对 4K 值守屏、平板触控与高频排障快捷路径做专项打磨。
2. 前后端数据刷新策略沿用了早期 Phase 6 的「定时清空全缓存」简单方案，未区分不可变历史日与动态当日。

### 4. 可能的技术方案

- **方案 1：仅修 CSS 断点与零散按钮**（改动小，但无法解决轮询放大、键盘缺口与跨页断点）。
- **方案 2：以 `DESIGN.md` 为约束的渐进式产品打磨（推荐）**：
  1. **4K/超宽屏容器与比例上限**：在 `.stage` 内为 `.board` 增加居中自适应最大内容宽（建议 `max-width: 2240px; margin-inline: auto;` 或按 `>= 2200px` 增设宽松间距 + 比例缩放 `--tall`/`--stage` 并限制 `Matrix` 单元格宽高比 `w <= 2.2 * h`），同步在 `test_lan260_browsers.py` 增加 `2560x1440` 与 `3840x2160` 溢出与对比度测试。
  2. **跨页闭环与运维效率**：
     - `device/Problems.tsx` 每条风险增加直达 `/deck/risks/<id>/<code>` 链接与管理员内联 `HoldButton`；
     - `device/Hardware.tsx` 配置备份链接携带 `?device=<id>` 并在 `Backups.tsx` 自动高亮/定位该设备；
     - `Device.tsx` 页头增加复用 `CopyButton` 的一键复制管理地址；
     - `History.tsx` 选中历史夜时提供「打开当夜总览 / 查看当夜风险变化」直达入口。
  3. **键盘与无障碍完善**：为 `Risks` 列表与 `Todo` 增加 `j`/`k` 切换；为 `History` `Bars` 补齐 `role="slider"` + 左右键选夜（复用 `Matrix` `Axis` 成熟模式）；新增 `?` 快捷键与图例速查 `<dialog>`；提供左侧栏可选展开/平板触控显示短标签，保持默认态仍为 `60px` 极简图标栏。
  4. **长时运行与传输优化**：
     - `client.ts` 对不可变历史日期（`date !== latest`）跳过无意义的 5 分钟重拉（仅继续轮询 `api.days()` 与 `api.pipeline()` 以便及时感知新夜完成）；
     - 后端 `cockpit/api.py` 为 `/api/days`、`/api/fleet`、`/api/timeline` 提供基于 `cockpit.sqlite` `rebuilt_at` 的弱 `ETag` + `304 Not Modified`，将闲时轮询降为零序列化开销；
     - 配合 P0 在 `aiom` nginx 开启 `gzip on`。
  5. **Phase 8 新能力自然融入（严格不破坏极简美学）**：在 `Collect` 页与 `Risks -> parse` 标签接入方向 A 的 7 维解析质量摘要；在 `Device` 页抽屉与 `Risks` 详情页接入方向 C 的端口历史、复发标签、配置变更关联与同型号对比**辅助洞察**（不创建第二套 P0–P3 风险视觉，严禁占用唯一橙灯 `--lamp`）。
- **方案 3：重新设计驾驶舱布局框架或更换 UI 组件库**（明确反对：违背「不再启动全量重置」原则且破坏已验证的 12 页资产）。

### 5. 不同方案的优缺点对比

| 维度 | 方案 1（零散补丁） | 方案 2（渐进式产品打磨，推荐） | 方案 3（二次重构） |
| --- | --- | --- | --- |
| 保留 `DESIGN.md` 视觉辨识度 | 是 | **完全保留并增强大屏/触控观感** | 破坏既有视觉与投入 |
| 真实运维效率提升 | 有限 | **显著**：排障路径少跳 2–3 次、全键盘可用、4K 值守屏不再拉伸畸变 | 高不确定性 |
| 长时运行与带宽改善 | 无 | **显著**：gzip + ETag 304 + 历史日免轮询大幅降低 `aiom` CPU/I/O | 与布局无关 |
| 回归风险 | 低 | **低**：全部改动可被 `vitest` + `test_lan260_browsers.py` 自动化守护 | 极高 |

### 6. 对现有架构的影响

- 不新增任何前端运行时依赖（零新增 npm 包），保持 `frontend/dist` 随仓库提交、`aiom` 零 Node 依赖模式不变。
- `ETag` / `304` 严格位于只读 `serve_cockpit_api.py` 内部，不改变任何 JSON 响应结构。
- 所有新增交互组件严格依赖真实后端 API 数据，无静态占位或伪造指标。

### 7. 实施复杂度

总体**中低**，可拆分为 3 个独立子任务：

1. 4K/超宽屏适配 + 移动端触控优化 + 浏览器多分辨率回归测试（低）
2. 设备/风险/历史/备份跨页闭环 + 键盘导航/`?` 速查 + 可发现性增强（中低）
3. `ETag` 304 + 历史日智能轮询 + Phase 8 质量/智能视图只读呈现（中）

### 8. 回归风险与缓解措施

| 风险 | 等级 | 缓解措施 |
| --- | --- | --- |
| `max-width` 或宽屏断点影响现有 `1440px`/`1920px` 布局与视觉节奏 | 低 | 严格把超宽容器上限设为 `>= 2200px`（`1440px`/`1920px` 零像素变化），并用 `test_lan260_browsers.py` 覆盖 `390`、`768`、`1440`、`1920`、`2560`、`3840` 六档视口 |
| 全局键盘快捷键（`j`/`k`/`?`）与中文输入法或表单输入冲突 | 低 | 严格复用 `Shell.tsx` L22–23 的 `typing(event.target)` + `isComposing` + `[role=dialog]` 守卫 |
| `ETag` 缓存导致新日批或修改挂起清单后前端看到旧数据 | 中 | `ETag` 必须包含 `cockpit.sqlite` `mtime/size` + `config/holds/risk-holds.yaml` `mtime` + `assist/status.json` `mtime` 哈希；写挂起成功后客户端继续调用 `refreshAll()` |

### 9. 测试与验收方式

- `frontend`: `tsc --noEmit` + `vitest`（覆盖快捷键守卫、历史日跳过轮询、跨页 URL 参数定位）+ `npm run build` + `dist` 一致性检查。
- `browsers`: 扩展 `tests/test_lan260_browsers.py`，增加 `2560x1440` / `3840x2160` 溢出与对比度断言、键盘 `j`/`k`/`?` 及 `History` 滑块测试、设备页直达风险详情与内联挂起端到端流程测试。
- 后端 `pytest`: 验证 `If-None-Match` 命中返回 `304`、挂起文件或索引变动后 `ETag` 立即失效返回 `200`。
- 生产验证：仅在上线后用真实桌面（含 4K/宽屏与 Safari/Windows）和手机浏览器抽查即可，不涉及采集或数据库修改。

### 10. 推荐实施方案

推荐**方案 2**，在 Phase 8 中作为 **M8.3（P3）** 执行；其中低风险、高收益的 **nginx `gzip`** 提前并入 **M8.0（P0）** 随 `setup_aion_web.ps1` 加固一并落地。

---

## 第二部分：Phase 8 总体命名、目标与优先级重评估

### 1. Phase 8 正式名称与目标建议

- **建议正式名称**：**Phase 8：数据可信度、运维历史智能与生产稳态深化**（英文副题：`Data Observability, Operational Intelligence & Production Hardening`）
- **核心目标**：
  1. 在零写操作前提下完成 Phase 7 只读生产证据核查（`T8-01a`，未取得完整实证前保持 `LAN-252` / `LAN-240` 未验收状态、绝不提前建议关闭），将生产增量同步部署拆为独立批准步骤（`T8-01b`），并根治 P0 级 SQLite 损坏/锁竞争（保持 `SCHEMA_VERSION = "3"` 不变）、升级预检与认证加密平台自备份缺口，使 `aiom` 达到 365 天无人值守稳态标准。
  2. 建立统一、可解释、零额外设备命令的 **7 维解析质量与数据可观测性模型**（命令层 × 分节/字段层双层正交状态语义），彻底消除 `basic` 与 `standard` 的静默解析盲区。
  3. 统筹规划唯一一次 SQLite `v3 → v4` 迁移，落地**确定性运维历史辅助洞察**（健康趋势、风险复发、全量端口历史、配置变更关联、同型号对比、故障前后对比），严格遵守「辅助洞察不创建第二套 P0–P3 风险体系」、AI 只解释事实与 `LAN-198` 配置隔离红线。
  4. 在保留新版深色驾驶舱视觉基线的前提下，补齐 4K/超宽屏、跨页运维闭环、全键盘无障碍与长时轮询优化。

### 2. 对建议优先级（P0 → P1 → P2 → P3）的批判性审视

经完整代码审计，**原始建议排序（P0 生产验收与可靠性 → P1 解析质量可观测性 → P2 运维历史智能 → P3 驾驶舱产品化）在逻辑和工程依赖上完全成立**，仅需加入两项关键架构微调以消除返工：

1. **微调 1（统筹唯一一次 SQLite `v3 → v4` 迁移，避免反复改表）**：经核实 `main`（`b0c9b1d`）的 `src/aion/cockpit/index.py` L29 当前 `SCHEMA_VERSION` **已为 `"3"`**（含 `schema_meta`、`day_index`、`device_index`）。P0 要加固 `cockpit/index.py` 的损坏恢复与原子切换，P1 要落 `quality_day` / `quality_device` 表，P2 要落 `device_metrics` / `risk_facts` / `port_transitions` 表。若不提前统筹，`cockpit/index.py` 会被反复迁移多次。**统一方案**：P0（`T8-02`）**严格保持 `SCHEMA_VERSION = "3"` 不变**（零 Schema 迁移风险）；P1（`T8-13`）与 P2（`T8-21`/`T8-22`）**统一规划唯一一次 `v3 → v4` 迁移**，在 `T8-13` 的 `_SCHEMA_SQL` 中一次性声明全部 5 张增量表（P1 先写入 `quality_day` / `quality_device`，P2 直接向已预声明的 `device_metrics` / `risk_facts` / `port_transitions` 写入数据，缺省空表完全兼容）。
2. **微调 2（低耦合快赢可并行）**：P0 的 `LAN-252` 只读取证（`T8-01a`）与独立批准的生产增量部署（`T8-01b`）受限于生产窗口与负责人操作；在此期间，纯离线研发任务（如 P0 的 `T8-02`、`T8-03`、`T8-04`、`T8-05`、P1 的 `T8-11` 与 P3 的 `T8-31`）可并行推进，无需干等。

### 3. 里程碑划分（建议 4 个里程碑）

| 里程碑 | 优先级 | 名称 | 核心出口标准 |
| --- | --- | --- | --- |
| **M8.0** | P0 | 生产验收、隐私与可靠性收尾 | 完成 `T8-01a` 只读生产证据核查（**无实际实证前保持 `LAN-252`/`LAN-240` 未验收、不得建议关闭**；仅在实证全绿并经负责人独立批准 `T8-01b` 后由负责人决定是否关闭并打 `v0.7.0`）；SQLite（保持 `SCHEMA_VERSION = "3"`）损坏全量自愈与 WAL 锁竞争根治；`setup_aion_web.ps1` 预检回滚 + gzip；具备 AEAD 加密、密钥管理与解密恢复验证的平台自备份演练通过；`tests/fixtures/` 脱敏收口 |
| **M8.1** | P1 | 解析质量与数据可观测性 | 7 项质量指标 + 双层正交状态语义上线（设备不支持/未采集/命令失败绝不误判为解析失败，未知字段绝不标为 `ok`）；统一 SQLite `v3 → v4` 迁移落地；`basic` 与 `standard` 解析盲区消除；离线回放产出 22 台设备按 `(vendor, model, software_version)` 的基线质量报告；P0–P3 风险零漂移 |
| **M8.2** | P2 | 运维历史智能与关联分析 | 直接复用 SQLite `v4` 预声明的指标/风险事实/端口边表（不再触发新迁移）；健康趋势、风险复发、全量端口历史、配置变更域关联、同型号对比与故障前后对比 API + 回归测试全绿；严守辅助洞察契约（不创建第二套 P0–P3 风险体系） |
| **M8.3** | P3 | 驾驶舱产品化演进（及硬件就绪后的 `LAN-198`） | 4K/超宽屏适配 + 6 档视口 Playwright 覆盖；设备/风险/历史/备份跨页闭环与键盘效率；ETag 304 闲时零开销；质量与辅助洞察自然融入 `/deck`（不占用唯一橙灯 `--lamp`） |

---

## 第三部分：Linear 任务创建建议（供负责人审阅，未自动执行）

> **去重声明**：以下方案已核对 Linear `P-LAN-1` 全部历史与未完成票据，**不重复创建** `LAN-252`（继续作为 `T8-01a` 只读核查的承载票，未取证前保持 `In Progress`）、`LAN-240`（继续 `In Review`，依赖 `LAN-252` 实证）、`LAN-198`（继续保留在 Backlog 等待 Windows 算力机硬件到位）。

### 父任务结构总览

| 建议编号（占位） | 里程碑 | 优先级 | 建议父任务标题 | 关联现有票 |
| --- | --- | --- | --- | --- |
| **E8-0** | M8.0 | Urgent / High | Phase 8-P0：生产只读取证与独立同步、SQLite 可靠性加固、加密自备份与隐私卫生 | 配合 `LAN-252` / `LAN-240`（未取证前不建议关闭） |
| **E8-1** | M8.1 | High | Phase 8-P1：统一解析质量评价模型、双层状态语义与 SQLite `v3 → v4` 迁移 | 延续 `LAN-152` ADR |
| **E8-2** | M8.2 | Medium | Phase 8-P2：确定性设备历史趋势、全量端口追踪与故障关联辅助洞察 | 消费 `LAN-242`，严守非风险边界与 `LAN-198` 隔离 |
| **E8-3** | M8.3 | Medium / Low | Phase 8-P3：新版驾驶舱 4K 适配、跨页工作流闭环与长时性能优化 | 延续 `LAN-240` / `DESIGN.md` |

---

### M8.0（P0）子任务详单

#### T8-01a（配合现有 `LAN-252`，不新建重复票，Priority: Urgent）：2026-12-26 生产夜间只读证据核查（零写操作）

- **问题**：截至 2026-12-27 复核 Linear，`LAN-252` 仍为 `In Progress`（最新评论停留在 2026-12-25 `aiom` 部署 `ded7d67`），2026-12-26 夜间日批、`LAN-242` 全量端口、13:00 `AI-OM-assist` v2 与现网真实账号页面均无实际证据记录。
- **目标**：在**零写操作、不改变生产环境**的前提下，收集 `aiom` 现网 `ded7d67` 的 5 项只读证据（`phase8-current-state-audit.md` §4.2 步骤 A 的 A1–A5）并客观记入 `LAN-252` 评论，供负责人裁决验收状态。
- **实施边界**：仅只读检查 `aiom` 已有日志、数据产物与浏览器页面；**严禁拉取代码、修改配置、重启服务、触发采集、修改任务计划或关闭 Linear 票据**。
- **技术方案**：按 `phase8-current-state-audit.md` §4.2 清单逐项核对 A1（`logs/nightly-<day>.log` 与 `4/4` 流水线）、A2（多端口设备 `interfaces.json` 全量端口与前面板渲染）、A3（`assist/status.json` v2 跑通）、A4（管理员与只读账号逐页核验及 `21080ee` 回退基线）、A5（2026-12-24 遗留决策项去向），并将脱敏摘要记入 `LAN-252` 评论。**未取得全部实证前，保持 `LAN-252` / `LAN-240` 未验收状态，绝不建议关闭**；若核查发现异常，先开修复票并在修复后重观完整一夜。
- **前置依赖**：无（最先执行）。
- **验收标准**：A1–A5 全部具备客观只读证据并记录至 `LAN-252`；结论严格以实证为准，不预设通过。
- **自动化测试要求**：无（纯生产只读取证，不改代码）。
- **是否需要真实生产环境验证**：**是**（核心即 `aiom` 现网只读核验）。

#### T8-01b（独立部署与文档收口任务，隶属 E8-0，Priority: High）：经负责人批准的 `aiom` 增量部署同步与文档漂移修正

- **问题**：`ded7d67` 之后 `main` 已合入 PR #300（`eb62a14`，`LAN-268`）与 PR #301（`b0c9b1d`，`LAN-269`）但尚未同步至 `aiom`（云端演示站亦待负责人决定是否更新）；同时 `PROGRESS.md`（L17、L29）与 `docs/ops-cloud-demo.md`（L227）存在 3 处文档漂移。
- **目标**：将**变更生产环境的部署操作**与 `T8-01a` **只读取证**严格解耦；在负责人审核 `T8-01a` 结果并单独批准后，按规范完成 `aiom` 增量同步（及云端演示决策）并修正 3 处文档漂移。
- **实施边界**：代码仓仅修改 `PROGRESS.md`、`docs/ops-cloud-demo.md`、`CHANGELOG.md`；`aiom` 拉取代码与健康复检须获负责人独立书面批准后执行；**不自动关闭 `LAN-252`/`LAN-240`**（仅当 `T8-01a` 实证全绿且负责人显式拍板后，方由负责人关闭并决定是否打 `v0.7.0` 标签）。
- **技术方案**：在 `T8-01a` 完成现网基线核查后，经负责人批准在非日批窗口于 `aiom` 拉取最新 `main`（`b0c9b1d`）并做只读页面健康复检，记录同步提交号与云端演示决策至 `LAN-252`；仓库侧提交单 PR 修正 3 处文档漂移。
- **前置依赖**：`T8-01a`（避免部署覆盖破坏原始 2026-12-26 验收现场）+ 负责人明确批准。
- **验收标准**：`PROGRESS.md` 与实际部署一致、`docs/ops-cloud-demo.md` 无已删除前端路径、`lint_markdown.py` 0 错误；若批准执行部署，则在 `LAN-252` 留存同步后健康复检记录。
- **自动化测试要求**：`scripts/lint_markdown.py`、`tests/test_lan184_host_config.py`。
- **是否需要真实生产环境验证**：**是**（生产增量部署与复检须在 `aiom` 经负责人批准执行）。

#### T8-02（子任务，隶属 E8-0，Priority: High）：SQLite 索引损坏全量自愈、WAL 稳定化、断批一致与清理联动（保持 `SCHEMA_VERSION = "3"`）

- **问题**：`cockpit/index.py`（当前 `SCHEMA_VERSION = "3"`，L29）遇损仅重建当日导致历史丢失、WAL→DELETE 吞错导致 `aionweb` 降级、缺 `summary` 时不回退 `meta`；`state.py` 每请求整库拷贝 SQLite；`cleanup.py` 不裁剪过期索引行与超期 `assist/`；`auth.db` 非 WAL 模式存在高并发锁争用风险。
- **目标**：在不改变现有 SQLite Schema 版本（保持 `SCHEMA_VERSION = "3"`）的前提下，根治全链路数据一致性与读写锁可靠性缺陷。
- **实施边界**：仅改 `src/aion/cockpit/index.py`、`src/aion/recovery/state.py`、`src/aion/cleanup.py`、`src/aion/auth/store.py` 及对应测试；**P0 严格不改变 `SCHEMA_VERSION = "3"` 表结构**，不改 `risk_engine.py`。
- **技术方案**：
  1. `connect_index()` 检测到损坏重开新库时返回标志，触发 `rebuild_index` 自动走 `--all-days` 恢复全历史；
  2. `_settle_journal_for_readers()` 改为带有限退避重试的 `PRAGMA wal_checkpoint(TRUNCATE)` + 切 `DELETE` + `PRAGMA integrity_check`，失败显式记录告警并返回非 0；
  3. `index.py` 在缺 `summary_<profile>.json` 时复用 `load_day.py` 的 `meta_<profile>.json` 汇总口径；
  4. `state.py` `_read_day_index()` 基于 `(mtime_ns, size)` 缓存查询结果，避免每次轮询复制整个 SQLite 文件；
  5. `cleanup.py` 增加清理过期索引行与清理超期 `*.tmp`（保留保护日）；
  6. `auth/store.py` 初始化时开启 `PRAGMA journal_mode=WAL` 与 `synchronous=NORMAL`（保留 `busy_timeout=10000`）。
- **前置依赖**：无（可与 `T8-01a` 并行开发，待生产准入后上线）。
- **验收标准**：上述 6 项缺陷全部具备复现与修复验证，Windows 并发只读/写测试零锁错，`SCHEMA_VERSION` 保持 `"3"` 不变。
- **自动化测试要求**：新增 `tests/test_p8_sqlite_reliability.py`（损坏恢复全历史、并发只读下 WAL 切换、断批 `meta` 一致、清理后无幽灵行、`auth.db` 并发写、`SCHEMA_VERSION == "3"` 断言），跑通 `pytest tests` 与 `pyright`。
- **是否需要真实生产环境验证**：**是**（上线后观察一个完整 02:30–04:30 夜批 + 驾驶舱刷新，确认无 `-wal` 滞留与 `aionweb` 降级日志）。

#### T8-03（子任务，隶属 E8-0，Priority: High）：`aiom` 升级脚本原子预检回滚、nginx Gzip 与下载审计贯通

- **问题**：`deploy/aiom/setup_aion_web.ps1` 使用 `$ErrorActionPreference='Continue'` 且覆盖 `nginx.conf` 前不跑 `nginx -t`、失败不回滚；`nginx-aion-aiom*.conf` 未启用 `gzip`（578 KB `three.js` 未压缩）；`/export/*` 审计仅在 `auth_request` 前置落库，与 `cockpit/api.py` 实际响应状态/字节数脱节。
- **目标**：使 `aiom` 升级脚本具备与 `switch_login.ps1` 同等的原子安全与回滚能力，降低静态资源传输体积 60%+，实现导出审计闭环。
- **实施边界**：修改 `deploy/aiom/setup_aion_web.ps1`、`deploy/aiom/nginx-aion-aiom*.conf`、`src/aion/cockpit/api.py` 及测试；不修改登录模式默认选择，不放宽任何安全响应头或 ACL。
- **技术方案**：
  1. `setup_aion_web.ps1` 切为 `$ErrorActionPreference = 'Stop'`，写临时配置跑 `nginx -t`，备份旧配置，重启后做 20 次本机活检，失败自动恢复旧配置；
  2. 两套 `aiom` nginx 模板同步启用 `gzip on`（`text/css`、`application/javascript`、`application/json`、`image/svg+xml`，`gzip_min_length 1024`）；
  3. nginx `/export/` 透传 `auth_request_set $aion_user $upstream_http_x_aion_user; proxy_set_header X-Aion-User $aion_user;`，`cockpit/api.py` 访问日志记录 `user`、`status`、`bytes`（不给 `cockpit` 服务写 `auth.db` 权限）。
- **前置依赖**：无（可与 `T8-02` 并行开发）。
- **验收标准**：非法 nginx 模板会被 `setup_aion_web.ps1` 拦截且现网零中断；`.js`/`.css` 响应带 `Content-Encoding: gzip`；导出日志包含用户与实际字节数。
- **自动化测试要求**：扩展 `tests/test_lan218_web_stack.py` 验证两模板一致性、gzip 响应头及导出日志用户字段；`tests/test_lan184_host_config.py` 全绿。
- **是否需要真实生产环境验证**：**是**（在 `aiom` 非日批窗口执行一次 `setup_aion_web.ps1` 验证并查浏览器 Network 压缩体积）。

#### T8-04（子任务，隶属 E8-0，Priority: High）：平台关键状态认证加密自备份、密钥管理与解密恢复校验工具

- **问题**：Yexun 缺乏对 `auth.db`、`gate.json`、私有 CA 私钥、`C:\Users\aiomsvc\.ssh\`、`config/` 及历史巡检产物的认证加密备份、密钥管理规范与恢复验证机制；仅靠明文打包加 SHA-256 无法防范备份介质泄露导致凭据和私钥失窃（**SHA-256 仅用于完整性校验，绝不等同于加密**）。
- **目标**：提供分层加密、密钥隔离、可重复且带真实解密恢复自检的平台状态离线备份工具与 Runbook。
- **实施边界**：新增 `scripts/backup_platform_state.py`（核心逻辑）、`scripts/run_platform_backup.ps1`（Windows 包装）与 `docs/ops-platform-backup.md`（与 `docs/ops-migrate-gw-to-vm.md` 互相链接）；**不自动注册 Windows 计划任务**（须负责人选定脱机目标路径与密钥方案后自行启用），不改变生产数据目录。
- **技术方案**：
  1. **一致热备**：使用 `sqlite3.Connection.backup()` 对 `auth.db` 在线热备（绝不直接文件复制正在写入的 SQLite）。
  2. **分层 AEAD 加密机制**：Tier 1 高敏资产（`auth.db`、`gate.json`、`ca.key`、`C:\Users\aiomsvc\.ssh\`、`config/device-inventory.json`、`config/settings.yaml`、模型令牌文件）落盘目标目录/NAS 前强制 **AEAD 认证加密**：首选 **`AES-256-GCM`** + `scrypt`（或 `PBKDF2-HMAC-SHA256 >= 600,000` 次迭代）+ 每份归档独立随机 128-bit salt 与 96-bit nonce（复用随 `paramiko>=3.5,<4` 已安装的 `cryptography`，如显式写入 `requirements.txt` 须在 PR 完成 `AGENTS.md` 五项依赖评审；零新增 Python 显式依赖备选方案为调用 `aiom` 已预装的 `openssl.exe` 执行 `AES-256-CBC` + `PBKDF2` + `Encrypt-then-MAC HMAC-SHA256`）。Tier 2 业务资产（`holds/`、`reports/`、`backups/`、`data/`）附带逐文件校验清单（其中含生产设备 `.cfg` 的 `backups/` 推荐纳入加密归档）。外层 `.sha256` 清单仅用于传输完整性核对，绝不替代加密。
  3. **密钥管理**：口令/KEK **严禁**存入 Git 仓库、脚本代码、配置文件、Windows 任务计划命令行参数或与备份包相同的磁盘/NAS 目录；交互模式无回显输入，未来经负责人批准启用无人值守定时备份时须通过 Windows 账号作用域隔离的 **DPAPI（`ProtectedData`）** 封装密钥，并离线双备份恢复口令以防整机损毁后锁死；加密头携带 `format_version`/`kdf`/`cipher`/`key_id` 支持密钥轮换。
  4. **强制解密恢复验证（`--verify`）**：不得仅校验密文 SHA-256，必须在临时沙箱目录**真实输入密钥解密 + 解包** → 验证 AEAD 认证标签与逐文件 SHA-256 → 对恢复出的 `auth.db` 运行 `PRAGMA integrity_check` 及 `accounts`/`audit` 表行数核验 → 语法解析校验恢复出的 YAML/JSON 配置 → `try/finally` 彻底清理临时明文目录。
- **前置依赖**：无（可并行）。
- **验收标准**：对模拟 `aiom` 目录完成分层加密备份、错误口令拒绝、密文篡改拦截与沙箱真实解密恢复验证，`auth.db` 通过完整性检查且账号/审计记录 100% 一致，临时明文零残留。
- **自动化测试要求**：新增 `tests/test_p8_platform_backup.py` 覆盖在线热备、AEAD 往返加解密、错误口令拒绝、密文篡改触发认证标签失败、SHA-256 篡改检测、沙箱解密恢复 `PRAGMA integrity_check` + YAML/JSON 校验及临时目录清理。
- **是否需要真实生产环境验证**：**是**（由负责人在 `aiom` 选定脱机目标路径与密钥方案后执行一次干跑与临时目录真实解密恢复演练）。

#### T8-05（子任务，隶属 E8-0，Priority: Medium）：`tests/fixtures/` 隐私深度核查、RFC 5737 化与门禁扩展（+ 补 H3C `basic` 脱敏样本）

- **问题**：`tests/fixtures/` 现存 17 文件 220 处 RFC 1918 地址、12 处 MAC、2 处日志用户名形态且被 `test_lan184_host_config.py` 豁免；同时完全缺少 H3C `basic` 样本。
- **目标**：消除公开仓库测试样本中的任何私网/真实标识残余，补齐 H3C `basic` 合成/脱敏样本，将样本纳入长期隐私门禁。
- **实施边界**：仅修改 `tests/fixtures/`、相关测试预期及 `tests/test_lan184_host_config.py`；**严禁改写 Git 历史**；不得改变任何 parser 业务行为。
- **技术方案**：按 `192.0.2.0/24` / `198.51.100.0/24` / `203.0.113.0/24`、本地管理 MAC（`02xx-...`）与 `operator` 统一替换样本中残余私网地址/MAC/用户名，同步更新对应 `standard_parse_baseline.json`；新增 H3C `basic` 脱敏标准样本目录；扩展 `test_lan184_host_config.py` 覆盖 `tests/fixtures/`。
- **前置依赖**：无（可并行）。
- **验收标准**：`tests/fixtures/` 零 RFC 1918 地址、零真实 OUI MAC、零未掩码日志账号；全量 `pytest tests` 100% 通过。
- **自动化测试要求**：扩展后的 `tests/test_lan184_host_config.py` + 全量 `tests/test_*_basic*.py`、`tests/test_*_standard*.py`。
- **是否需要真实生产环境验证**：**否**（纯仓库测试样本与 CI 门禁）。

#### T8-06（子任务，隶属 E8-0，Priority: Medium）：日报 `day_trends.py` 与驾驶舱「已恢复 vs 未确认」口径统一（B6）

- **问题**：设备当日采集失败或对应分节未评估时，`day_trends.py` 仍将昨日风险标为「今日消失（`resolved`）」，与驾驶舱读侧语义矛盾。
- **目标**：让 `analysis.json`、`daily_inspection.html` 与驾驶舱使用同一套 `unconfirmed` 判定逻辑（**需先获负责人书面确认**）。
- **实施边界**：修改 `src/aion/analysis/day_trends.py`、`src/aion/report/renderer.py` 及 `cockpit/deck.py` 简化重复逻辑；**严禁修改 P0–P3 等级与健康设备率**。
- **技术方案**：抽取 `RiskReports` 的最小未评估/未采集判定逻辑至 `src/aion/analysis/`（遵守模块单向依赖），在 `day_trends.py` 新增 `unconfirmed` 分组，`resolved` 仅保留当日确认采集且评估正常的消失风险。
- **前置依赖**：`T8-01a`（经负责人在步骤 A5 中书面确认 B6 决策项）。
- **验收标准**：缺采或 `environment_unparsed` 场景下，日报 HTML 与驾驶舱均显示「采集失败/未评估，未确认是否恢复」，而非「今日消失」。
- **自动化测试要求**：扩展 `tests/test_lan172_regression.py`、`tests/test_daily_report.py`、`tests/test_lan253_risk_nights.py`。
- **是否需要真实生产环境验证**：**否**（离线历史样本回归即可充分验证；上线后随正常日批生效）。

---

### M8.1（P1）子任务详单——方向 A：Parser Quality & Data Observability

#### T8-11（子任务，隶属 E8-1，Priority: High）：采集元数据增强、CLI 拒绝统一与 SSH/解析异常分离

- **问题**：`collect.py` 落盘丢弃 `CommandResult.rejected`、缺少 `section`/`truncated`/`duration_ms`/`raw_lines`，且将解析异常混为采集失败；`identity.json` 静默库存回填掩盖解析失配；三厂商 `*_basic.py` CLI 拒绝判断不一致。
- **目标**：在不增加任何 SSH 命令的前提下，为质量引擎提供无损采集元数据与真实字段来源标记。
- **实施边界**：修改 `src/aion/collect.py`、`src/aion/cli_reject.py`、`src/aion/parsers/{huawei,h3c,dptech}_basic.py`；严禁改动 `profiles/basic.py` 命令表与既有字段值。
- **技术方案**：`meta_<profile>.json` 的 `commands[]` 新增向后兼容字段 `section`、`rejected`、`truncated`、`duration_ms`、`raw_lines`；顶层新增 `stage_error_kind`；`identity.json` 新增 `field_sources`；三厂商 `*_basic.py` 统一调用 `cli_reject.py`。
- **前置依赖**：无（可在 M8.0 期间提前并行启动）。
- **验收标准**：模拟 CLI 拒绝、截断、解析抛异常、库存回填 4 类场景在 `meta_*.json` 与 `identity.json` 中 100% 可区分，且旧测试全部不变绿。
- **自动化测试要求**：新增 `tests/test_p8_collect_metadata.py`；跑通 `test_readonly_commands.py`、`test_import_boundaries.py`、`test_collect*.py`。
- **是否需要真实生产环境验证**：**是**（合并后观察 1 夜 `aiom` 真实落盘 `meta_*.json` 与 `identity.json` 字段完整且耗时无回归）。

#### T8-12（子任务，隶属 E8-1，Priority: High）：轻量 `SectionDiag` 诊断协议与三厂商 `basic`/`standard` 解析器埋点

- **问题**：`basic` 零解析告警、`standard` 存在 `count > 0` 掩盖部分漏解析、DPtech 忽略 `The number of ports: N`、Huawei/DPtech 静默丢行或归入 `other`/`generic`。
- **目标**：让 6 个厂商解析器在不改变任何既有业务字段的前提下，输出符合双层正交状态语义的 `parse_diagnostics_<profile>.json`。
- **实施边界**：新增 `src/aion/parsers/_diagnostics.py` 并对 6 个 parser 埋点；严禁引入外部依赖，严禁违反 `test_import_boundaries.py`，**严禁顺手改现有业务解析结果**。
- **技术方案**：定义 `SectionDiag` 数据类，采用精确分节状态枚举（`"ok" | "field_missing" | "parse_partial" | "parse_failed" | "not_evaluated"`），记录 `candidate_lines`、`parsed_lines`、`unknown_lines`、`unknown_tokens`（受控上限，禁存原始日志整行）、`declared_count`、`parsed_count`；接入 `collect.py` 落盘 `data/<day>/<id>/parse_diagnostics_<profile>.json`。
- **前置依赖**：`T8-11`（以及建议 `T8-05` 补齐 H3C `basic` 样本后更佳）。
- **验收标准**：全部现有 `standard_parse_baseline.json` 与业务单测字节级零回归；变异样本（部分传感器未知状态、DPtech 端口数失配、退格残余、未识别 `basic` 输出）全部准确产出 `parse_partial`/`parse_failed` 与 `unknown_*` 计数；上游未采集/不支持/命令失败仅产出 `not_evaluated` 绝不误判为 `parse_failed`。
- **自动化测试要求**：新增 `tests/test_p8_parser_diagnostics.py`（覆盖 3 厂商 × `basic`/`standard` 的正常、合法可选缺失与变异输入）+ 泄漏检查（诊断文件不含 IP/主机名/原始日志）。
- **是否需要真实生产环境验证**：**否**（先用离线 fixtures 验证，随 `T8-13` 一并在真实历史数据回放验证）。

#### T8-13（子任务，隶属 E8-1，Priority: High）：统一 7 维离线质量引擎 `aion.quality`、`quality.json` 与统一 SQLite `v3 → v4` 迁移

- **问题**：缺乏按 `(vendor, model, software_version)` 聚合 7 项质量指标（采集率、命令率、完整性、解析率、字段覆盖、未知字段、能力覆盖）的统一计算与存储层；同时 P1 与 P2 均需扩展 `cockpit.sqlite`（当前 `SCHEMA_VERSION = "3"`），须统筹单次迁移。
- **目标**：构建数据驱动的离线质量评估器 `src/aion/quality/`，产出 `reports/<day>/quality.json`，并执行 Phase 8 唯一一次 SQLite `v3 → v4` 迁移（`SCHEMA_VERSION = "4"`），在 `_SCHEMA_SQL` 中一次性声明全部 5 张增量表（`quality_day`、`quality_device` + 预留给 P2 的 `device_metrics`、`risk_facts`、`port_transitions`）。
- **实施边界**：新增 `src/aion/quality/{contracts,evaluate,cli}.py`、`scripts/evaluate_quality.py` 及 `cockpit/index.py` `v3 → v4` 扩展；**绝不修改 `risk_engine.py`、不调 AI、不加 SSH 命令**。
- **技术方案**：声明式定义 13 项平台能力与分节契约表，严格落实命令层（`not_collected` / `device_unsupported`[`confirmed_unsupported`/`unconfirmed_rejected`] / `command_failed` / `command_ok`）× 分节/字段评估层（`not_evaluated` / `field_missing` / `parse_partial` / `parse_failed` / `ok`）双层正交状态机，离线复用 `raw/`（过期则降级标 `not_evaluated`/`raw_expired`）+ `data/` + `parse_diagnostics_*.json` + `capabilities.py`，输出 7 项指标与设备能力矩阵（同时显式曝光 `device`、Huawei `environment` 死采集项）；接入 `demo/sanitize.py` 脱敏与泄漏扫描；挂接 `run_report_daily.ps1` / `rebuild_cockpit_index.py` 旁路（失败不阻断正式日报）。
- **前置依赖**：`T8-02`（SQLite 原子重建基础）、`T8-12`（`SectionDiag` 协议）。
- **验收标准**：离线 7 维质量计算在 22 台样本上耗时 `< 300ms`；`v3 → v4` 迁移自动触发全历史重建且 P2 预留表缺省为空时旧查询 100% 兼容；设备不支持/未采集/命令失败 0 误判为解析失败；死采集与未知字段 100% 曝光；Demo 构建通过零泄漏扫描。
- **自动化测试要求**：新增 `tests/test_p8_quality_engine.py`（7 指标公式、双层正交状态互斥、机型聚合、`v3 → v4` 迁移与旧日期降级、Demo 脱敏零泄漏、`test_import_boundaries.py` 守护）。
- **是否需要真实生产环境验证**：**是**（在 `aiom` 对最近 30 天已落盘数据做只读回放到临时目录，产出首份真实 22 台设备质量基线交负责人评审）。

---

### M8.2（P2）子任务详单——方向 C：Operational Intelligence

#### T8-21（子任务，隶属 E8-2，Priority: Medium）：SQLite `v4` `device_metrics`/`risk_facts` 写入、健康趋势引擎与风险复发/抖动辅助洞察

- **问题**：单设备趋势每次直读约 150 个 JSON 文件；缺采 1 天重置连续天数；缺少健康指标基线漂移与风险复发/抖动度量。
- **目标**：复用 `T8-13` 在 `v3 → v4` 迁移中已声明的 `device_metrics` 与 `risk_facts` 表（不再触发新的 Schema 迁移），提供毫秒级查询的设备健康趋势（中位数/MAD/Theil-Sen 斜率）与 30/90 天复发/抖动**辅助洞察**。
- **实施边界**：扩展 `cockpit/index.py` 写入器、新增 `src/aion/intelligence/{trends,recurrence}.py`、优化 `cockpit/deck.py` `assemble_device_trend`（保留无索引磁盘回退）；**严守辅助洞察契约（输出 `insight_type` + `signal_strength: info | attention`，绝不创建第二套 P0–P3 风险体系、不改 `analysis.json.risks[]`、不改健康设备率、不调 AI）**。
- **技术方案**：04:15 单日重建同步写入 `device_metrics` 与 `risk_facts`；确定性计算 30/90d 移动中位数、MAD、持续缓涨漂移标记、`streak_days`（跨缺采间隙不归零）、`episodes_30d` 与 `is_flapping`。
- **前置依赖**：`T8-13`（复用 `cockpit.sqlite` `v4` 表结构与重建框架）。
- **验收标准**：90 天 × 25 台重建耗时 `< 15s`，单日增量 `< 2s`；趋势与复发 API 响应 `< 50ms`；有效日 `< 7` 明确返回 `insufficient_history`；不改变既有 P0–P3 风险与健康设备率。
- **自动化测试要求**：新增 `tests/test_p8_intel_trends_recurrence.py`（覆盖单调漂移、尖峰过滤、缺采不重置、反复发作判定、非风险契约断言与性能断言）。
- **是否需要真实生产环境验证**：**否**（离线历史数据只读重建验证即可，随常规版本部署生效）。

#### T8-22（子任务，隶属 E8-2，Priority: Medium）：全量端口状态历史与错包增长追踪（复用 SQLite `v4` `port_transitions`，消费 `LAN-242`）

- **问题**：`LAN-242` 已落盘全量端口，但当前仅有聚合 Up/Total 计数，无法发现端口频繁震荡（flapping）、非预期切换与错包持续攀升。
- **目标**：复用 `T8-13` 在 `v3 → v4` 中已预声明的 `port_transitions` 边表（不再触发新 Schema 迁移），建立端口级历史辅助洞察能力，同时妥善兼容 `LAN-242` 之前 50 行截断的历史日。
- **实施边界**：扩展 `cockpit/index.py` 写入器、新增 `src/aion/intelligence/ports.py`；只读既有 `interfaces.json`，绝不新增 SSH 命令，不改既有 P0–P3 风险判定。
- **技术方案**：每日比对当日与前一有效采集日 `interfaces.json`（复用 `parsers/_ports.py` 端口名规范化），仅持久化状态变化边与错包正增量（计数器重启回绕标 `counter_reset`）；对 `len(interfaces_sample) < total` 的历史截断日仅比对交集端口防止误报。
- **前置依赖**：`T8-21`（SQLite `v4` 索引管道）及 `T8-01a`（通过只读核查确认 `LAN-242` 生产实跑数据格式）。
- **验收标准**：90 天全量端口边表体积 `< 5 MB`；精准输出 `flapping_ports`、`newly_down_ports`、`error_growing_ports`；`LAN-242` 切换边界零假阳性。
- **自动化测试要求**：新增 `tests/test_p8_intel_ports.py`（抖动、错包增长、计数器回绕、50 行→全量截断过渡）。
- **是否需要真实生产环境验证**：**是**（在 `aiom` 积累至少 7 天 `LAN-242` 全量端口数据后，只读回放抽查多端口核心交换机结果）。

#### T8-23（子任务，隶属 E8-2，Priority: Medium）：配置变更域标签 ↔ 风险时间窗关联、故障前后三态对比与同型号横向对比

- **问题**：配置变更与风险事件割裂；排障缺乏故障前健康态/故障态/恢复态一键对比；无法对同型号设备做横向离群检测。
- **目标**：落地三项高解释性排障**辅助洞察**引擎并暴露只读 API（`GET /api/device/<id>/intelligence`、`GET /api/risks/compare`），严格不暴露敏感配置原文、不创建第二套 P0–P3 风险体系。
- **实施边界**：新增 `src/aion/intelligence/{correlation,compare,peers}.py`、只读接口挂载至 `src/aion/cockpit/api.py`；严禁将配置正文写入 SQLite 或送入非 `LAN-198` 模型机；统一输出 `insight_type` + `signal_strength: info | attention`，严禁覆写 `analysis.json.risks[]` 或挂起清单。
- **技术方案**：
  1. 复用 `config_diff.py` 脱敏差异提取固定白名单配置域标签（`interface`/`vlan`/`ntp`/`snmp`/`acl`/`routing`/`aaa`/`stp`/`other`）存入 `device_metrics.backup_diff_tags`；
  2. 对 `[T_change, T_change + 3d]` 窗口匹配风险发作/恢复并按域映射表标注 `domain_and_time` / `time_only`；
  3. 故障前后对比自动定位 `pre_day`（最近健康夜）、`anchor_day`、`post_day` 输出资源/硬件/端口/变更结构化差异；
  4. 按 `(vendor, model, role)` 计算组中位数/IQR（`n < 3` 时仅展示对比值不打 `outlier` 标）。
- **前置依赖**：`T8-21`、`T8-22`。
- **验收标准**：涉敏配置变更测试中 SQLite 零明文密钥；3 项洞察输出均附完整日期与来源依据且不含第二套 P0–P3 风险字段；Demo 构建零泄漏。
- **自动化测试要求**：新增 `tests/test_p8_intel_correlation_peers.py`（时间窗关联、密钥零落盘、故障三态定位、同侪 `<3` 与 `>=3` 样本行为、非风险契约断言、Demo 泄漏扫描）。
- **是否需要真实生产环境验证**：**否**（离线历史只读回放核验后随版本发布）。

---

### M8.3（P3）子任务详单——方向 D：Cockpit Product Evolution

#### T8-31（子任务，隶属 E8-3，Priority: Medium）：4K / 超宽屏自适应、移动端触控预览与 6 档视口 Playwright 覆盖

- **问题**：无 `>1640px` 宽度上限导致 4K/超宽屏卡片拉扁、矩阵格畸变；移动端无法触控查看历史矩阵单格；浏览器测试未覆盖 2K/4K 视口。
- **目标**：保持 `1440px`/`1920px` 视觉零漂移的前提下，实现 2560px/3840px 优雅比例与移动端触控可用性，并将多视口纳入 Playwright 自动化守护。
- **实施边界**：修改 `frontend/src/next/styles/{base,shell,overview,device,risks,history}.css`、`pages/overview/Matrix.tsx`、`tests/test_lan260_browsers.py`；严禁破坏 `DESIGN.md` 视觉基线与配色语义。
- **技术方案**：超宽视口（`>= 2200px`）设置居中弹性内容上限并约束 `Matrix` 格最大宽高比；移动端支持轻触单夜高亮查看摘要、二次点击跳转；在 `test_lan260_browsers.py` 增设 `2560x1440` 与 `3840x2160` 溢出 + WCAG AA 对比度断言（同步评估把 `browsers` 提升为 CI 必选门禁）。
- **前置依赖**：无（纯前端与测试，可提前并行开发）。
- **验收标准**：`390`、`768`、`1440`、`1920`、`2560`、`3840` 六档视口全部零横向溢出、零对比度告警，`frontend/dist` 与源码一致。
- **自动化测试要求**：`npm run build` + `vitest` + `tests/test_lan260_browsers.py` 全视口矩阵通过。
- **是否需要真实生产环境验证**：**否**（建议在真实 4K 与 Safari/Windows 浏览器做一次人工目视确认）。

#### T8-32（子任务，隶属 E8-3，Priority: Medium）：设备/风险/历史/备份跨页闭环、键盘快捷导航与首次使用可发现性

- **问题**：设备页风险无法直跳风险详情或内联挂起；配置备份链接不定位设备；`Risks`/`Todo`/`History` 缺键盘导航；平板纯图标侧栏无可见标签，缺视觉图例与快捷键速查。
- **目标**：打通高频运维排障最短路径，实现全键盘友好操作与新用户零门槛上手。
- **实施边界**：修改 `frontend/src/next/` 对应页面与部件（`Shell.tsx`、`pages/device/{Problems,Hardware}.tsx`、`pages/Device.tsx`、`pages/Backups.tsx`、`pages/Risks.tsx`、`pages/History.tsx`）；严禁新增第三方前端库。
- **技术方案**：设备页 `Problems.tsx` 增加风险详情直链与管理员内联 `HoldDialog`、`Device.tsx` 页头加 `CopyButton`、`Hardware.tsx` 带 `?device=<id>` 跳转；`History` 柱图补 `role="slider"` 键盘选夜；新增 `j`/`k` 列表切换与 `?` 快捷键/图例速查弹窗；左侧栏支持用户可控展开开关且平板横屏显示短文字。
- **前置依赖**：`T8-31`（串行维护 `frontend/dist` 减少合并冲突）。
- **验收标准**：从设备页一键直达风险指导与挂起、纯键盘可完成「总览 → 风险 → 历史 → 设备」巡检闭环，无输入法冲突。
- **自动化测试要求**：`vitest` 新增快捷键与跨页参数测试 + `test_lan260_browsers.py` 端到端交互用例。
- **是否需要真实生产环境验证**：**否**（CI 浏览器测试全覆盖）。

#### T8-33（子任务，隶属 E8-3，Priority: Medium）：只读 API `ETag` 304、历史日智能轮询与 Phase 8 质量/辅助洞察界面接入

- **问题**：前端每 5 分钟清空缓存全量轮询（含不可变历史日期）导致 `aiom` 无谓 I/O 与序列化开销；同时 M8.1（解析质量）与 M8.2（运维历史辅助洞察）需要克制、只读、真实数据驱动的前端入口。
- **目标**：将闲时自动刷新开销降至最低，并将 Phase 8 质量指标与历史辅助洞察自然融入 `/deck` 现有页面（不增设多余顶层菜单、不创建第二套风险视觉）。
- **实施边界**：修改 `src/aion/cockpit/api.py`、`frontend/src/api/client.ts` 及 `Collect`/`Risks`/`Device` 对应面板；严格遵循真实数据驱动，无数据时显式标注「暂无数据」，不伪造图表；**辅助洞察严禁占用 `DESIGN.md` 唯一橙灯（`--lamp`）或改变总览待办队列排序**。
- **技术方案**：
  1. `cockpit/api.py` 对只读查询响应附加基于索引/挂起/状态文件 `mtime` 的弱 `ETag`，命中 `If-None-Match` 直接返回 `304`；
  2. `client.ts` 在停留在历史日期（`date !== latest`）时跳过重拉不可变资源；
  3. `Collect` 页与 `Risks -> parse` 标签嵌入 M8.1 7 维解析质量与按厂商/型号覆盖矩阵；
  4. `Device` 页抽屉与 `Risks` 详情嵌入 M8.2 健康漂移、复发次数、端口抖动/错包、配置变更关联与故障前后对比辅助洞察面板。
- **前置依赖**：`T8-13`（质量 API）、`T8-23`（运维智能 API）与 `T8-32`（前端基线）完成后完整接入（`ETag` + 历史日智能轮询可拆出前置先行）。
- **验收标准**：页面连开 24 小时无内存泄漏、闲时轮询均为 `304` 或跳过；质量与辅助洞察视图在真实/样本/Demo 数据根下均正常呈现、不占用 `--lamp` 且通过 WCAG AA 检查。
- **自动化测试要求**：后端 `ETag`/缓存失效单测 + 前端 `vitest` + `test_lan260_browsers.py` 全量通过。
- **是否需要真实生产环境验证**：**是**（在 `aiom` 观察值守大屏长时刷新 24 小时内存与 nginx 访问日志 `304` 占比）。

---

## 第四部分：并行与串行执行编排图

```mermaid
flowchart TD
    subgraph Wave0["Wave 0：立即启动（只读核查 + 可并行离线 P0/P1）"]
        T8_01a["T8-01a (LAN-252)<br/>2026-12-26 生产只读证据核查<br/>[零写操作 / 需生产只读]"]
        T8_02["T8-02<br/>SQLite 损坏自愈 / WAL / 断批 / 清理<br/>[保持 v3 / 可并行开发]"]
        T8_03["T8-03<br/>setup_aion_web 预检回滚 + gzip + 导出日志<br/>[可并行开发]"]
        T8_04["T8-04<br/>平台状态 AEAD 加密自备份与解密验证<br/>[可并行开发]"]
        T8_05["T8-05<br/>fixtures 隐私清理 + H3C basic 样本<br/>[可并行开发]"]
        T8_11["T8-11<br/>采集元数据增强 + CLI 拒绝统一<br/>[可并行开发]"]
    end

    subgraph Wave1["Wave 1：独立批准部署 + P1 核心解析质量底座（强串行主链）"]
        T8_01b["T8-01b<br/>经负责人批准的增量部署同步 + 文档对齐<br/>[独立写操作]"]
        T8_06["T8-06 (B6)<br/>日报与驾驶舱未确认口径统一<br/>[待负责人确认]"]
        T8_12["T8-12<br/>SectionDiag 协议 + 6 Parser 埋点"]
        T8_13["T8-13<br/>7 维质量引擎 + quality.json + 统一 SQLite v3→v4<br/>[需离线回放生产历史]"]
    end

    subgraph Wave2["Wave 2：P2 运维历史辅助洞察 + P3 前端独立打磨"]
        T8_21["T8-21<br/>复用 v4 device_metrics / risk_facts + 趋势与复发"]
        T8_22["T8-22<br/>复用 v4 port_transitions 全量端口历史与错包增长<br/>[需 7 天 LAN-242 数据回放]"]
        T8_23["T8-23<br/>配置域关联 + 故障三态对比 + 同型号对比<br/>[严格非风险辅助洞察]"]
        T8_31["T8-31<br/>4K/超宽屏适配 + 移动端触控 + 6 档视口测试<br/>[可与 Wave 2 并行]"]
        T8_32["T8-32<br/>跨页闭环 + 键盘导航 + 可发现性"]
    end

    subgraph Wave3["Wave 3：P3 终态集成 + 硬件门控"]
        T8_33["T8-33<br/>ETag 304 + 质量与辅助洞察界面融入<br/>[需 24h 长时观察]"]
        LAN198["现有 LAN-198 (Backlog)<br/>专用算力机到位后启用配置级 AI 解读<br/>[硬件门控]"]
    end

    T8_01a --> T8_01b
    T8_01a --> T8_06
    T8_05 --> T8_12
    T8_11 --> T8_12
    T8_02 --> T8_13
    T8_12 --> T8_13
    T8_13 --> T8_21
    T8_21 --> T8_22
    T8_01a -. "只读核验 LAN-242 实跑" .-> T8_22
    T8_21 --> T8_23
    T8_22 --> T8_23
    T8_31 --> T8_32
    T8_13 --> T8_33
    T8_23 --> T8_33
    T8_32 --> T8_33
    T8_23 -. "提供结构化关联上下文" .-> LAN198
```

### 并行 vs 串行边界说明

1. **可安全并行的工作**（文件改动面互斥，支持多 Agent 分 worktree 推进）：
   - **Wave 0 内部**：`T8-02`（`cockpit/index.py` + `recovery/state.py` + `cleanup.py` + `auth/store.py`）、`T8-03`（`deploy/aiom/` + `cockpit/api.py`）、`T8-04`（新脚本与 Runbook）、`T8-05`（`tests/fixtures/`）、`T8-11`（`collect.py` + `cli_reject.py` + `*_basic.py`）几乎零文件冲突，可在负责人推进 `T8-01a`（`LAN-252` 只读证据核查）时并行开发与合入 PR。
   - **Wave 2 跨端并行**：前端体验优化 `T8-31` → `T8-32`（`frontend/src/next/`）与后端运维智能 `T8-21` → `T8-22` → `T8-23`（`src/aion/intelligence/`）完全前后端分离，可高度并行。
2. **必须严格串行的主链**：
   - `T8-01a`（纯只读生产证据核查）→ `T8-01b`（经负责人独立批准的生产增量部署同步与文档对齐）；未取得 `T8-01a` 完整实证前绝不关闭 `LAN-252`/`LAN-240`，也不应覆盖 `aiom` 原始验收现场。
   - `T8-11`（采集元数据）→ `T8-12`（`SectionDiag` 埋点）→ `T8-13`（质量引擎 + 统一 SQLite `v3 → v4` 迁移）→ `T8-21`（指标与复发）→ `T8-22`（端口边表）→ `T8-23`（关联/对比）→ `T8-33`（前后端总集成）。
   - `T8-02`（SQLite 原子重建，保持 `SCHEMA_VERSION = "3"`）必须在 `T8-13` 执行 `v3 → v4` 迁移之前合入，防止反复冲突 `cockpit/index.py`；P2（`T8-21`/`T8-22`）直接复用 `v4` 预声明表，不再触发新迁移。
   - 前端构建产物 `frontend/dist` 同一时刻只能由一个前端任务修改（`T8-31` → `T8-32` → `T8-33` 严格串行），避免 `dist` 合并冲突。

---

## 第五部分：修订记录（2026-12-27 定向审阅修订）

依据独立审阅意见及对 `main`（`b0c9b1d`）源码与 Linear `P-LAN-1` 的复核，对本文作出如下定向修正：

1. **修正 SQLite Schema 版本与统一迁移规划（顶栏、第二部分 §1–§3、`T8-02`、`T8-13`、`T8-21`、`T8-22`、第四部分）**：依据 `src/aion/cockpit/index.py` L29 确认基线 `SCHEMA_VERSION` 已为 `"3"`；明确 P0（`T8-02`）严格保持 `v3` 不变，P1（`T8-13`）与 P2（`T8-21`/`T8-22`）统筹执行唯一一次 `v3 → v4` 迁移（在 `T8-13` 一次性声明 5 张增量表），彻底消除跨阶段重复迁移。
2. **拆分 `T8-01` 为 `T8-01a` 与 `T8-01b` 并收紧 `LAN-252` 未验收门禁（顶栏、第二部分 §1–§3、第三部分、第四部分）**：将纯只读生产证据核查（`T8-01a`，零写操作）与经负责人另行批准的增量部署同步（`T8-01b`）拆分为独立步骤；同步删除任何预设验收通过或建议提前关闭 `LAN-252`/`LAN-240` 的措辞，更新 `T8-06` 与 `T8-22` 依赖指向 `T8-01a`。
3. **补强 `T8-04` 认证加密、密钥管理与解密恢复验证（第二部分 §3、`T8-04`、第四部分）**：明确声明 SHA-256 仅作完整性校验、绝不等同于加密；纳入 Tier 1/Tier 2 资产分级、`AES-256-GCM` + `scrypt`/`PBKDF2 >= 600,000` AEAD 加密（附 `openssl.exe` 备选）、密钥隔离与 DPAPI/离线双备份规则、沙箱真实解密恢复验证（含 `PRAGMA integrity_check`）及统一脚本/文档路径。
4. **对齐双层正交解析状态机与非风险辅助洞察契约（`T8-12`、`T8-13`、`T8-21`、`T8-23`、`T8-33`）**：将 P1 状态校验更新为命令层 × 分节/字段层双层正交状态语义；明确 P2 运维智能仅作为辅助洞察（`insight_type` + `signal_strength: info | attention`），不创建第二套 P0–P3 风险体系，也不占用驾驶舱唯一橙灯（`--lamp`）。
5. **跨五份文档一致性校准（顶栏、里程碑、`T8-32` 前置依赖、Mermaid DAG）**：统一 Linear 进度口径（`P-LAN-1` 98.7%、Phase 7 96.9% / 约 97%）、`T8-32` 串行依赖 `T8-31`（与 Mermaid DAG 对齐）及全套任务编号引用。
