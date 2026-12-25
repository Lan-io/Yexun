import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { baselineRows, baselineSummaryText, lineRef, ruleCounts } from "../src/lib/baseline.ts";

const dev = (device_id, status, hits = []) => ({
  device_id,
  hostname: `H-${device_id}`,
  management_ip: "192.0.2.1",
  vendor: "Huawei",
  status,
  backup_date: status === "checked" ? "2026-12-14" : null,
  hits: hits.map((rule_id) => ({ rule_id, title: rule_id, category: "c", line_nos: [3], lines: ["x"] })),
});

const payload = {
  date: "2026-12-14",
  dataset: { mode: "demo" },
  rules: [
    { id: "a", title: "A", category: "管理面", why: "w", vendors: ["Huawei"] },
    { id: "b", title: "B", category: "管理面", why: "w", vendors: ["H3C"] },
  ],
  devices: [dev("d3", "no_backup"), dev("d1", "checked"), dev("d2", "checked", ["a"]), dev("d4", "checked", ["a", "b"]), dev("d5", "not_covered")],
  summary: { checked: 3, with_hits: 2, hits: 3, no_backup: 1, not_covered: 1 },
  error: null,
};

test("rows: most hits first, then clean, then unchecked with a note", () => {
  const rows = baselineRows(payload, false);
  assert.deepEqual(rows.map((r) => r.device.device_id), ["d4", "d2", "d1", "d3", "d5"]);
  assert.equal(rows[0].note, "");
  assert.equal(rows[3].note, "近 31 天没有备份");
  assert.equal(rows[4].note, "该厂商暂无基线规则");
  assert.deepEqual(baselineRows(payload, true).map((r) => r.device.device_id), ["d4", "d2"]);
  assert.deepEqual(baselineRows(null, false), []);
});

test("rule counts keep rule order and count devices", () => {
  assert.deepEqual(ruleCounts(payload).map((r) => [r.id, r.count]), [["a", 2], ["b", 1]]);
});

test("summary and line reference text", () => {
  assert.equal(baselineSummaryText(payload), "已检查 3 台，2 台有不合规项（共 3 项），1 台无备份，1 台厂商暂无规则");
  assert.equal(lineRef([3, 9]), "第 3、9 行");
  assert.equal(lineRef([]), "缺少该配置");
});

test("baseline panel renders text only, never HTML", () => {
  const src = readFileSync(new URL("../src/next/pages/backups/Baseline.tsx", import.meta.url), "utf8");
  assert.ok(!src.includes("dangerouslySetInnerHTML"));
});
