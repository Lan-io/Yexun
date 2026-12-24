# 夜巡品牌规范（LAN-162）

本文件定义驾驶舱改名后的显示名称、标志、色彩与字体。它只管界面上看得见的东西，不改任何内部标识。

- 旧版视觉参考：`docs/designs/mockups/yexun-brand.html`。两份效果图为预览加载了 Google Fonts，正式驾驶舱不得这样做。
- 标志文件：`docs/designs/assets/`。
- 负责人 2026-12-24 改定深色方向（`DESIGN.md`），并选定新标志「点阵月」。驾驶舱已换（`frontend/src/next/parts/Mark.tsx`，LAN-259、LAN-251），登录页（`src/aion/demo/gate_mark.py`）、503 页和简报抬头也已换（LAN-250）。观察期内的旧界面（`/old`、`/wall`）仍用旧标志：`frontend/src/components/YexunMark.tsx` 和 `frontend/public/favicon.svg`，几何见 git 历史（`git show 21080ee:docs/designs/yexun-brand.md`）。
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

一轮用亮度方块拼成的月亮，右上方亮着一盏橙色巡灯。方块和总览的负载点阵是同一种画法，含义是巡检一格一格走过去。负责人于 2026-12-24 从五个方向里选定。

SVG 文件是几何和颜色的唯一来源，代码照抄，不另画，也不在运行时生成。深色底上不加底块。

| 版本 | 文件（`assets/`） | 画布 | 用在哪里 |
| --- | --- | --- | --- |
| 大图 | `yexun-mark-hero.svg` | 320 | 登录和门禁页，显示宽度 320 或 640。带光晕，可以播放点亮动效 |
| 标准版 | `yexun-mark.svg` | 64，13 格 | 深色底，64px 及以上：503 页、完整横版 |
| 小号 | `yexun-mark-small.svg` | 36，9 格 | 深色底，36px：侧边栏、手机顶栏 |
| 图标 | `yexun-mark-16.svg` | 16，实心像素 | 16px 或 32px，放不下格缝的地方 |
| 标签图标 | `favicon.svg` | 16 | 浏览器标签。没有底块，跟随系统深浅换色 |
| 白底 | `yexun-mark-light.svg`、`-light-small`、`-light-16` | 同上 | 白底、打印件、拂晓简报抬头 |
| 单色 | `yexun-mark-mono-black.svg`、`-mono-white` 及 `-small` | 64 / 36 | 只能用一种颜色时。暗面不画 |

尺寸规则：

- 每个尺寸单独画，不能拿大的缩成小的。显示尺寸只用画布的整数倍：16 / 32、36 / 72、64 / 128、320 / 640。
- 标签图标跟随系统深浅。`favicon.svg` 靠文件里的一小段样式切换，不经 nginx 直接启动的驾驶舱（`default-src 'self'`）会把这段样式拦掉，所以驾驶舱不用它，由 `frontend/src/next/lib/tabIcon.ts` 在 `yexun-mark-16.svg` 和 `yexun-mark-light-16.svg` 之间换。
- 元素的左上角要落在整数像素上。60px 宽的侧边栏里，36px 的标志左边距是 12px。
- 最小 16px。16px 到 35px 之间用图标版的 16 或 32，不用小号去缩。
- 四周留白不少于标志宽度的八分之一；侧边栏和标签页里由容器留白。

灯的位置：灯心在月亮外框的左起约四分之三、上起约四分之一处，任何尺寸都不挪。因为要对齐格子，各版实际值如下。灯越小画得相对越大，大图靠光晕补足。

| 版本 | 灯心（横，纵） | 灯的边长占月亮宽度 |
| --- | --- | --- |
| 大图 | 76.3%，23.7% | 5% 加光晕 |
| 标准版 | 77%，23% | 14% |
| 小号 | 78%，22% | 20% |
| 图标 | 75%，25% | 25% |

颜色：深色底用月白 `#F4F4F3`、巡灯橙 `#FF6A2B`，过渡格和暗面是月白按比例压到底色 `#0B0B0B` 上的实色。白底用 `#15171B`、`#E4551B`，暗面只留很浅的灰。底色和 `#0B0B0B` 差得多时改用单色版。标志里的橙是固定的，不表示昨夜有没有故障。

### 点亮动效

只用在登录和门禁页的大图，进页面放一次，不循环。

