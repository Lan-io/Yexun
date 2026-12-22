import { ReactNode, Suspense, lazy, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { api } from "../api/client";
import { weekday } from "../lib/format";
import { THEMES, readTheme, saveTheme, type Theme } from "../lib/theme";
import { loadPage } from "../lib/lazyload";
import { useDeck } from "../state";
import { DatePicker } from "./DatePicker";
import { Finder, type Place } from "./Finder";
import { Menu } from "./Menu";
import { YexunMark } from "./YexunMark";
import { YexunWordmark } from "./YexunWordmark";

const Ask = lazy(loadPage(() => import("./Ask")));

export function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (target.isContentEditable) return true;
  const ce = target.getAttribute("contenteditable");
  return ce === "" || ce === "true" || ce === "plaintext-only";
}

/** The five places of the cockpit. ``also``: other paths that belong under the same tab. */
export const MODULES: (Place & { also?: string[] })[] = [
  { path: "/deck", name: "今日", also: ["/deck/risks"] },
  { path: "/deck/fleet", name: "设备", also: ["/deck/device/"] },
  { path: "/deck/timeline", name: "历史" },
  { path: "/deck/backups", name: "配置" },
  { path: "/deck/ops", name: "采集" },
];
const ASK: Place = { path: "/deck/ask", name: "问答" };
const ABOUT: Place = { path: "/deck/arch", name: "关于夜巡" };
const HOLDS: Place = { path: "/deck/holds", name: "挂起清单" };
const ACCOUNTS: Place = { path: "/deck/accounts", name: "账号与审计" };

function tabOf(pathname: string) {
  return MODULES.find((t) => t.path === pathname || t.also?.some((p) => pathname.startsWith(p)));
}

/** LAN-172: a missing export is not a link, so neither the mouse nor the keyboard reaches a 404. */
function Export({ href, ready, children, note }: { href: string; ready: boolean | undefined; children: ReactNode; note?: string }) {
  if (!ready) {
    return (
      <span className="yx-item" aria-disabled="true">
        {children}
        <small>{note ?? "这一天没有"}</small>
      </span>
    );
  }
  return (
    <a className="yx-item" href={href}>
      {children}
    </a>
  );
}

