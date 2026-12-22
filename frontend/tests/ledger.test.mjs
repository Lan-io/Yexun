import assert from "node:assert/strict";
import test from "node:test";
import { collectedCount, filterLedger, heldDevices, isFiltering, ledger, ledgerId, splitHost } from "../src/lib/ledger.ts";

const row = (device_id, code, severity, more = {}) => ({ device_id, hostname: `SITE-A-${device_id}`, code, severity, problem: code, ...more });
const item = (kind, r, days = null) => ({ key: `${r.device_id}-${r.code}`, kind, row: r, days, addedPorts: 0, hold: null });

const fan = row("dev-14", "fan_fault", "P1");
const down = row("dev-02", "alarm_port_down", "P2");
const old = row("dev-08", "alarm_port_down", "P2");
const ntp = row("dev-17", "ntp_unsync", "P3", { consecutive_days: 6 });
const gone = row("dev-19", "alarm_port_down", "P2");
const lost = row("dev-12", "optical_low", "P2");
const changes = {
  comparable: true,
  items: [],
  groups: { new: [item("new", down, 1)], recent: [], long: [item("long", old, 23)], undated: [], held: [item("held", fan, 30)] },
  resolved: [gone],
  unconfirmed: [lost],
  devices: 3,
};
const groups = ledger(changes, { risks: [fan, down, old, ntp] });
const label = (code) => ({ alarm_port_down: "端口 Down", fan_fault: "风扇故障" })[code] ?? code;
const open = { sev: "", code: "", q: "" };

test("every row of the day is in the list once, urgent groups first and open", () => {
  assert.deepEqual(groups.map((g) => [g.kind, g.rows.length, g.folded]), [
    ["new", 1, false],
    ["long", 1, false],
    ["unconfirmed", 1, false],
    ["held", 1, true],
    ["resolved", 1, true],
    ["hint", 1, true],
  ]);
});

test("a device that was not collected is never listed as recovered", () => {
  assert.equal(groups.find((g) => g.kind === "resolved").rows.some((r) => r.row === lost), false);
});

test("a level filter keeps recovered rows folded, so the count on the button matches what is shown", () => {
  const hit = filterLedger(groups, { ...open, sev: "P2" }, label);
  assert.deepEqual(hit.map((g) => [g.kind, g.folded]), [["new", false], ["long", false], ["unconfirmed", false], ["resolved", true]]);
});

test("search finds the name on screen, the device and rows in folded groups", () => {
  assert.deepEqual(filterLedger(groups, { ...open, q: "风扇" }, label).map((g) => [g.kind, g.folded]), [["held", false]]);
  assert.equal(filterLedger(groups, { ...open, q: "dev-19" }, label)[0].folded, false);
  assert.equal(filterLedger(groups, { ...open, q: "没有这个" }, label).length, 0);
  assert.equal(filterLedger(groups, open, label), groups);
  assert.equal(isFiltering({ ...open, q: "  " }), false);
});

test("the address of a row is its device and problem", () => {
  assert.equal(ledgerId(down), "dev-02::alarm_port_down");
});

test("a failed run does not count as collected", () => {
  assert.equal(collectedCount([{ data_present: true, status: "healthy" }, { data_present: true, status: "collect_failed" }, { data_present: false, status: "no_data" }]), 1);
});

test("both parts of a hostname are kept", () => {
  assert.deepEqual(splitHost("SITE-A-Access-S5720-12"), { lead: "SITE-A-Access-", tail: "S5720-12" });
  assert.deepEqual(splitHost("core"), { lead: "", tail: "core" });
  assert.deepEqual(splitHost("10-20-30"), { lead: "", tail: "10-20-30" });
});

test("a device counts as held only when all its open problems are", () => {
  assert.deepEqual([...heldDevices(groups)], ["dev-14"]);
  const power = row("dev-14", "power_fault", "P1");
  const more = ledger({ ...changes, groups: { ...changes.groups, new: [item("new", power, 1)] } }, { risks: [fan, power] });
  assert.deepEqual([...heldDevices(more)], []);
  // Recovered rows and hints on the same device leave it held.
  const hint = row("dev-14", "ntp_unsync", "P3");
  const quiet = ledger({ ...changes, resolved: [row("dev-14", "optical_low", "P2")] }, { risks: [fan, hint] });
  assert.deepEqual([...heldDevices(quiet)], ["dev-14"]);
});
