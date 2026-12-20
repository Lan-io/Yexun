import { useEffect, useRef, useState } from "react";
import type { JSX } from "react";
import type { DeviceCard, RiskRow } from "../api/types";
import { LONG_DAYS, ageStep, shortHosts } from "../lib/changes";
import type { ChangeItem, DayChanges } from "../lib/changes";
import { showHoldButton, type HoldTarget } from "../lib/holds";
import { codeLabel } from "../lib/status";
import { useTip } from "./charts/hooks";
import { Sev } from "./ui";

type Inspect = (id: string) => void;
type OnHold = (target: HoldTarget) => void;

function holdTarget(row: RiskRow): HoldTarget | null {
  if (!row.code) return null;
  return {
    device_id: row.device_id,
    code: row.code,
    hostname: row.hostname ?? row.device_id,
    label: codeLabel(row.code),
  };
}

/** LAN-224: the row a device name in the AI commentary leads to; null once the mark has faded. */
export interface Located {
  id: string;
  key: string;
}

function bringIntoView(el: HTMLElement | null) {
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el?.scrollIntoView({ block: "center", behavior: calm ? "auto" : "smooth" });
  el?.querySelector("button")?.focus({ preventScroll: true });
}

/** Rows shown before a group folds. */
const GROUP_LIMIT = 12;

const isFresh = (item: ChangeItem) => item.kind === "new" || item.kind === "undated";

function ageText(item: ChangeItem): string {
  if (item.kind === "held") return `已挂起 · ${item.hold?.reason ?? ""}`;
  if (item.kind === "new") return "新增";
  if (item.kind === "undated") return "无前日对比";
  return item.days === null ? "持续" : `${item.days} 天`;
}

/** Cards shown per group; the list beside them always has every row. */
const CARD_LIMIT = 8;

/* LAN-227: one small card per risk row, grouped by what changed. The group title is the legend. */
export function RiskGrid({ changes, onInspect, onHold }: { changes: DayChanges; onInspect: Inspect; onHold?: OnHold }) {
  const tip = useTip();
  const { groups, resolved } = changes;
  const names = shortHosts(changes.items.map((i) => i.row.hostname ?? i.row.device_id));
  const card = (key: string, row: RiskRow, kind: string, age: string, state: string) => {
    const host = row.hostname ?? row.device_id;
    const gone = kind === "resolved";
    const label = `${host} · ${row.severity ?? ""} ${codeLabel(row.code)} · ${state}`;
    const target = holdTarget(row);
    const offer = Boolean(onHold && target && showHoldButton(true, kind, row.severity));
    return (
      <li key={key}>
        <button
          type="button"
          className="rg-card"
          data-kind={kind}
          data-s={row.severity}
          aria-label={label}
          onClick={() => onInspect(row.device_id)}
          onPointerMove={(e) => tip.show(e, label)}
          onPointerLeave={tip.hide}
        >
          <span className="rg-top">
            <i className="rg-dot" aria-hidden="true">
              {gone ? "✓" : ""}
            </i>
            <b>{row.severity ?? "—"}</b>
            <em className="ellipsis">{codeLabel(row.code)}</em>
            {age && <small>{age}</small>}
          </span>
          {!gone && <span className="rg-host ellipsis">{names.get(host)}</span>}
        </button>
        {offer && target && (
          <button type="button" className="hold-btn rg-hold" onClick={() => onHold?.(target)}>
            挂起
          </button>
        )}
      </li>
    );
  };
  const group = (kind: string, title: string, cards: JSX.Element[]) =>
    cards.length > 0 && (
      <section className="rg-group" aria-label={`${title} ${cards.length} 条`}>
        <h3 className="rg-hd">
          {title} <b className="num">{cards.length}</b>
        </h3>
        <ul className="rg-cards" data-kind={kind}>
          {cards.slice(0, CARD_LIMIT)}
        </ul>
        {cards.length > CARD_LIMIT && <p className="rg-rest">另有 {cards.length - CARD_LIMIT} 条，见变化列表</p>}
      </section>
    );
  const cards = (items: ChangeItem[]) =>
    items.map((i) => card(i.key, i.row, i.kind, i.days !== null && !isFresh(i) ? `${i.days} 天` : "", ageText(i)));
  if (changes.items.length + resolved.length === 0) return null;
  return (
    <div className="rg">
      {group("new", "新增", cards(groups.new))}
      {group("undated", "无前日对比", cards(groups.undated))}
      {group("recent", `持续 · 不足 ${LONG_DAYS} 天`, cards(groups.recent))}
      {group("long", `长期 · ${LONG_DAYS} 天及以上`, cards(groups.long))}
      {group("held", "已挂起", cards(groups.held))}
      {group("resolved", "恢复", resolved.map((r) => card(`r-${r.device_id}-${r.code}`, r, "resolved", "", "已恢复")))}
      {tip.node}
    </div>
  );
}