| 时间 | 发生什么 |
| --- | --- |
| 0 毫秒 | 只有很暗的整轮格子 |
| 120 到 1966 毫秒 | 月牙分 24 组，从上尖沿左侧、底部亮到右尖。每组晚 62 毫秒开始，各用 420 毫秒，曲线 `cubic-bezier(.2,.7,.3,1)` |
| 1700 到 2400 毫秒 | 灯、光晕和灯旁被照暖的格子一起亮，700 毫秒，`ease-out` |

- 只改透明度，不移动、不缩放、不闪。
- 样式在 `yexun-mark-hero.css`，要和大图的 SVG 一起内联进页面（用 `<img>` 引用时外部样式进不去，只会显示静止图）。分组靠 class `yx-s0` 到 `yx-s23` 和 `yx-lamp`，没有行内 `style`，不需要放宽 CSP，也不需要脚本。
- 静止图就是完成态。系统设为减少动态，或页面关掉动效（根元素带 `still`）时，直接显示完成态。
- 同一页放两枚大图时，渐变 id 要改成不同的。

### 拂晓简报子标志

同一种格子拼成半个太阳，下面一条橙色地平线，再下面是渐暗的倒影。只用在日报相关的位置，不代替主标志。

| 文件（`assets/`） | 用在哪里 |
| --- | --- |
| `fuxiao-mark-16.svg`、`fuxiao-mark-light-16.svg` | 按钮和菜单里的图标。白色按钮上用 light |
| `fuxiao-mark-small.svg`、`fuxiao-mark-light-small.svg` | 36px，简报标题前 |
| `fuxiao-mark.svg`、`fuxiao-mark-light.svg` | 64px 及以上 |
| `fuxiao-mark-mono-black.svg` | 只印一种颜色时 |

尺寸和对齐规则同主标志。主标志和子标志同时出现时，主标志在前且不小于子标志。

### 字标与横版

「夜巡」用 Noto Sans SC 500 转成的路径（SIL OFL 1.1），和界面中文同一种字，不依赖字体加载。

| 文件（`assets/`） | 画布 | 用在哪里 |
| --- | --- | --- |
| `yexun-lockup.svg`、`-light`、`-mono-black` | 349×64 | 标志、「夜巡」、竖线、两行小字。宽度够 349px 时用，如简报抬头 |
| `yexun-lockup-short.svg`、`-light` | 113×36 | 标志加「夜巡」。放不下完整横版时用 |
| `yexun-wordmark.svg`、`-light` | 134×64 | 只有「夜巡」，登录页大图下面 |

### 不能这样用

- 不加底块、圆角框、描边、阴影，不旋转、不拉伸、不镜像。
- 不挪灯，不给灯换色，不用灯的亮灭表示设备状态。
- 不用大图做小图标，不在大图以外加光晕。
- 不把月牙单独拿出来用，月牙和灯总在一起。
- 不加常驻的闪烁、扫光或循环动画。

## 色彩命名

数值以 `frontend/src/next/styles/base.css` 为准。品牌名只是给 token 起的别名，方便设计沟通：

| 品牌名 | 色值 | 用途 |
| --- | --- | --- |
| 夜幕 | `--bg` `#0B0B0B` | 页面的底、导航；登录页的夜空另用 `#0E1116` |
| 夜幕面 | `--panel-1` `#1B1B1B` 到 `--panel-2` `#141414` | 面板 |
| 月白 | `--ink` `#F4F4F3` | 主文字；标志也用它 |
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
| 字标 | Noto Sans SC 500 | SIL OFL。只以 SVG 路径出现 |
| 大数字 | Hedvig Letters Serif | SIL OFL |
| 界面里的拉丁字母和小号数字 | Host Grotesk | SIL OFL，可变字重，表格数字用 `tabular-nums` |
| 地址、命令 | IBM Plex Mono 400 / 500 | SIL OFL，Latin 子集 |
| 中文 | 苹方，没有时用 Noto Sans SC | SIL OFL，按 unicode-range 切片打包，浏览器只取用到的几片 |

替换 LAN-162 草稿里的 Atkinson Hyperlegible 与 B612 Mono。字体文件放 `frontend/src/assets/fonts/`，附 LICENSE 文本；子集化方式沿用仓库已有的 `frontend/tools/subset_display_font.py` 思路，不新增运行时依赖。
