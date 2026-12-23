import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { findDevices, kindName, vendorName } from "../lib/find";
import { HOME } from "../lib/sections";
import { useNext } from "../state";
import { Icon } from "./Icon";
import { useDismiss } from "./useDismiss";

const MAC = /Mac|iPhone|iPad/.test(navigator.platform);

/** Finds a device by name, address, vendor, role or model and opens its page. ⌘K / Ctrl+K from anywhere. */
export function Finder({ onWide }: { onWide: (wide: boolean) => void }) {
  const { fleet, link } = useNext();
  const [text, setText] = useState("");
  const [cursor, setCursor] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const navigate = useNavigate();
  const asked = text.trim() !== "";
  const { rows, more } = findDevices(fleet.data?.devices ?? [], text);

  const close = useCallback(() => {
    setText("");
    setCursor(0);
    onWide(false);
  }, [onWide]);
  useDismiss(asked, close, box);

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && !event.shiftKey && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        onWide(true);
        // On a phone the field shows only after the bar has made room for it.
        requestAnimationFrame(() => input.current?.focus());
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onWide]);

  const go = (deviceId: string) => {
    navigate(link(`${HOME}/device/${encodeURIComponent(deviceId)}`));
    close();
    input.current?.blur();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.nativeEvent.isComposing) return; // Enter that ends Chinese input is not a choice yet.
    if (event.key === "ArrowDown") setCursor((c) => Math.min(rows.length - 1, c + 1));
    else if (event.key === "ArrowUp") setCursor((c) => Math.max(0, c - 1));
    else if (event.key === "Enter" && rows[cursor]) go(rows[cursor].device_id);
    else if (event.key === "Escape") {
      close();
      input.current?.blur();
    } else return;
    event.preventDefault();
  };

  return (
    <div className="finder" ref={box}>
      <label>
        <Icon name="find" />
        <input
          ref={input}
          value={text}
          placeholder="设备名、地址、厂商"
          aria-label="按设备名、地址、厂商、角色或型号查找"
          autoComplete="off"
          spellCheck={false}
          role="combobox"
          aria-expanded={asked}
          aria-controls={`${id}list`}
          aria-activedescendant={asked && rows[cursor] ? `${id}${cursor}` : undefined}
          onChange={(event) => {
            setText(event.target.value);
            setCursor(0);
          }}
          onBlur={() => {
            if (!asked) onWide(false);
          }}
          onKeyDown={onKeyDown}
        />
        <kbd aria-hidden="true">{MAC ? "⌘K" : "Ctrl K"}</kbd>
      </label>
      {asked && (
        <div className="finder-list pop" onPointerDown={(event) => event.preventDefault()} onMouseDown={(event) => event.preventDefault()}>
          <ul id={`${id}list`} role="listbox" aria-label="查找结果">
            {rows.map((device, i) => (
              <li
                key={device.device_id}
                id={`${id}${i}`}
                role="option"
                aria-selected={i === cursor}
                onPointerMove={() => setCursor(i)}
                onClick={() => go(device.device_id)}
              >
                <b>{device.hostname ?? device.device_id}</b>
                <span>{device.management_ip}</span>
                <small>
                  <span>{[vendorName(device.vendor), device.model].filter(Boolean).join(" ")}</span>
                  <span>{kindName(device)}</span>
                </small>
              </li>
            ))}
          </ul>
          {more > 0 && <p>另 {more} 台</p>}
          {rows.length === 0 && (
            <p role="status">{fleet.error ? "设备清单未取到。" : fleet.data ? "没有匹配的设备。" : "正在读取设备清单"}</p>
          )}
        </div>
      )}
    </div>
  );
}
