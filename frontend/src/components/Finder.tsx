import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { api, useResource } from "../api/client";
import type { FleetPayload } from "../api/types";
import { useDeck } from "../state";

export interface Place {
  path: string;
  name: string;
}

interface Hit {
  key: string;
  title: string;
  sub: string;
  to: string;
  state: string;
  tone?: string;
}

const LIMIT = 40;

/** Ctrl K: jump to a device or a page. */
export function Finder({ places }: { places: Place[] }) {
  const { paletteOpen, setPaletteOpen, date, link } = useDeck();
  const fleet = useResource<FleetPayload>(paletteOpen ? api.fleet(date) : null);
  const [q, setQ] = useState("");
  const [cursor, setCursor] = useState(0);
  const navigate = useNavigate();
  const location = useLocation();
  const dlg = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const box = dlg.current;
    if (!box) return;
    if (paletteOpen) {
      if (!box.open) box.showModal();
      setQ("");
      setCursor(0);
      input.current?.focus();
    } else if (box.open) box.close();
  }, [paletteOpen]);

  useEffect(() => setPaletteOpen(false), [location.pathname, setPaletteOpen]);

  const hits = useMemo<Hit[]>(() => {
    const worst = new Map<string, string>();
    for (const r of fleet.data?.analysis?.risks ?? []) {
      const s = r.severity?.toUpperCase();
      if (s && (!worst.has(r.device_id) || s < worst.get(r.device_id)!)) worst.set(r.device_id, s);
    }
    const devices = (fleet.data?.devices ?? []).map((d) => {
      const s = worst.get(d.device_id);
      return {
        key: d.device_id,
        title: d.hostname ?? d.device_id,
        sub: [d.management_ip, d.vendor, d.model].filter(Boolean).join("　"),
        to: link(`/deck/device/${d.device_id}`),
        state: s ?? "",
        tone: s,
      };
    });
    const pages = places.map((p) => ({ key: p.path, title: p.name, sub: "页面", to: link(p.path), state: "" }));
    const needle = q.trim().toLowerCase();
    const all: Hit[] = [...devices, ...pages];
    return (needle ? all.filter((h) => `${h.title} ${h.sub} ${h.key}`.toLowerCase().includes(needle)) : all).slice(0, LIMIT);
  }, [fleet.data, q, link, places]);

  useEffect(() => {
    list.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest" });
  }, [cursor]);

  const go = (hit: Hit | undefined) => {
    if (!hit) return;
    setPaletteOpen(false);
    navigate(hit.to);
  };

  return (
    <dialog
      ref={dlg}
      className="yx-find"
      aria-label="查找"
      onClose={() => setPaletteOpen(false)}
      onClick={(e) => {
        if (e.target === dlg.current) setPaletteOpen(false);
      }}
    >
      {paletteOpen && (
        <div className="yx-find-in">
          <input
            ref={input}
            value={q}
            role="combobox"
            aria-expanded="true"
            aria-controls="yx-find-list"
            aria-activedescendant={hits[cursor] ? `yx-hit-${cursor}` : undefined}
            aria-label="查找设备或页面"
            placeholder="主机名、地址、型号，或页面名"
            onChange={(e) => {
              setQ(e.target.value);
              setCursor(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                e.preventDefault();
                setCursor((c) => Math.max(0, Math.min(hits.length - 1, c + (e.key === "ArrowDown" ? 1 : -1))));
              } else if (e.key === "Enter") go(hits[cursor]);
            }}
          />
          <ul id="yx-find-list" role="listbox" aria-label="结果" ref={list}>
            {hits.map((h, i) => (
              <li key={h.key} id={`yx-hit-${i}`} role="option" aria-selected={i === cursor} onPointerMove={() => setCursor(i)} onClick={() => go(h)}>
                <b>{h.title}</b>
                <span>{h.sub}</span>
                <em data-s={h.tone}>{h.state}</em>
              </li>
            ))}
          </ul>
          {hits.length === 0 && <p className="yx-find-none">{fleet.loading ? "正在读取设备" : `没有找到「${q.trim()}」`}</p>}
          {fleet.error && <p className="yx-find-none">设备清单没有读到，只能查页面。</p>}
        </div>
      )}
    </dialog>
  );
}
