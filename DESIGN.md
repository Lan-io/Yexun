# Design System: 夜巡 cockpit v2

This file is the source for how the cockpit looks and why. The values live in
`frontend/src/styles/theme.css`; `frontend/tests/palette.test.mjs` guards their contrast.
Brand rules: `docs/designs/yexun-brand.md`. Presentation mode: `docs/designs/yexun-wall.md`.
Sign-in and gate pages: `docs/designs/yexun-login.md`. It replaces the dark-only "Calibrated
Obsidian" system of LAN-162; the reasons for that one are in git history.

## Idea

The patrol walks a town at night. Every page opens on that town, drawn from the night's data, and
the list below it is a duty log: one line per problem, one stroke per night.

- **Colour means a problem.** The frame, the selection, links and healthy devices are ink and grey.
  Red and amber appear only where the report found something. The only orange is the patrol light:
  in the logo, and as the lamp in a header scene.
- **The drawing is the data.** One storey is one device, one moon is the healthy share of one night,
  one stroke is one night with a problem. What carries no data must not look like data: the hills
  are the same every night, and a lit window may be brighter or have its blind down, but all windows
  of a healthy storey are lit.
- **No sentence on top.** A page starts with its drawing, not with a headline that sums it up. The
  sentence exists as visually hidden `<h1>` text for screen readers.
- **Unknown is not healthy.** Not collected is a dark storey, not judged is an unlit one, a missing
  reading is `—`. A night without a report shows no severity and no 正常 anywhere (未判定 instead).

## Colour

Two themes, 月白 (light) and 黛蓝 (dark). The system setting decides; 更多 → 明暗 overrides it.
Both dark blocks in `theme.css` must stay equal, and the test checks that.

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--bg` | `#e6ecf1` | `#1b2433` | Page and top bar |
| `--panel` / `--panel-2` | `#f7f9fb` / `#edf2f6` | `#253044` / `#2e3a50` | Side panel, menus / rows under the pointer |
| `--ink` / `--ink-2` / `--ink-3` | `#17212e` / `#435160` / `#5b6978` | `#e9eef4` / `#b6c1cf` / `#96a4b7` | Text; all pass AA on the surfaces they are used on |
| `--ink-4` | `#96a4b2` | `#617189` | Disabled and drawn marks, never text that has to be read |
| `--line` / `--line-2` / `--line-strong` | ink at 10 / 20 / 42 % | light at 9 / 18 / 40 % | Rules, controls |
| `--p0` | `#8c0a1f` | `#ff6a75` | P0. Its tag is the only filled one |
| `--p1` / `--p1-t` | `#c2182b` / `#b01526` | `#dd4048` / `#ff8a86` | P1 as a mark / as text |
| `--p2` / `--p2-t` | `#b57a00` / `#855900` | `#bb8c1a` / `#e0b34a` | P2 as a mark / as text |
| `--p3` / `--p3-t` | `#7d8d9d` / `#435160` | `#7486a0` / `#b6c1cf` | P3, neutral on purpose: it does not lower the healthy rate |

The header scene, `/wall` and the sign-in pages are night in both themes: sky `#0f1725`, `#1a263b`
and `#2c3d5a` at the horizon, hills `#243450` and `#1b2840`, ground `#0e1420`, unlit windows
`#263349`, lit windows around `#c3bb9f` and `#efe3bd`. The sign-in pages also have a dawn and a day sky.

Held, resolved and unconfirmed rows are neutral, and so is anything old. Age is a number of
nights, never a stronger colour.

## Type

- Interface and body: the system's Chinese sans (`PingFang SC`, `Microsoft YaHei UI`). Nothing bundled.
- `Yexun Mono` (a renamed IBM Plex Mono subset, bundled): hostnames, addresses, ports and commands only.
- The wordmark is an SVG path. There is no serif font in the bundle.
- Six sizes: 12, 13, 14, 17, 21 and 30 px. Numbers use `tabular-nums`.
- Hostnames show their shared start in grey and their own end in bold, because the end tells devices apart.

## Layout

- A top bar with five places (今日, 设备, 历史, 配置, 采集), the date, 查找, 问答, 导出 and one menu.
  Under 900 px the five places move to the bottom of the screen.
- A page is a wide column and a side panel. The panel shows the night until something is picked,
  then the picked item. On narrow screens it is a sheet.
- `Sky` is the header scene, with `Town`, `NightStrip`, `Facade` or the moon in it. Clicking a storey,
  a moon or a window does what clicking its row does.
- `Town` scales by distance: a few devices are seen from close by, hundreds from far away. It was
  checked with 22 and 240 devices. Names appear on hover or focus.
- Scenes share one light: walls get darker towards the ground, one thin edge catches the moon, the sky
  glows around it by the healthy share, and windows reflect on the wet ground. The horizon is at
  146 px, 190 px from 1800 px width; buildings use the height they get.
- Text, rules and figures of a page start and end on the same two lines. The tint of a hovered or
  selected row reaches 12 px past them.
- On phones a wide table becomes entries of two or three lines. No table scrolls sideways at any width.
- Lists render their first 20 to 60 rows and grow on request (`useMore`).
- Corners are 2–4 px. Panels are solid. Only menus, dialogs and sheets have a shadow. No glass, no
  backdrop blur, no gradient outside the night scenes.

## Words

- Plain Chinese, short. No English captions, no numbered sections, no chains of `·`.
- A label says what the thing is: 没采到, 分不出新旧, 没采到，不知道好了没有.
- Say what is missing and what to do next, never only 无数据.
- Model text is always headed 「AI 解读 · 仅供参考」, plain text, and separate from the report's text.

## Motion

Motion runs once, when a page opens or something is picked: the lamp walks down the street and the
windows light up as it passes. Only the lamp in 问答 keeps moving, while the model writes. `prefers-reduced-motion: reduce` stops all of it.

## Do

- Bundle every font, mark and style into `frontend/dist/` with `assetsInlineLimit: 0`, under `default-src 'self'`.
- Pair every colour with a word or a shape: `P0`–`P3`, a hollow mark, a gap. Keep forced colours working.
- Give every drawing a text equivalent, and keep it usable with the arrow keys.
- Test a new view with no data, with a night without a report, with 22 devices and with 240.

## Don't

- Don't grade risks or compute deductions in the browser. Severity, score and healthy rate come from the report.
- Don't use a severity colour for a theme, a selection, a chart line or a decoration.
- Don't draw something for its own sake: stars, radar, dials, icons beside every label.
- Don't put a page into `100dvh` with hidden overflow. `/wall` is the only exception.
- Don't use bitmaps or `will-change: transform` on the `/wall` stage; it blurs on 4K.
