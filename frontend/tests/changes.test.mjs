import assert from "node:assert/strict";
import test from "node:test";
import { ageStep, dayChanges, firstRowOf, shortHosts } from "../src/lib/changes.ts";

const risk = (device_id, code, severity, trend, consecutive_days, extra = {}) => ({
  device_id, code, severity, trend, consecutive_days, ...extra,
});

test("rows are grouped by change, worst first, and nothing is cut off", () => {
  const risks = [
    risk("dev-01", "env_fan_fault", "P1", "continuing", 36),
    risk("dev-02", "cpu_high", "P2", "new", 1),
    risk("dev-03", "temperature_abnormal", "P1", "new", 1),
    risk("dev-04", "mem_high", "P2", "continuing", 13),
    risk("dev-05", "mem_high", "P2", "continuing", 14),
    risk("dev-06", "ntp_unsync", "P3", "new", 1),
  ];
  const c = dayChanges({ risks, trend: { available: true } });
  assert.deepEqual(c.groups.new.map((i) => i.row.device_id), ["dev-03", "dev-02"]);
  assert.deepEqual(c.groups.recent.map((i) => i.row.device_id), ["dev-04"]);
  assert.deepEqual(c.groups.long.map((i) => i.row.device_id), ["dev-01", "dev-05"]);
  assert.equal(c.items.length, 5); // P3 is not in this band
  assert.equal(c.devices, 5);
});

test("counts are risk rows, not ports", () => {
  const port = (p, extra = {}) => ({ device_id: "dev-01", code: "alarm_port_down", severity: "P2", port: p, ...extra });
  const c = dayChanges({
    risks: [risk("dev-01", "alarm_port_down", "P2", "continuing", 19, { ports: ["GE1", "GE2", "GE3"] })],
    trend: {
      available: true,
      new: [port("GE2"), port("GE3")],
      continuing: [port("GE1", { consecutive_days: 19 })],
      resolved: [port("GE7"), { ...port("GE1"), device_id: "dev-02" }, { ...port("GE2"), device_id: "dev-02" }],
      counts: { new: 2, continuing: 1, resolved: 3 },
    },
  });
  assert.equal(c.groups.new.length, 0);
  assert.equal(c.groups.long.length, 1);
  assert.equal(c.groups.long[0].addedPorts, 2); // a new port in an old row stays visible
  // dev-01 still has the problem on other ports; dev-02's two ports are one row.
  assert.deepEqual(c.resolved.map((r) => r.device_id), ["dev-02"]);
});

test("unconfirmed risks from trend.unconfirmed stay separate from resolved and count P0-P2 rows", () => {
  const gone = (id, extra = {}) => ({ device_id: id, code: "env_fan_fault", severity: "P1", ...extra });
  const c = dayChanges({
    risks: [],
    trend: {
      available: true,
      resolved: [gone("dev-01"), { ...gone("dev-03"), severity: "P3" }],
      unconfirmed: [
        gone("dev-02", { status: "unconfirmed", reason: "not_collected", reason_label: "未采集" }),
        gone("dev-04", { status: "unconfirmed", reason: "not_evaluated", reason_label: "未评估" }),
        { ...gone("dev-05"), severity: "P3", status: "unconfirmed", reason: "not_evaluated" },
      ],
    },
  });
  assert.deepEqual(c.resolved.map((r) => r.device_id), ["dev-01"]);
  assert.deepEqual(c.unconfirmed.map((r) => r.device_id), ["dev-02", "dev-04"]);
});

test("without a previous report nothing is called new or resolved", () => {
  const c = dayChanges({ risks: [risk("dev-01", "cpu_high", "P2")], trend: { available: false, resolved: [] } });
  assert.equal(c.comparable, false);
  assert.equal(c.groups.undated.length, 1);
  assert.equal(c.groups.new.length, 0);
});

test("missing analysis and missing day counts do not break", () => {
  assert.equal(dayChanges(null).items.length, 0);
  const c = dayChanges({ risks: [risk("dev-01", "cpu_high", "P2", "continuing")], trend: { available: true } });
  assert.equal(c.groups.recent[0].days, null);
});

test("age ticks: 1-3, 4-13, 14-30, over 30 days", () => {
  assert.deepEqual([1, 3, 4, 13, 14, 30, 31].map(ageStep), [1, 1, 2, 2, 3, 3, 4]);
});

test("holds fold a known risk, never a new port, and expired ones come back", () => {
  const row = (device_id, extra = {}) => ({
    device_id, code: "alarm_port_down", severity: "P2", trend: "continuing", consecutive_days: 20, ...extra,
  });
  const hold = (device_id, state) => ({ device_id, code: "alarm_port_down", state });
  const rows = ["dev-01", "dev-02", "dev-03", "dev-04"].map((id) => row(id));
  const c = dayChanges(
    { risks: rows, trend: { available: true, new: [row("dev-02", { port: "GE1" })], continuing: [], resolved: [] } },
    [],
    [hold("dev-01", "active"), hold("dev-02", "active"), hold("dev-03", "expired"), hold("dev-04", "ended")],
  );
  const ids = (list) => list.map((i) => i.row.device_id);
  assert.deepEqual(ids(c.groups.held), ["dev-01"]);
  assert.deepEqual(ids(c.groups.long), ["dev-02", "dev-03", "dev-04"]);
  assert.deepEqual(c.groups.long.map((i) => i.hold?.state ?? null), ["active", "expired", null]);
  assert.equal(c.items.length, 4); // a hold never lowers the count
});

test("LAN-224: a device name leads to its first row, held rows last, hints only on a calm day", () => {
  const rows = [
    risk("dev-01", "cpu_high", "P2", "continuing", 20),
    risk("dev-01", "mem_high", "P2", "new", 1),
    risk("dev-02", "cpu_high", "P2", "continuing", 20),
  ];
  const c = dayChanges({ risks: rows, trend: { available: true } }, [], [
    { device_id: "dev-02", code: "cpu_high", state: "active" },
  ]);
  const hint = { key: "h", kind: "recent", row: risk("dev-09", "ntp_unsync", "P3", "continuing", 3) };
  assert.equal(firstRowOf(c, [hint], "dev-01").row.code, "mem_high");
  assert.equal(firstRowOf(c, [hint], "dev-02").kind, "held");
  assert.equal(firstRowOf(c, [hint], "dev-09"), null); // P3 rows are not listed that day
  assert.equal(firstRowOf(dayChanges(null), [hint], "dev-09").key, "h");
});

test("card names drop the shared start but never become ambiguous", () => {
  const s = shortHosts(["SITE-9F-Access-S5720-28-3", "SITE-A-FW-1", "SITE-8F-Access-S5735-4", "SITE-9F-Access-S5735-4"]);
  assert.equal(s.get("SITE-9F-Access-S5720-28-3"), "…Access-S5720-28-3");
  assert.equal(s.get("SITE-A-FW-1"), "SITE-A-FW-1");
  assert.equal(s.get("SITE-8F-Access-S5735-4"), "…8F-Access-S5735-4");
  assert.equal(s.get("SITE-9F-Access-S5735-4"), "…9F-Access-S5735-4");
  // Same end everywhere: keep the full name rather than show two devices alike.
  const twins = shortHosts(["NORTH-Access-Switch-Room-1", "SOUTH-Access-Switch-Room-1"]);
  assert.equal(new Set(twins.values()).size, 2);
  assert.equal(shortHosts(["averyveryverylongnamewithoutparts"]).get("averyveryverylongnamewithoutparts"), "averyveryverylongnamewithoutparts");
});
