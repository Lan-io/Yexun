import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, Outlet, useLocation, useNavigationType } from "react-router";
import { api } from "../api/client";
import { YexunWordmark } from "../components/YexunWordmark";
import { batchNotice } from "./lib/batch";
import { neighbours, monthDay } from "./lib/dates";
import { demoData, HOME, identity, MAIN, OTHER, pageOf, sectionOf, visible, type Section, type SectionKey } from "./lib/sections";
import { readTheme, saveTheme, type Theme } from "./lib/theme";
import { DayPicker } from "./parts/DayPicker";
import { Finder } from "./parts/Finder";
import { Guard } from "./parts/Guard";
import { Icon } from "./parts/Icon";
import { Mark } from "./parts/Mark";
import { Empty, Loading, Missing } from "./parts/Notes";
import { useDismiss } from "./parts/useDismiss";
import { useNext } from "./state";

/** On a phone these four sit in the bottom bar; the rest is under 更多. */
const BAR: SectionKey[] = ["overview", "risks", "collect", "backups"];

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));

/** Night-dark frame with the menu, and the white sheet every page is drawn on. */
export function Shell() {
  const { access, date, days, daysState, setDate } = useNext();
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

  useEffect(() => {
    document.title = name ? `${name} - 夜巡` : "夜巡";
  }, [name]);

  // Another page starts at its top. Going back is left to the browser, which knows where it was,
  // and so is a change inside a page: another night, risk or tab.
  const page = pageOf(pathname);
  const back = useNavigationType() === "POP";
  const shown = useRef(page);
  useLayoutEffect(() => {
    if (shown.current !== page && !back) window.scrollTo(0, 0);
    shown.current = page;
  }, [page, back]);

  // [ and ] step through the nights, as in the current cockpit.
  const { older, newer } = useMemo(() => neighbours(days, date ?? ""), [days, date]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || typing(event.target)) return;
      if (event.target instanceof Element && event.target.closest("[role=dialog]")) return;
      const to = event.key === "[" ? older : event.key === "]" ? newer : null;
      if (to) setDate(to);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [older, newer, setDate]);

  const personal = <Personal theme={theme} onTheme={toggleTheme} />;
  return (
    <div className="app">
      <a className="skip" href="#sheet">
        跳到正文
      </a>
      <aside className="rail">
        <Brand />
        <nav className="menu" aria-label="主导航">
          {MAIN.map((section) => (
            <Entry key={section.key} section={section} current={current} count={section.key === "risks"} />
          ))}
        </nav>
        <nav className="menu" aria-label="其他">
          {other.map((section) => (
            <Entry key={section.key} section={section} current={current} />
          ))}
        </nav>
        <Account>{personal}</Account>
      </aside>
      <main className="sheet" id="sheet" tabIndex={-1}>
        <TopBar />
        {current !== "collect" && <Batch />}
        <Guard at={`${pathname}?${date}`}>
          {date ? (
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
      <nav className="tabbar" aria-label="底部导航">
        {MAIN.filter((section) => BAR.includes(section.key)).map((section) => (
          <Entry key={section.key} section={section} current={current} />
        ))}
        <More active={current !== null && !BAR.includes(current)}>
          {[...MAIN.filter((section) => !BAR.includes(section.key)), ...other].map((section) => (
            <Entry key={section.key} section={section} current={current} />
          ))}
          <hr />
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
      <Mark size={34} />
      <YexunWordmark height={17} decorative />
    </Link>
  );
}

function Entry({ section, current, count = false }: { section: Section; current: SectionKey | null; count?: boolean }) {
  const { fleet, link } = useNext();
  // Every risk row of the night, P3 and held ones included. No report, or not read: no number.
  const total = fleet.data?.analysis?.risks?.length;
  const known = !fleet.loading || total !== undefined;
  return (
    <Link to={link(section.path)} aria-current={section.key === current ? "page" : undefined}>
      <Icon name={section.key} />
      {section.name}
      {count && known && (
        <b title={total === undefined ? "没有风险条数" : undefined}>
          {total ?? "—"}
          {total !== undefined && <span className="sr"> 条</span>}
        </b>
      )}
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
      <button type="button" ref={button} aria-expanded={open} onClick={toggle}>
        <Icon name="accounts" />
        <span>
          {who.name}
          <small>{who.role}</small>
        </span>
      </button>
      {open && <div className="night-pop">{children}</div>}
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

function TopBar() {
  const { access, date, dataset, dayRow, demo, word } = useNext();
  const [wide, setWide] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  const withheld = dayRow?.withheld_exports?.includes("registration.xlsx") ?? false;
  return (
    <div className="bar" ref={bar} data-finding={wide || undefined}>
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
          />
          <Download
            name="登记表"
            href={dayRow?.has_registration_xlsx && !withheld ? api.export("registration.xlsx", date) : null}
            why={withheld ? "演示环境不发布登记表" : `${word}没有登记表`}
            wideOnly
          />
        </>
      )}
    </div>
  );
}

/** A file that is not there stays visible but cannot be pressed. */
function Download({ name, href, why, wideOnly = false }: { name: string; href: string | null; why: string; wideOnly?: boolean }) {
  const className = wideOnly ? "btn wide-only" : "btn";
  if (href)
    return (
      <a className={className} href={href}>
        {name}
      </a>
    );
  return (
    <button type="button" className={className} disabled title={why}>
      {name}
    </button>
  );
}