/* LAN-220: every P0–P2 row of the day, grouped by what changed. Only new rows are coloured. */
export function ChangeGroups({
  changes,
  deviceMap,
  dayWord,
  located,
  onInspect,
  onHold,
}: {
  changes: DayChanges;
  deviceMap: Map<string, DeviceCard>;
  dayWord: string;
  located: Located | null;
  onInspect: Inspect;
  onHold?: OnHold;
}) {
  const { groups, resolved, unconfirmed } = changes;
  const group = (title: string, items: ChangeItem[]) => (
    <RowGroup title={title} items={items} deviceMap={deviceMap} located={located} onInspect={onInspect} onHold={onHold} />
  );
  return (
    <>
      {group(`${dayWord}新增`, groups.new)}
      {group(`${dayWord}风险 · 缺少前一日简报，无法对比`, groups.undated)}
      {group(`持续未恢复 · 不足 ${LONG_DAYS} 天`, groups.recent)}
      {group(`长期未恢复 · ${LONG_DAYS} 天及以上`, groups.long)}
      <HeldGroup items={groups.held} located={located} onInspect={onInspect} />
      <GoneGroup title={`${dayWord}恢复`} rows={resolved} tone="resolved" onInspect={onInspect} />
      <GoneGroup title={`${dayWord}未采集，无法确认是否恢复`} rows={unconfirmed} tone="unconfirmed" onInspect={onInspect} />
    </>
  );
}

