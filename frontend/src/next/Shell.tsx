import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, Outlet, useLocation } from "react-router";
import { api, useBehind } from "../api/client";
import { batchNotice } from "./lib/batch";
import { clockText, neighbours, monthDay } from "./lib/dates";
import { demoData, HOME, identity, MAIN, OTHER, sectionOf, visible, type Section, type SectionKey } from "./lib/sections";
import { riskBook } from "./lib/risks";
import { readTheme, saveTheme, type Theme } from "./lib/theme";
import { DayPicker } from "./parts/DayPicker";
import { Finder } from "./parts/Finder";
import { Guard } from "./parts/Guard";
import { Icon } from "./parts/Icon";
import { DawnMark, Mark } from "./parts/Mark";
import { Empty, Loading, Missing } from "./parts/Notes";
import { useDismiss } from "./parts/useDismiss";
import { useScrollPlace } from "./parts/useScrollPlace";
import { shortcutBlocked, shortcutState } from "./lib/keys";
import { useNext } from "./state";

/** On a phone these four sit in the bottom bar; the rest is under 更多. */
const BAR: SectionKey[] = ["overview", "risks", "collect", "backups"];

function useMedia(query: string): boolean {
  const [on, setOn] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const hear = () => setOn(media.matches);
    hear();
    media.addEventListener("change", hear);
    return () => media.removeEventListener("change", hear);
  }, [query]);
  return on;
}

/** A narrow bar of icons, the bar of the night on top, and the page. */
export function Shell() {
  const { access, date, days, daysState, fleet, setDate } = useNext();
  const { pathname } = useLocation();
  const current = sectionOf(pathname);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const toggleTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    saveTheme(next);
    setTheme(next);
  };
  const other = visible(OTHER, access.admin);
  const name = [...MAIN, ...OTHER].find((section) => section.key === current)?.name;
  const room = useMedia("(min-width: 1024px)");
  const [preferNames, setPreferNames] = useState<boolean | null>(null);
  const named = preferNames ?? room;

  // Several device pages may be open side by side: each tab says which device it is.
  const deviceId = /^\/device\/([^/]+)/.exec(pathname.slice(HOME.length))?.[1];
  const title = deviceId ? fleet.data?.devices.find((card) => card.device_id === deviceId)?.hostname || deviceId : name;
  useEffect(() => {
    document.title = title ? `${title} - 夜巡` : "夜巡";
  }, [title]);

  useScrollPlace();

  // [ and ] step through the nights, as in the current cockpit.
  const { older, newer } = useMemo(() => neighbours(days, date ?? ""), [days, date]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (shortcutBlocked(shortcutState(event))) return;
      const to = event.key === "[" ? older : event.key === "]" ? newer : null;
      if (to) setDate(to);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [older, newer, setDate]);

  // The overview draws its own panels on the ground and says itself how the batch went.
  const home = current === "overview" && pathname.replace(/\/+$/, "") === HOME;
  // So do the device and the architecture, and that is the same on every night.
  const arch = current === "arch";
  const device = current === "overview" && !home;
  const board = home || arch || device || current === "risks" || ["holds", "history", "collect", "backups", "ask", "accounts"].includes(current ?? "");
  const personal = <Personal theme={theme} onTheme={toggleTheme} />;
  return (
    <div className="app" data-rail={named ? "named" : "icons"}>
      <a className="skip" href="#sheet">
        跳到正文
      </a>
      <aside className="rail" data-named={named || undefined}>
        <Brand />
        <nav className="menu" aria-label="主导航">
          {MAIN.map((section) => (
            <Entry key={section.key} section={section} current={current} tip={!named} />
          ))}
        </nav>
        <nav className="menu" aria-label="其他">
          {other.map((section) => (
            <Entry key={section.key} section={section} current={current} tip={!named} />
          ))}
        </nav>
        <div className="rail-foot">
          <button type="button" className="rail-fold" aria-pressed={named} aria-label={named ? "收起导航文字" : "显示导航文字"} onClick={() => setPreferNames(!named)}>
            {named ? "收起" : "文字"}
          </button>
          <Help named={named} />
          <Account>{personal}</Account>
        </div>
      </aside>
      <div className="stage">
        <TopBar name={name} home={device} />
        <main className={board ? "board-page" : "sheet pane"} id="sheet" tabIndex={-1}>
          <Stale />
          {current !== "collect" && !home && <Batch />}
          <Guard at={`${pathname}?${date}`}>
            {date || arch ? (
              <Outlet />
            ) : daysState.error ? (
              <Missing what="巡检日期" error={daysState.error} onRetry={daysState.retry} />
            ) : daysState.loading || days.length > 0 ? (
              <Loading what="巡检日期" />
            ) : (
              <Empty>还没有巡检简报。</Empty>
            )}
          </Guard>
        </main>
      </div>
      <nav className="tabbar" aria-label="底部导航">
        {MAIN.filter((section) => BAR.includes(section.key)).map((section) => (
          <Entry key={section.key} section={section} current={current} />
        ))}
        <More active={current !== null && !BAR.includes(current)}>
          {[...MAIN.filter((section) => !BAR.includes(section.key)), ...other].map((section) => (
            <Entry key={section.key} section={section} current={current} />
          ))}
          <hr />
          <Help menu />
          {personal}
        </More>
      </nav>
    </div>
  );
}

