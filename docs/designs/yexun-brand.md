# 夜巡品牌规范（LAN-162）

本文件定义驾驶舱改名后的显示名称、标志、色彩与字体。它只管界面上看得见的东西，不改任何内部标识。

- 视觉参考：`docs/designs/mockups/yexun-brand.html`（LAN-162 当时的样稿，标志仍有效，配色与字体已被 v2 取代；页面为预览加载了 Google Fonts，正式驾驶舱不得这样做）。
- 标志文件：`docs/designs/assets/`。
- 色板的单一来源是根目录 `DESIGN.md`。

## 命名

| 名称 | 用途 | 规则 |
| --- | --- | --- |
| 夜巡 | 平台名称 | 界面、大屏、PPT、预告片的主名称。单独出现时只用这两个字 |
| 夜巡 · 网络巡检驾驶舱 | 完整名称 | 首次出现、门禁页、PPT 封面使用，说明白天也能查询 |
| 拂晓简报 | 每日报告名称 | 04:00 生成的日报。界面里的"日报"入口、报告页眉与 HTML 标题使用 |

日批时间以 `PROGRESS.md` 与 `docs/ops-windows-*-schedule.md` 为准：02:30 基础巡检、03:30 深度巡检、04:00 日报、04:15 登记表与驾驶舱索引。

### 不改的内部标识

`src/aion/`、`AION_DATA_ROOT`、Cookie `aion_gate`、`AION-web-*` 与 `AI-OM-*` 计划任务、`aion-cockpit.service`、`reports/YYYY-MM-DD/` 下的文件名（`analysis.json`、`daily_inspection.html`、`registration.xlsx`）。

## 标志

### 夜巡

一弯月牙加一盏橙色巡灯。巡灯圆心落在月牙外轮廓所在的圆上，位于缺口方向，表示巡检沿轨道补齐这一圈。

64 单位网格，标准版（40px 及以上）：

```svg
<path d="M26.65 10.66A22 22 0 1 0 51.66 41.88A20 20 0 1 1 26.65 10.66Z" fill="#f2f1ec"/>
<circle cx="49.17" cy="18.25" r="4" fill="#ff6a2b"/>
```

- 外轮廓 C1：圆心 (32,32)，半径 22。
- 切口 C2：圆心沿 −38.7° 偏移 9，即 (39.02,26.37)，半径 20；月牙最厚处 11。
- 巡灯：半径 4，圆心 (49.17,18.25)，在 C1 上。

小号（40px 以下，含 favicon）：月牙加厚到约 17，巡灯放大到 5.5，避免尖角在小尺寸下糊掉。

```svg
<path d="M30.62 10.04A22 22 0 1 0 53.13 38.14A18 18 0 0 1 30.62 10.04Z" fill="#f2f1ec"/>
<circle cx="49.18" cy="18.26" r="5.5" fill="#ff6a2b"/>
```

favicon 带 `#08090c` 圆角底（`rx=14`），保证浏览器浅色标签栏上也可见，见 `assets/favicon.svg`。

### 503 页的大标志（LAN-171）

LAN-171 给门禁页画过一个带巡轨和光晕的大标志（`assets/yexun-mark-hero.svg`）。v2 的登录页和门禁页改用标准版标志，
大标志只剩 aiom 的 503 提示页（`deploy/aiom/nginx-aion-aiom.conf`）还在用，下次改 nginx 配置时一并换掉。

### 拂晓简报子标志

同一半径体系：半圆太阳坐在地平线上，地平线用巡灯橙。只用在日报相关位置。

```svg
<path d="M14 41A18 18 0 0 1 50 41Z" fill="#f2f1ec"/>
<rect x="6" y="44" width="52" height="4" rx="2" fill="#ff6a2b"/>
<path d="M18 53H46M25 59H39" stroke="#92918a" stroke-width="2.5" stroke-linecap="round"/>
```

### 字标

"夜巡""拂晓简报"用粗宋（Noto Serif SC 900，字距 0.14em）。驾驶舱离线运行，字标在代码里必须是 SVG 路径，不依赖字体加载。横版组合：标志 + 字标；标志与字标间距等于巡灯直径的 2 倍。界面里不放英文名（2026-12-22 起）。

## 色彩

数值和用法只写在根目录 `DESIGN.md`。品牌上只有两条：

- 橙色 `#ff6a2b` 只属于巡灯：标志里的那一点，和页首画面里走动的那盏灯。它不是强调色，也不表示 P1。
- 标志的月牙跟随文字颜色，亮暗两套主题都用同一个图形。`assets/` 里的 `*-light.svg`（月牙 `#15161a`、巡灯 `#d24c16`）
  给打印件与浅色 PPT 用。

## 字体

| 角色 | 字体 | 说明 |
| --- | --- | --- |
| 字标 | Noto Serif SC 900 的字形，转成 SVG 路径 | 全站唯一的宋体，不打包字体文件 |
| 主机名、地址、端口、命令 | Yexun Mono 400 / 500 | IBM Plex Mono 的 Latin 子集，更名后随包分发，SIL OFL |
| 其它文字 | 系统黑体 | `"PingFang SC","Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif`，不打包 |

字体文件与许可在 `frontend/src/assets/fonts/`，子集由 `frontend/tools/build_yexun_fonts.py` 生成。

## 用法

- 标志四周留白不少于巡灯直径的 2 倍；最小 16px（小号）；横版组合最小宽度 160px。
- 大屏（1920×1080 画布）页眉：标志 44–48px，字标 28–32px，页眉高度不超过 96px。
- 不要旋转月牙、不要加渐变或发光、不要给巡灯换色、不要拉伸变形。