function ThemeSwitch() {
  const [theme, setTheme] = useState<Theme>(readTheme);
  return (
    <div className="yx-seg" role="group" aria-label="明暗">
      {THEMES.map((t) => (
        <button
          key={t.key}
          type="button"
          aria-pressed={theme === t.key}
          onClick={() => {
            saveTheme(t.key);
            setTheme(t.key);
          }}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

/** The own password and second factor live on the sign-in pages, outside this app. */
function OwnLinks() {
  return (
    <>
      <a className="yx-item" href={`${import.meta.env.BASE_URL}_gate/password`}>
        改密码
      </a>
      <a className="yx-item" href={`${import.meta.env.BASE_URL}_gate/totp-setup`}>
        双因素
      </a>
    </>
  );
}

/** Says plainly that this is not live field data. */
function DatasetNote({ strip }: { strip?: boolean }) {
  const { dataset } = useDeck();
  if (dataset.mode !== "demo") return null;
  const sample = dataset.kind === "sample";
  return (
    <span
      className={strip ? "yx-dataset yx-strip" : "yx-dataset"}
      title={
        sample
          ? "由仓库 tests/fixtures 中的设备输出回放生成，主机名与地址为示例值。本环境不连接设备、不执行采集。"
          : "现场真实巡检结果，主机名、站点、IP、MAC、序列号与账号已替换。本环境不连接设备、不执行采集。"
      }
    >
      {sample ? "示例数据，不是现场" : "演示数据，已脱敏"}
    </span>
  );
}

export function Shell({ children, crumbs }: { children: ReactNode; crumbs: { label: string; to?: string }[] }) {
  const deck = useDeck();
  const { link, date, setDate, setPaletteOpen, paletteOpen, askOpen, setAskOpen, dayRow, gated, access } = deck;
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const [picker, setPicker] = useState(false);
  const current = tabOf(pathname);
  const title = crumbs.length ? crumbs[crumbs.length - 1].label : (current?.name ?? "夜巡");

  const places = useMemo(() => [...MODULES, ASK, ...(access.admin ? [HOLDS, ACCOUNTS] : []), ABOUT], [access.admin]);

  const dataDays = useMemo(() => deck.days.filter((d) => d.data_present || d.has_analysis), [deck.days]);
  const pos = dataDays.findIndex((d) => d.date === date);
  const older = pos >= 0 ? dataDays[pos + 1]?.date : undefined;
  const newer = pos > 0 ? dataDays[pos - 1].date : undefined;

  useEffect(() => setPicker(false), [pathname, search]);
  useEffect(() => {
    document.title = `${title} · 夜巡`;
  }, [title]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPicker(false);
        setPaletteOpen(true);
        return;
      }
      if (e.key === "Escape" && picker) {
        if (e.target instanceof Element && e.target.closest(".dp-pop")) return;
        e.preventDefault();
        e.stopPropagation();
        setPicker(false);
        return;
      }
      // LAN-172: an open date picker, menu or dialog keeps the page shortcuts off.
      if (paletteOpen || document.querySelector(".dp-pop, [data-menu], dialog[open]")) return;
      if (isEditableTarget(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "[" && older) setDate(older);
      else if (e.key === "]" && newer) setDate(newer);
      else if (/^[1-5]$/.test(e.key)) navigate(link(MODULES[Number(e.key) - 1].path));
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [older, newer, setDate, link, navigate, setPaletteOpen, paletteOpen, picker]);

  const xlsxWithheld = dayRow?.withheld_exports?.includes("registration.xlsx") ?? false;
  const downloads = access.canDownload && (
    <>
      <Export href={api.export("daily_inspection.html", date)} ready={dayRow?.has_daily_inspection_html}>
        拂晓简报 HTML
      </Export>
      <Export href={api.export("registration.xlsx", date)} ready={dayRow?.has_registration_xlsx} note={xlsxWithheld ? "演示环境不发布" : undefined}>
        登记表 xlsx
      </Export>
    </>
  );

  return (
    <div className="yx">
      <a className="yx-skip" href="#yx-main">
        跳到正文
      </a>
      <header className="yx-top">
        <Link to={link("/deck")} className="yx-brand" aria-label="夜巡，回到今日">
          <YexunMark size={26} className="yx-mark" />
          <YexunWordmark height={16} decorative />
        </Link>
        <nav className="yx-tabs" aria-label="主导航">
          {MODULES.map((t) => (
            <Link key={t.path} to={link(t.path)} aria-current={t === current ? "page" : undefined}>
              {t.name}
            </Link>
          ))}
        </nav>
        <DatasetNote />
        <div className="yx-date" role="group" aria-label="巡检日期">
          <button type="button" className="yx-step" disabled={!older} onClick={() => older && setDate(older)} aria-label="前一天" title="前一天  [">
            <Chevron left />
          </button>
          <DatePicker
            mode="day"
            variant="desktop"
            value={date}
            onChange={setDate}
            days={deck.days}
            latest={deck.latest}
            loading={deck.daysLoading}
            open={picker}
            onOpenChange={setPicker}
            ariaLabel={`巡检日期 ${date} ${weekday(date)}`}
          />
          <button type="button" className="yx-step" disabled={!newer} onClick={() => newer && setDate(newer)} aria-label="后一天" title="后一天  ]">
            <Chevron />
          </button>
        </div>
        <button type="button" className="yx-tool yx-tool-find" onClick={() => setPaletteOpen(true)} title="Ctrl K">
          <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
            <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.7" />
            <path d="M13 13l4.5 4.5" stroke="currentColor" strokeWidth="1.7" />
          </svg>
          <span>查找</span>
        </button>
        <button type="button" className="yx-tool yx-wide" aria-expanded={askOpen} onClick={() => setAskOpen(!askOpen)}>
          问答
        </button>
        {downloads && (
          <Menu label="导出" className="yx-wide">
            {() => downloads}
          </Menu>
        )}
        <Menu
          label={
            <>
              <span className="yx-who">{access.me?.display_name ?? "更多"}</span>
              <span className="yx-who-short">更多</span>
            </>
          }
        >
          {(close) => (
            <div onClick={(e) => (e.target as Element).closest("a") && close()}>
              <div className="yx-narrow">
                <button
                  type="button"
                  className="yx-item"
                  onClick={() => {
                    close();
                    setAskOpen(true);
                  }}
                >
                  问答
                </button>
                {downloads}
              </div>
              {access.admin && (
                <div className="yx-menu-sec">
                  <Link className="yx-item" to={link(HOLDS.path)}>
                    {HOLDS.name}
                  </Link>
                  <Link className="yx-item" to={link(ACCOUNTS.path)}>
                    {ACCOUNTS.name}
                  </Link>
                </div>
              )}
              <div className="yx-menu-sec">
                <span className="yx-menu-k">明暗</span>
                <ThemeSwitch />
              </div>
              <div className="yx-menu-sec">
                {access.me && <OwnLinks />}
                <Link className="yx-item" to={link(ABOUT.path)}>
                  {ABOUT.name}
                </Link>
                {gated && (
                  <form method="post" action={`${import.meta.env.BASE_URL}_gate/logout`}>
                    <button type="submit" className="yx-item">
                      退出登录
                    </button>
                  </form>
                )}
              </div>
            </div>
          )}
        </Menu>
      </header>
      <DatasetNote strip />
      <main id="yx-main" className="yx-main" tabIndex={-1}>
        {children}
      </main>
      <Finder places={places} />
      {askOpen && (
        <Suspense fallback={null}>
          <Ask onClose={() => setAskOpen(false)} />
        </Suspense>
      )}
    </div>
  );
}

function Chevron({ left }: { left?: boolean }) {
  return (
    <svg viewBox="0 0 8 12" width="7" height="11" aria-hidden="true">
      <path d={left ? "M6.5 1L1.5 6l5 5" : "M1.5 1l5 5-5 5"} fill="none" stroke="currentColor" strokeWidth="1.7" />
    </svg>
  );
}