function Brand() {
  const { link } = useNext();
  return (
    <Link className="brand" to={link(HOME)} aria-label="夜巡，回到总览">
      <Mark />
    </Link>
  );
}

/** The legend and the shortcut sheet. In the rail, and again under 更多 on a phone. Not another page. */
function Help({ menu = false, named = false }: { menu?: boolean; named?: boolean }) {
  const { pathname } = useLocation();
  const box = useRef<HTMLDetailsElement>(null);
  // The words stay out of the document until the sheet is open. Firefox and Edge
  // otherwise fetch their font files on the first page, past the shared request limit.
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (box.current?.open) box.current.open = false;
    setOpen(false);
  }, [pathname]);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const node = box.current;
      if (!node || !node.open) return;
      event.preventDefault();
      event.stopPropagation();
      node.open = false;
      node.removeAttribute("data-popup");
      setOpen(false);
      node.querySelector("summary")?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  return (
    <details
      className={menu ? "menu-help" : "rail-help"}
      ref={box}
      onToggle={(event) => {
        const node = event.currentTarget;
        setOpen(node.open);
        if (node.open) node.setAttribute("data-popup", "");
        else node.removeAttribute("data-popup");
      }}
    >
      <summary>{menu || named ? "图例与快捷键" : "说明"}</summary>
      {open && (
        <div className={menu ? "menu-sheet" : "rail-sheet"}>
          <h2>图例</h2>
          <ul aria-label="图例">
            <li>橙灯只表示昨夜待处理。</li>
            <li>斜线表示已挂起。等级仍是 P0–P3。</li>
          </ul>
          <h2>快捷键</h2>
          <ul aria-label="快捷键">
            <li>
              <kbd>[</kbd> <kbd>]</kbd> 上一夜、下一夜
            </li>
            <li>总览矩阵：方向键、Home、End。Enter 先选中，再按一次打开设备。</li>
            <li>历史图表：方向键选择日期，Enter 打开这一夜。</li>
            <li>
              历史列表：<kbd>j</kbd> <kbd>k</kbd> 上下移动，Enter 打开。
            </li>
          </ul>
        </div>
      )}
    </details>
  );
}

/** ``tip``: only the icon shows, the name stands beside it on hover and focus. */
function Entry({ section, current, tip = false }: { section: Section; current: SectionKey | null; tip?: boolean }) {
  const { fleet, link } = useNext();
  // Every risk row of the night, P3 and held ones included. No report, or not read: no number.
  const total = useMemo(
    () => (section.key === "risks" && fleet.data?.analysis ? riskBook(fleet.data).total : undefined),
    [section.key, fleet.data],
  );
  const name = total === undefined ? section.name : `${section.name} ${total} 条`;
  return (
    <Link
      to={link(section.path)}
      aria-current={section.key === current ? "page" : undefined}
      aria-label={tip ? name : undefined}
      data-tip={tip ? name : undefined}
    >
      <Icon name={section.key} />
      {!tip && section.name}
    </Link>
  );
}

/** Own password, second factor, theme and sign-out. The first two are pages of the sign-in service. */
function Personal({ theme, onTheme }: { theme: Theme; onTheme: () => void }) {
  const { access, gateMode } = useNext();
  const gate = `${import.meta.env.BASE_URL}_gate/`;
  return (
    <>
      {access.me && (
        <>
          <a href={`${gate}password`}>改密码</a>
          <a href={`${gate}totp-setup`}>双因素</a>
        </>
      )}
      <button type="button" onClick={onTheme}>
        {theme === "dark" ? "浅色" : "深色"}
      </button>
      {gateMode !== "" && (
        <form method="post" action={`${gate}logout`}>
          <button type="submit">退出</button>
        </form>
      )}
    </>
  );
}

