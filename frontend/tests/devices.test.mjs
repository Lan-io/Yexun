import assert from "node:assert/strict";
import test from "node:test";
import { deviceNights, filterDevices, markOf, sortDevices, topDevices } from "../src/lib/devices.ts";

const d = (id, more = {}) => ({ device_id: id, hostname: `SITE-A-${id}`, status: "healthy", risk_level: null, risk_codes: [], cpu: null, interfaces: null, ...more });

test("the mark is the report's severity, never a guess", () => {
  assert.equal(markOf(d("a", { status: "collect_failed", risk_level: "P1" })), "P1");
  assert.equal(markOf(d("a", { status: "collect_failed" })), "没采到");
  assert.equal(markOf(d("a", { status: "parse_warning" })), "待确认");
  assert.equal(markOf(d("a", { status: "something new" })), "无数据");
  assert.equal(markOf(d("a")), "正常");
});

test("without a report no device is called well", () => {
  assert.equal(markOf(d("a"), false), "未判定");
  assert.equal(markOf(d("a", { status: "warning", risk_level: "P2" }), false), "未判定");
  assert.equal(markOf(d("a", { status: "collect_failed" }), false), "没采到");
  assert.equal(markOf(d("a", { status: "no_data" }), false), "无数据");
  const axis = ["2026-12-21", "2026-12-22"];
  const cells = [{ date: "2026-12-21", status: "healthy" }, { date: "2026-12-22", status: "healthy" }];
  assert.deepEqual(deviceNights(axis, cells, new Set(["2026-12-21"])), [{ i: 1, k: "gap" }]);
  assert.deepEqual(deviceNights(axis, [cells[0], { date: "2026-12-22", status: "collect_failed" }], new Set(["2026-12-21"])), [{ i: 1, k: "odd" }]);
});

test("unknown readings sort last in both directions", () => {
  const rows = [d("a"), d("b", { cpu: 10 }), d("c", { cpu: 90 })];
  assert.deepEqual(sortDevices(rows, "cpu", -1).map((r) => r.device_id), ["c", "b", "a"]);
  assert.deepEqual(sortDevices(rows, "cpu", 1).map((r) => r.device_id), ["b", "c", "a"]);
});

test("filters combine", () => {
  const rows = [d("a", { role: "core", vendor: "H3C" }), d("b", { role: "core", vendor: "Huawei" }), d("c", { role: "access", vendor: "H3C" })];
  assert.deepEqual(filterDevices(rows, { q: "site", mark: "正常", role: "core", vendor: "H3C" }).map((r) => r.device_id), ["a"]);
});

test("error counters that are zero or missing are not ranked", () => {
  const rows = [d("a", { interfaces: { error_in_sum: 0 } }), d("b", { interfaces: { error_in_sum: 7 } }), d("c")];
  assert.deepEqual(topDevices(rows, "errors").map((r) => [r.card.device_id, r.value]), [["b", 7]]);
});

test("a night without data is a gap, a quiet night draws nothing", () => {
  const axis = ["2026-12-19", "2026-12-20", "2026-12-21", "2026-12-22"];
  const cells = [
    { date: "2026-12-20", status: "healthy" },
    { date: "2026-12-21", status: "parse_warning" },
    { date: "2026-12-22", status: "warning", risk_level: "P2" },
  ];
  assert.deepEqual(deviceNights(axis, cells), [{ i: 0, k: "gap" }, { i: 2, k: "odd" }, { i: 3, k: "P2" }]);
});
