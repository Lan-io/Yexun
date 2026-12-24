import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import { isOldPath, oldBasename } from "../src/lib/entry.ts";
import { dayTitle, daysBetween, neighbours, nightEnd, nightWord, otherNight, taipeiToday } from "../src/next/lib/dates.ts";
import { findDevices, kindName, vendorName } from "../src/next/lib/find.ts";
import { movedTo } from "../src/next/lib/moved.ts";
import { identity, MAIN, OTHER, pageOf, sectionOf, visible } from "../src/next/lib/sections.ts";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("the cockpit of before opens under /old and /wall only, also under a sub-path", () => {
  for (const path of ["/old", "/old/", "/old/deck/risks", "/wall", "/wall/"]) assert.equal(isOldPath(path, "/"), true, path);
  for (const path of ["/", "/home", "/deck", "/deck/old", "/older", "/wallpaper", "/next", "/deck/fleet"]) assert.equal(isOldPath(path, "/"), false, path);
  assert.equal(isOldPath("/aion/old/deck", "/aion/"), true);
  assert.equal(isOldPath("/aion/wall", "/aion"), true);
  assert.equal(isOldPath("/old", "/aion/"), false);
  // Its own links and routes are written as before; only what stands in front of them differs.
  assert.deepEqual(
    [["/old/deck/risks", "/"], ["/wall", "/"], ["/aion/old/deck", "/aion/"], ["/aion/wall", "/aion/"]].map(([path, base]) => oldBasename(path, base)),
    ["/old", undefined, "/aion/old", "/aion"],
  );
});

test("every old address leads to its new page (LAN-251)", () => {
  const night = "date=2026-12-20";
  const ways = [
    ["/", "", "/deck"],
    ["/home", `?${night}`, `/deck?${night}`],
    ["/deck/fleet", `?${night}&q=core&view=table`, `/deck?${night}`],
    ["/deck/fleet/", `?inspect=dev-07&${night}`, `/deck/device/dev-07?${night}`],
    ["/deck", `?inspect=dev-07&role=core&${night}`, `/deck/device/dev-07?${night}`],
    ["/deck/timeline", `?days=90&${night}`, `/deck/history?${night}&days=90`],
    ["/deck/ops", "", "/deck/collect"],
    ["/deck/risks", "?tab=change", "/deck/risks/change"],
    ["/deck/risks", "?tab=alarms", "/deck/risks/alarms"],
    ["/deck/risks", "?tab=parse", "/deck/risks/parse"],
    ["/deck/risks", `?inspect=dev-07&code=env_fan_fault&${night}`, `/deck/risks/dev-07/env_fan_fault?${night}`],
    ["/deck/risks", "?inspect=dev-07&code=all", "/deck/device/dev-07"],
    ["/deck/device/dev-07", `?${night}`, null],
    ["/deck/risks", "?tab=risks&sev=P1&code=all", null],
    ["/deck/backups", "?month=2026-12&changed=1&diff=dev-07@2026-12-20", null],
    ["/deck", `?${night}`, null],
    ["/deck/arch", "", null],
    ["/deck/ask", "", null],
    ["/deck/accounts", "", null],
    ["/deck/holds", "", null],
    ["/next", "", "/deck"],
    ["/next/", "", "/deck"],
    ["/next/risks/dev-07/env_fan_fault", `?${night}`, `/deck/risks/dev-07/env_fan_fault?${night}`],
    ["/next/history", "?days=90", "/deck/history?days=90"],
    ["/nextdoor", "", null],
  ];
  for (const [path, search, want] of ways) assert.equal(movedTo(path, search), want, path + search);
  assert.equal(movedTo("/deck/fleet", "?inspect=..%2F..%2F_gate%2Flogout"), "/deck/device/..%2F..%2F_gate%2Flogout", "stays inside the cockpit");
  // No address leads in a circle, and each one leads to a page there is.
  const pages = read("../src/next/App.tsx");
  for (const [, , want] of ways) {
    if (!want) continue;
    const { pathname, search } = new URL(want, "http://x");
    assert.equal(movedTo(pathname, search), null, want);
    const first = pathname.split("/")[2];
    assert.ok(!first || pages.includes(`path="${first}`), want);
  }
  // Every route of the cockpit of before is in the list.
  for (const [, route] of read("../src/App.tsx").matchAll(/path="(\/[^":]*?)\/?(?::id)?"/g)) {
    if (route !== "/wall") assert.ok(ways.some(([path]) => path === route || path.startsWith(`${route}/`)), route);
  }
});