/** Closes on Esc, on a press outside and when another page opens. */
function usePopup() {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, box, button);
  const { pathname } = useLocation();
  useEffect(close, [pathname, close]);
  return { open, toggle: () => setOpen((was) => !was), box, button };
}

function Account({ children }: { children: ReactNode }) {
  const { access, gateMode, dataset, signIn } = useNext();
  const { open, toggle, box, button } = usePopup();
  const who = identity(access, gateMode, dataset, signIn);
  return (
    <div className="account" ref={box}>
      <button type="button" ref={button} aria-expanded={open} aria-label={`${who.name}，${who.role}`} data-tip={open ? undefined : who.name} onClick={toggle}>
        {[...who.name][0]}
      </button>
      {open && (
        <div className="night-pop">
          <p>
            {who.name}
            <small>{who.role}</small>
          </p>
          {children}
        </div>
      )}
    </div>
  );
}

function More({ active, children }: { active: boolean; children: ReactNode }) {
  const { open, toggle, box, button } = usePopup();
  return (
    <div className="more" ref={box}>
      <button type="button" ref={button} aria-expanded={open} data-active={active || undefined} onClick={toggle}>
        <Icon name="more" />
        更多
      </button>
      {open && <div className="night-pop">{children}</div>}
    </div>
  );
}

/** The refresh of this open page fails: how old its figures are. Gone by itself once one works again. */
function Stale() {
  const since = useBehind();
  return (
    <p className="stale" role="status">
      {since !== null && `刷新没有成功，数字停在 ${clockText(since)}。`}
    </p>
  );
}

/** One line while tonight's batch runs or after a stage went wrong. Nothing on a quiet night. */
function Batch() {
  const { date, latest, link, pipeline } = useNext();
  const notice = date ? batchNotice(pipeline, date, latest) : null;
  if (!notice) return null;
  return (
    <div className="batch" data-tone={notice.tone} role="status">
      <span>{notice.text}</span>
      <Link to={link(`${HOME}/collect`)}>查看采集</Link>
    </div>
  );
}

/** ``home``: a page below the overview, whose name leads back to it. */
function TopBar({ name, home }: { name: string | undefined; home: boolean }) {
  const { access, date, dataset, dayRow, demo, link, word } = useNext();
  const [wide, setWide] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  const withheld = dayRow?.withheld_exports?.includes("registration.xlsx") ?? false;
  return (
    <header className="bar" ref={bar} data-finding={wide || undefined}>
      <Brand />
      <p className="crumb">
        <span>夜巡</span>
        <Icon name="right" />
        {home ? <Link to={link(HOME)}>{name}</Link> : <b>{name}</b>}
      </p>
      <DayPicker />
      {demo && (
        <span className="demo">
          <b>DEMO</b>
          <span>
            {demoData(dataset)}
            {dataset.last_day ? `，截至 ${monthDay(dataset.last_day)}` : ""}
          </span>
        </span>
      )}
      <Finder onWide={setWide} />
      <button
        type="button"
        className="icon-btn find-btn"
        aria-label="查找设备"
        onClick={() => {
          setWide(true);
          requestAnimationFrame(() => bar.current?.querySelector("input")?.focus());
        }}
      >
        <Icon name="find" />
      </button>
      {access.canDownload && date && (
        <>
          <Download
            name="拂晓简报"
            href={dayRow?.has_daily_inspection_html ? api.export("daily_inspection.html", date) : null}
            why={`${word}简报未生成`}
            main
          />
          <Download
            name="登记表"
            href={dayRow?.has_registration_xlsx && !withheld ? api.export("registration.xlsx", date) : null}
            why={withheld ? "演示环境不发布登记表" : `${word}没有登记表`}
            wideOnly
          />
        </>
      )}
    </header>
  );
}

/** A file that is not there stays visible but cannot be pressed. */
function Download({ name, href, why, main = false, wideOnly = false }: { name: string; href: string | null; why: string; main?: boolean; wideOnly?: boolean }) {
  const className = ["btn", main && "white", wideOnly && "wide-only"].filter(Boolean).join(" ");
  const text = (
    <>
      {main && <DawnMark />}
      {name}
    </>
  );
  if (href)
    return (
      <a className={className} href={href}>
        {text}
      </a>
    );
  return (
    <button type="button" className={className} disabled title={why}>
      {text}
    </button>
  );
}