/* LAN-223: one line until opened; the detail floats over the card. */
function HeldGroup({ items, located, onInspect }: { items: ChangeItem[]; located: Located | null; onInspect: Inspect }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (!located || !ref.current || !items.some((i) => i.key === located.key)) return;
    ref.current.open = true;
    bringIntoView(ref.current.querySelector<HTMLElement>("li[data-located]"));
    // Only a new jump opens the list, not a refresh of the rows.
  }, [located]);
  useEffect(() => {
    const close = (e: Event) => {
      const box = ref.current;
      if (!box?.open) return;
      if (e instanceof KeyboardEvent) {
        if (e.key !== "Escape") return;
        box.querySelector("summary")?.focus();
      } else if (box.contains(e.target as Node)) return;
      box.open = false;
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, []);
  if (!items.length) return null;
  const reasons = new Map<string, number>();
  for (const i of items) reasons.set(i.hold?.reason ?? "", (reasons.get(i.hold?.reason ?? "") ?? 0) + 1);
  const next = items.map((i) => i.hold?.until ?? "").sort()[0];
  return (
    <details className="held" ref={ref}>
      <summary>
        <span>
          已挂起 <b className="num">{items.length}</b>
        </span>
        <span className="ellipsis">{[...reasons].map(([r, n]) => `${r} ${n}`).join(" · ")}</span>
        <span>最近复核 {next?.slice(5)}</span>
      </summary>
      <ul className="held-pop">
        {items.map(({ key, row, hold }) => (
          <li key={key} data-located={located?.id === row.device_id || undefined}>
            <button type="button" onClick={() => onInspect(row.device_id)}>
              <b>{row.hostname ?? row.device_id}</b> {row.severity} {codeLabel(row.code)}
            </button>
            {hold && (
              <>
                <p>
                  {hold.reason}
                  {hold.note && `：${hold.note}`}
                </p>
                <p className="held-meta">
                  复核 {hold.until} · {hold.by} 登记于 {hold.since}
                </p>
                <span
                  className="held-dots"
                  role="img"
                  aria-label={`近 30 日有 ${hold.history.filter((v) => v === true).length} 天在简报中`}
                >
                  {hold.history.map((v, i) => (
                    <i key={i} data-v={v === null ? "unknown" : v ? "on" : "off"} />
                  ))}
                </span>
              </>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Expired holds and mistakes in the list: said once, above the groups. */
export function HoldNotes({ changes, errors }: { changes: DayChanges; errors: string[] }) {
  const expired = changes.items.filter((i) => i.hold?.state === "expired").length;
  if (!expired && !errors.length) return null;
  return (
    <div className="hold-notes" role="note">
      {expired > 0 && <p>{expired} 条挂起已到复核日仍未恢复，已放回下面的分组。</p>}
      {errors.length > 0 && (
        <p>
          挂起清单有 {errors.length} 处写错，未生效：{errors.slice(0, 3).join("；")}
          {errors.length > 3 && "……"}
        </p>
      )}
    </div>
  );
}

function GroupHead({ title, n }: { title: string; n: number }) {
  return (
    <h3 className="cg-hd">
      {title} <b className="num">{n}</b>
    </h3>
  );
}

export function RowGroup({
  title,
  items,
  deviceMap,
  located,
  onInspect,
  onHold,
}: {
  title: string;
  items: ChangeItem[];
  deviceMap: Map<string, DeviceCard>;
  located: Located | null;
  onInspect: Inspect;
  onHold?: OnHold;
}) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (located && items.findIndex((i) => i.key === located.key) >= GROUP_LIMIT) setOpen(true);
  }, [located, items]);
  if (!items.length) return null;
  const shown = open ? items : items.slice(0, GROUP_LIMIT);
  return (
    <section className="cg">
      <GroupHead title={title} n={items.length} />
      <ol className="ov-todo">
        {shown.map((item) => (
          <ChangeRow key={item.key} item={item} device={deviceMap.get(item.row.device_id)} located={located} onInspect={onInspect} onHold={onHold} />
        ))}
      </ol>
      {items.length > GROUP_LIMIT && (
        <button type="button" className="cg-more" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "收起" : `再显示 ${items.length - GROUP_LIMIT} 条`}
        </button>
      )}
    </section>
  );
}

function ChangeRow({
  item,
  device,
  located,
  onInspect,
  onHold,
}: {
  item: ChangeItem;
  device: DeviceCard | undefined;
  located: Located | null;
  onInspect: Inspect;
  onHold?: OnHold;
}) {
  const { row } = item;
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (located?.key === item.key) bringIntoView(ref.current);
  }, [located, item.key]);
  const host = row.hostname ?? device?.hostname ?? row.device_id;
  const ip = row.management_ip ?? device?.management_ip ?? "";
  const clockWarn = Boolean(row.clock_unreliable ?? device?.clock_unreliable);
  const clockText = "时钟不可靠（NTP 未对齐，不采信设备时间）";
  const target = holdTarget(row);
  const offer = Boolean(onHold && target && showHoldButton(true, item.kind, row.severity));
  return (
    <li ref={ref} data-kind={item.kind} data-located={located?.id === row.device_id || undefined} className={isFresh(item) ? undefined : "known"}>
      <Sev level={row.severity} />
      <button
        type="button"
        onClick={() => onInspect(row.device_id)}
        className="ov-todo-host ov-row-link ov-row-trigger"
        title={`${host}${ip ? ` (${ip})` : ""}`}
      >
        <b>{host}</b>
        <span>{ip || row.device_id}</span>
      </button>
      <span className="ov-todo-prob" title={`${codeLabel(row.code)} · ${row.problem ?? ""}`}>
        <em>{codeLabel(row.code)}</em>
        {row.problem ? ` · ${row.problem}` : ""}
      </span>
      <span className="ov-todo-end">
        {clockWarn && (
          <span tabIndex={0} role="note" className="ov-clk-tag" aria-label={clockText} title={clockText} data-tip={clockText}>
            时钟!
          </span>
        )}
        {item.hold?.state === "expired" && <span className="ov-age">挂起到期</span>}
        {item.addedPorts > 0 && <span className="ov-age new">新增 {item.addedPorts} 个端口</span>}
        {item.kind !== "undated" && <span className={`ov-age${item.kind === "new" ? " new" : ""}`}>{ageText(item)}</span>}
        {!isFresh(item) && item.days !== null && (
          <span className="age-ticks" aria-hidden="true">
            {[1, 2, 3, 4].map((n) => (
              <i key={n} data-on={n <= ageStep(item.days as number) || undefined} />
            ))}
          </span>
        )}
        {offer && target && (
          <button type="button" className="hold-btn" onClick={() => onHold?.(target)}>
            挂起
          </button>
        )}
      </span>
    </li>
  );
}

function GoneGroup({ title, rows, tone, onInspect }: { title: string; rows: RiskRow[]; tone: string; onInspect: Inspect }) {
  if (!rows.length) return null;
  return (
    <section className="cg">
      <GroupHead title={title} n={rows.length} />
      <ul className="cg-gone" data-tone={tone}>
        {rows.map((r) => (
          <li key={`${r.device_id}-${r.code}`}>
            <button type="button" onClick={() => onInspect(r.device_id)}>
              <span aria-hidden="true">{tone === "resolved" ? "✓" : "?"}</span> {r.hostname ?? r.device_id} {codeLabel(r.code)}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
