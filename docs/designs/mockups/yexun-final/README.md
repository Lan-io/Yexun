# 合并稿成图

由 `../yexun-final.html` 导出，2 倍分辨率，数据全部虚构。页面内容和各种状态仍以这些图为参考，规则见 `docs/cockpit-content.md`；配色和版式已被 2026-12-24 的深色方向取代，见根目录 `DESIGN.md`。

| 页面 | 图片（`.webp`） |
| --- | --- |
| 总览 | `overview`、`overview-full`（整页）、`overview-drawer`（抽屉）、`overview-search`（按厂商查找）、`overview-dark`（深色） |
| 总览的状态 | `overview-calm`（无待处理）、`overview-p0`（P0，且一台设备超过 3 条风险）、`overview-hold-partial`（两条风险里只挂起一条，抽屉打开）、`overview-hold-expired`（挂起到期）、`overview-noreport`（简报没生成）、`overview-running`（日批跑到一半）、`overview-past`（翻看历史） |
| AI 解读的状态 | `overview-ai-wait`（还没跑）、`overview-ai-running`（运行中）、`overview-ai-skipped`（模型机离线）、`overview-ai-failed`（失败）、`overview-ai-long`（最长文字） |
| 账号角色 | `overview-viewer`（只读账号）、`overview-demo`（云端演示）、`history-viewer`（只读账号的历史页） |
| 窗口宽度 | `overview-1366`、`overview-1280`、`overview-1100`、`risks-1100` |
| 设备 | `device`（默认展开状态）、`device-open`（六节全部展开）、`device-chassis`（机框）、`device-failed`（采集失败）、`device-alarm-unknown`（告警未评估）、`device-dark` |
| 风险 | `risks`、`risks-change`（较前日变化）、`risks-alarms`（告警原文）、`risks-parse`（解析提示） |
| 历史、备份 | `history`（30 夜）、`history-90`（90 夜）、`backups`、`backups-diff`（逐行对比） |
| 采集 | `collect`、`collect-running`、`collect-failed`、`collect-timeout`、`collect-notrun`、`collect-past`（翻看历史） |
| 挂起 | `holds`、`hold-dialog`（填写）、`hold-edit`（修改） |
| 问答 | `ask`、`ask-offline`（模型机离线）、`ask-closed`（未开通） |
| 账号 | `accounts`、`accounts-edit`、`accounts-new`、`audit`（审计） |
| 架构 | `arch` |
| 登录 | `login`、`login-error`、`login-totp`（双因素）、`login-password`（首次改密） |
| 手机 | `phone-` 开头的 16 张：总览、抽屉、更多、查找、风险列表、风险详情、设备、历史、采集、备份、挂起、问答、架构、账号、深色、登录 |
