# 夜巡品牌规范（LAN-162）

本文件定义驾驶舱改名后的显示名称、标志、色彩与字体。它只管界面上看得见的东西，不改任何内部标识。

- 旧版视觉参考：`docs/designs/mockups/yexun-brand.html`。两份效果图为预览加载了 Google Fonts，正式驾驶舱不得这样做。
- 标志文件：`docs/designs/assets/`。
- 负责人 2026-12-24 改定深色方向（`DESIGN.md`），并选定新标志「点阵月」：亮度方格拼成的月亮，其中一格是橙灯。定稿入库时整节更新「标志」；在那之前界面用下面 2026-12-23 的几何，深色底上不垫底块。线上代码还是更早的版本，落地前以 `frontend/src/components/YexunMark.tsx` 和 `src/aion/demo/gate.py` 为准；旧几何见 git 历史（`git show 21080ee:docs/designs/yexun-brand.md`）。
- 色值和字体的单一来源是 `frontend/src/next/styles/base.css`；本文件给出命名和用法。

## 命名

| 名称 | 用途 | 规则 |
| --- | --- | --- |
| 夜巡 | 平台名称 | 界面、大屏、PPT、预告片的主名称。单独出现时只用这两个字 |
| 夜巡 · 网络巡检驾驶舱 | 完整名称 | 首次出现、门禁页、PPT 封面使用，说明白天也能查询 |
| 拂晓简报 | 每日报告名称 | 04:00 生成的日报。界面里的"日报"入口、报告页眉与 HTML 标题使用 |
| NIGHTWATCH | 英文辅助名 | 只作小字标注（全大写、加宽字距），不单独作标题，不翻译"拂晓简报" |

日批时间以 `PROGRESS.md` 与 `docs/ops-windows-*-schedule.md` 为准：02:30 基础巡检、03:30 深度巡检、04:00 日报、04:15 登记表与驾驶舱索引。

### 不改的内部标识

`src/aion/`、`AION_DATA_ROOT`、Cookie `aion_gate`、`AION-web-*` 与 `AI-OM-*` 计划任务、`aion-cockpit.service`、`reports/YYYY-MM-DD/` 下的文件名（`analysis.json`、`daily_inspection.html`、`registration.xlsx`）。

## 标志

### 夜巡

一弯月牙加一盏橙色巡灯。月牙朝右上方开口，巡灯圆心落在月牙外轮廓所在的圆上，位于缺口方向，表示巡检沿轨道补齐这一圈。明暗只来自这盏灯：月牙内侧受光偏暖，外侧背光偏冷；灯芯最亮，边缘变深。

都用 64 单位网格，留白已含在内。文件是几何和渐变的唯一来源，代码照抄，不另画。

| 版本 | 文件（`assets/`） | 用在哪里 |
| --- | --- | --- |
| 大图 | `yexun-mark-hero.svg` | 只用于登录和门禁页，显示尺寸 160px 及以上。另有隐约的月亮暗面、内缘亮线和灯的光晕 |
| 标准版 | `yexun-mark.svg` | 深色底，40px 及以上：503 页 |
| 小号 | `yexun-mark-small.svg` | 深色底，40px 以下：导航、手机页眉。月牙更厚、灯更大 |
| 浅底标准版 / 小号 | `yexun-mark-light.svg`、`yexun-mark-light-small.svg` | 白底、打印件、拂晓简报抬头。纯色，月牙 `#15171B`、巡灯 `#E4551B` |
| 标签图标 | `favicon.svg` | 浏览器标签。纯色小号，带 `#0E1116` 圆角底（`rx=14`） |

标准版轮廓：

```svg
<path d="M22.78 4.82A27.89 27.89 0 1 0 55.63 45.83A0.89 0.89 0 0 0 54.40 44.61A24.72 24.72 0 0 1 23.70 6.29A0.89 0.89 0 0 0 22.78 4.82Z"/>
<circle cx="53.66" cy="13.74" r="6.34"/>
```

小号轮廓：

