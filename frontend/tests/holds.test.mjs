import assert from "node:assert/strict";
import test from "node:test";
import { auditDetail } from "../src/lib/accounts.ts";
import { addYear, dayAfter, editProblem, explained, localToday, reviewBounds, showHoldButton, suspendProblem } from "../src/lib/holds.ts";

const row = (detail) => ({ id: 1, at: 0, kind: "hold_updated", actor: "boss", target: "dev-01 fan", ip: "", detail });
const today = "2026-12-20";

test("a review date is after today and at most one year", () => {
  assert.equal(dayAfter("2026-12-31"), "2027-01-01");
  assert.equal(dayAfter("nope"), "");
  assert.equal(localToday(new Date(2026, 0, 2, 23, 30)), "2026-01-02");
  assert.equal(addYear(today), "2027-12-20");
  assert.equal(addYear("2024-02-29"), "2025-02-28");
  assert.deepEqual(reviewBounds(today), { min: "2026-12-21", max: "2027-12-20" });
  assert.deepEqual(reviewBounds(today, "2026-12-25"), { min: "2026-12-26", max: "2027-12-20" });
});

test("the form refuses a missing reason, a review date that is not later, and a long note", () => {
  const ok = { reason: "等备件", until: "2026-12-21", note: "" };
  assert.equal(suspendProblem(ok, today), "");
  assert.equal(suspendProblem({ ...ok, reason: "待备件" }, today), "请选择原因。");
  assert.match(suspendProblem({ ...ok, until: today }, today), /今天/);
  assert.match(suspendProblem({ ...ok, until: "2027-12-21" }, today), /一年/);
  assert.equal(suspendProblem({ ...ok, note: "字".repeat(201) }, today), "备注最多 200 字。");
  assert.equal(editProblem("2026-12-01", "2026-12-21", "风扇", today), "");
  assert.match(editProblem("2026-12-01", today, "", today), /今天/);
  assert.match(editProblem("2026-12-25", "2026-12-25", "", today), /登记日期/);
});

test("only an administrator sees 挂起 on a P0–P2 row that is not already held or resolved", () => {
  assert.equal(showHoldButton(true, "new", "P1"), true);
  assert.equal(showHoldButton(true, "recent", "P0"), true);
  assert.equal(showHoldButton(true, "long", "P2"), true);
  assert.equal(showHoldButton(true, "held", "P1"), false);
  assert.equal(showHoldButton(true, "resolved", "P1"), false);
  assert.equal(showHoldButton(true, "new", "P3"), false);
  assert.equal(showHoldButton(false, "new", "P1"), false);
});

test("a server sentence wins, and file errors are kept", () => {
  assert.equal(explained("damaged", "挂起清单文件有问题，未保存，原文件还在", ["第 1 行"]), "挂起清单文件有问题，未保存，原文件还在 第 1 行");
  assert.match(explained("forbidden"), /管理员/);
  const detail = auditDetail(row({
    before: { reason: "等备件", until: "2027-01-01", note: "旧" },
    after: { reason: "等备件", until: "2027-02-01", note: "新" },
  }));
  assert.equal(detail, "等备件 2027-01-01 旧 → 等备件 2027-02-01 新");
  assert.equal(auditDetail(row({ before: { reason: "已报修", until: "2027-03-01", note: "" }, after: null })), "已报修 2027-03-01");
});
