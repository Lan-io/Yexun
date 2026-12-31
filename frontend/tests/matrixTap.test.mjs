import assert from "node:assert/strict";
import test from "node:test";
import { activateMatrixCell } from "../src/next/lib/matrixTap.ts";

const cell = (over = {}) => ({
  deviceId: "dev-01",
  deviceName: "SITE-A-CORE",
  dateLabel: "12月30日",
  nightIndex: 4,
  night: "p1",
  held: false,
  ...over,
});

test("the first activation selects the night and the same cell opens the device", () => {
  const first = activateMatrixCell(null, cell());
  assert.equal(first.openDevice, false);
  assert.deepEqual(first.pick, { deviceId: "dev-01", nightIndex: 4 });
  assert.equal(first.device, "SITE-A-CORE");
  assert.equal(first.date, "12月30日");
  assert.equal(first.status, "P1");
  assert.equal(first.summary, "SITE-A-CORE，12月30日，P1");

  const second = activateMatrixCell(first.pick, cell());
  assert.equal(second.openDevice, true);
  assert.equal(second.summary, first.summary);
  assert.deepEqual(second.pick, first.pick);
});

test("another cell replaces the summary and does not open the device", () => {
  const current = activateMatrixCell(null, cell()).pick;
  const next = activateMatrixCell(current, cell({ deviceId: "dev-02", deviceName: "SITE-B-EDGE", dateLabel: "12月28日", nightIndex: 2, night: "failed" }));
  assert.equal(next.openDevice, false);
  assert.equal(next.device, "SITE-B-EDGE");
  assert.equal(next.date, "12月28日");
  assert.equal(next.status, "采集失败");
  assert.equal(next.summary, "SITE-B-EDGE，12月28日，采集失败");
  assert.notEqual(next.summary, "SITE-A-CORE，12月30日，P1");
});

test("a night with no sample is no data, not a normal night", () => {
  for (const night of [null, "absent"]) {
    const described = activateMatrixCell(null, cell({ night }));
    assert.equal(described.status, "没有数据");
    assert.match(described.summary, /没有数据/);
    assert.equal(described.summary.includes("正常"), false);
    assert.equal(described.openDevice, false);
  }
  const fine = activateMatrixCell(null, cell({ night: "ok" }));
  assert.equal(fine.status, "正常");
  assert.match(fine.summary, /正常/);
  assert.equal(fine.summary.includes("没有数据"), false);
});