```svg
<path d="M26.12 4.93A27.28 27.28 0 1 0 56.29 42.59A1.12 1.12 0 0 0 54.62 41.23A22.07 22.07 0 0 1 27.08 6.85A1.12 1.12 0 0 0 26.12 4.93Z"/>
<circle cx="52.56" cy="14.66" r="7.44"/>
```

- 同一页面放多枚带渐变的标志时，每枚的渐变 id 必须不同，否则隐藏其中一枚会让另一枚失色。
- 光晕在大图文件里是 class 为 `lampg` 的圆，登录页只对它做明暗动画；系统设为减少动态时静止。
- LAN-171 的巡轨细线只用在登录和门禁页的大图上，四个时相也只用在这两页（见 `docs/cockpit-content.md`「登录」）。

### 拂晓简报子标志

同一半径体系：半圆太阳坐在地平线上，地平线用巡灯橙。只用在日报相关位置。

```svg
<path d="M14 41A18 18 0 0 1 50 41Z" fill="#f2f1ec"/>
<rect x="6" y="44" width="52" height="4" rx="2" fill="#ff6a2b"/>
<path d="M18 53H46M25 59H39" stroke="#92918a" stroke-width="2.5" stroke-linecap="round"/>
```

### 字标

"夜巡""拂晓简报"用粗宋（Noto Serif SC 900，字距 0.14em）。驾驶舱离线运行，字标在代码里必须是 SVG 路径，不依赖字体加载。横版组合：标志 + 字标 + 竖线 + "网络巡检驾驶舱 / NIGHTWATCH" 两行小字；标志与字标间距等于巡灯直径的 2 倍。

## 色彩命名

数值以 `frontend/src/next/styles/base.css` 为准。品牌名只是给 token 起的别名，方便设计沟通：

| 品牌名 | 色值 | 用途 |
| --- | --- | --- |
| 夜幕 | `--bg` `#0B0B0B` | 页面的底、导航；登录页的夜空另用 `#0E1116` |
| 夜幕面 | `--panel-1` `#1B1B1B` 到 `--panel-2` `#141414` | 面板 |
| 月白 | `--ink` `#F4F4F3` | 主文字；标志用 `#F2F1EC` |
| 雾灰 | `--ink-3` | 说明文字 |
| 巡灯 | `--lamp` `#FF6A2B` | 标志里的灯，和昨夜要处理的事 |
| 晓光 | `dawn` `#F6C28B` | 只用于拂晓简报与展示模式最后一屏，不进工作台日常界面 |

规则：

- 巡灯橙不做装饰色，不用于按钮、链接和选中态。
- P0–P3 的语义以 `docs/reporting.md` 为准，不新造等级。
- 工作台默认深色，可切浅色；登录页的夜空始终深色。

## 字体

| 角色 | 字体 | 说明 |
| --- | --- | --- |
| 字标 | Noto Serif SC 900 | SIL OFL。只以 SVG 路径出现，不再为大标题打包宋体子集 |
| 大数字 | Hedvig Letters Serif | SIL OFL |
| 界面里的拉丁字母和小号数字 | Host Grotesk | SIL OFL，可变字重，表格数字用 `tabular-nums` |
| 地址、命令 | IBM Plex Mono 400 / 500 | SIL OFL，Latin 子集 |
| 中文 | 苹方，没有时用 Noto Sans SC | SIL OFL，按 unicode-range 切片打包，浏览器只取用到的几片 |

替换 LAN-162 草稿里的 Atkinson Hyperlegible 与 B612 Mono。字体文件放 `frontend/src/assets/fonts/`，附 LICENSE 文本；子集化方式沿用仓库已有的 `frontend/tools/subset_display_font.py` 思路，不新增运行时依赖。

## 用法

- 标志四周留白不少于巡灯直径的 2 倍；最小 16px（小号）；横版组合最小宽度 160px。
- 不要旋转月牙、不要给巡灯换色、不要拉伸变形，不要在文件以外再加渐变、阴影或发光。光晕只在登录和门禁页的大图上出现。