test("the two apps do not share style sheets", () => {
  const imports = (file) => [...read(file).matchAll(/import\s+"([^"]+\.css)"/g)].map((m) => m[1]);
  assert.deepEqual(imports("../src/main.tsx"), []);
  assert.equal(imports("../src/deck.tsx").length, 10);
  for (const sheet of imports("../src/next/main.tsx")) assert.match(sheet, /^\.\/styles\//);
});

test("today is the Taipei date, whatever the clock's own zone", () => {
  assert.equal(taipeiToday(new Date("2026-12-22T15:59:00Z")), "2026-12-22");
  assert.equal(taipeiToday(new Date("2026-12-22T16:00:00Z")), "2026-12-23");
});

test("昨夜 is only for the night dated today", () => {
  assert.equal(nightWord("2026-12-23", "2026-12-23"), "昨夜");
  assert.equal(nightWord("2026-12-22", "2026-12-23"), "当夜");
  assert.equal(nightEnd("2026-12-23", "2026-12-23"), "昨夜");
  assert.equal(nightEnd("2026-12-02", "2026-12-23"), "12月2日");
  assert.equal(dayTitle("2026-12-23"), "12月23日 周三");
});

test("the arrows skip days without data and work from a day that has none", () => {
  const days = [
    { date: "2026-12-23", data_present: true, has_analysis: false },
    { date: "2026-12-22", data_present: false, has_analysis: false },
    { date: "2026-12-21", data_present: true, has_analysis: true },
  ];
  assert.deepEqual(neighbours(days, "2026-12-21"), { older: null, newer: "2026-12-23" });
  assert.deepEqual(neighbours(days, "2026-12-22"), { older: "2026-12-21", newer: "2026-12-23" });
  assert.deepEqual(neighbours([], "2026-12-22"), { older: null, newer: null });
});

const FLEET = [
  { device_id: "dev-01", hostname: "SITE-A-Core", management_ip: "192.0.2.11", vendor: "Huawei", model: "S12700E", role: "core", device_type: "switch" },
  { device_id: "dev-02", hostname: "SITE-A-FW", management_ip: "192.0.2.12", vendor: "Huawei", model: "USG9560", role: "border", device_type: "firewall" },
  { device_id: "dev-03", hostname: "SITE-B-Core", management_ip: "192.0.2.13", vendor: "H3C", model: "S7506", role: "core", device_type: "switch" },
  { device_id: "dev-04", hostname: "SITE-B-LB", management_ip: "192.0.2.14", vendor: "DPtech", model: "ADX3000", role: "adc" },
];
const found = (query) => findDevices(FLEET, query).rows.map((d) => d.device_id);

test("the finder matches name, address, vendor, role and model", () => {
  assert.deepEqual(found("site-b"), ["dev-03", "dev-04"]);
  assert.deepEqual(found("2.12"), ["dev-02"]);
  assert.deepEqual(found("华为"), ["dev-01", "dev-02"]);
  assert.deepEqual(found("huawei"), ["dev-01", "dev-02"]);
  assert.deepEqual(found("新华三"), ["dev-03"]);
  assert.deepEqual(found("防火墙"), ["dev-02"]);
  assert.deepEqual(found("边界"), ["dev-02"]);
  assert.deepEqual(found("负载均衡"), ["dev-04"]);
  assert.deepEqual(found("s7506"), ["dev-03"]);
});

test("several words must all match; nothing typed finds nothing", () => {
  assert.deepEqual(found("华为 核心"), ["dev-01"]);
  assert.deepEqual(found("迪普 核心"), []);
  assert.deepEqual(found("   "), []);
});

test("the finder lists eight and counts the rest", () => {
  const many = Array.from({ length: 11 }, (_, i) => ({ device_id: `dev-${i}`, vendor: "Huawei" }));
  const { rows, more } = findDevices(many, "huawei");
  assert.equal(rows.length, 8);
  assert.equal(more, 3);
});

test("names shown for vendor and kind", () => {
  assert.equal(vendorName("HUAWEI"), "华为");
  assert.equal(vendorName("Other"), "Other");
  assert.equal(kindName(FLEET[1]), "防火墙");
  assert.equal(kindName(FLEET[0]), "核心");
  assert.equal(kindName({}), "");
});

test("holds and accounts are listed for administrators only", () => {
  assert.deepEqual(visible(OTHER, false).map((s) => s.key), ["ask", "arch"]);
  assert.deepEqual(visible(OTHER, true).map((s) => s.key), ["ask", "arch", "holds", "accounts"]);
});

test("an address belongs to one menu entry", () => {
  for (const section of [...MAIN, ...OTHER]) assert.equal(sectionOf(section.path), section.key);
  assert.equal(sectionOf("/deck/"), "overview");
  assert.equal(sectionOf("/deck/device/dev-01"), "overview");
  assert.equal(sectionOf("/deck/risks/dev-01"), "risks");
  assert.equal(sectionOf("/deck/nothing"), null);
});

test("the foot of the menu says who is signed in, and does not guess before it knows", () => {
  const local = { mode: "local", sanitized: false };
  const none = { accounts: false, me: null, admin: false, canDownload: false };
  const me = { username: "u", display_name: "值班一", role: "viewer", source: "local", can_ask: false, totp_on: false };
  assert.deepEqual(identity({ ...none, accounts: true, me }, "accounts", local, "done"), { name: "值班一", role: "只读" });
  assert.deepEqual(identity(none, "", local, "loading"), { name: "账号", role: "正在读取" });
  assert.deepEqual(identity(none, "accounts", local, "failed"), { name: "账号", role: "未取到" });
  assert.deepEqual(identity(none, "1", { mode: "demo", sanitized: true }, "done"), { name: "演示访客", role: "脱敏数据" });
  assert.deepEqual(identity(none, "", { mode: "demo", kind: "sample", sanitized: true }, "done").role, "示例数据");
  assert.deepEqual(identity(none, "", local, "done"), { name: "本机", role: "未启用登录" });
});

test("another device or section is another page, a chosen risk or a tab is not", () => {
  const pages = ["/deck", "/deck/", "/deck/device/dev-01", "/deck/device/dev-02/", "/deck/risks", "/deck/risks/dev-01/fan", "/deck/accounts/audit", "/deck/nowhere"].map(pageOf);
  assert.deepEqual(pages, ["overview", "overview", "/deck/device/dev-01", "/deck/device/dev-02", "risks", "risks", "accounts", "/deck/nowhere"]);
});

test("days to a review day, over a month, a year and into the past", () => {
  assert.equal(daysBetween("2026-12-24", "2027-01-15"), 22);
  assert.equal(daysBetween("2026-12-24", "2026-12-24"), 0);
  assert.equal(daysBetween("2026-12-24", "2026-12-20"), -4);
});

test("another night keeps the 90 nights chosen, and nothing that belongs to the night left", () => {
  assert.equal(otherNight("?days=90", "2026-12-20"), "?date=2026-12-20&days=90");
  assert.equal(otherNight("?date=2026-12-20&days=90", null), "?days=90");
  assert.equal(otherNight("?date=2026-12-21&diff=dev-01@2026-12-21", "2026-12-20"), "?date=2026-12-20");
  assert.equal(otherNight("?date=2026-12-20", null), "");
});

test("two pages never style the same class: every stylesheet is loaded on every page", () => {
  const folder = new URL("../src/next/styles/", import.meta.url);
  const owner = new Map();
  for (const file of readdirSync(folder)) {
    const css = readFileSync(new URL(file, folder), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{/g, "");
    for (const [, name] of css.matchAll(/(?:^|[},])\s*\.([\w-]+)(?=\s*[,{])/g)) {
      owner.set(name, new Set([...(owner.get(name) ?? []), file]));
    }
  }
  const shared = [...owner].filter(([, files]) => files.size > 1 && !files.has("parts.css") && !files.has("base.css"));
  assert.deepEqual(shared.map(([name, files]) => `${name}: ${[...files].join(", ")}`), []);
  assert.ok(owner.size > 100);
});
