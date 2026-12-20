import assert from "node:assert/strict";
import test from "node:test";
import { auditDetail } from "../src/lib/accounts.ts";
import { dayAfter, editProblem, explained, localToday, registrationDay, showHoldButton, suspendProblem } from "../src/lib/holds.ts";

const row = (detail) => ({ id: 1, at: 0, kind: "hold_updated", actor: "boss", target: "dev-01 fan", ip: "", detail });

test("the registration day is the day on screen, and never a future day", () => {
  assert.equal(registrationDay("2026-12-19", "2026-12-20"), "2026-12-19");
  assert.equal(registrationDay("2026-12-20", "2026-12-20"), "2026-12-20");
  assert.equal(registrationDay("2026-12-21", "2026-12-20"), "2026-12-20");
  assert.equal(registrationDay("nope", "2026-12-20"), "2026-12-20");
  assert.equal(dayAfter("2026-12-31"), "2027-01-01");
  assert.equal(dayAfter("nope"), "");
  assert.equal(localToday(new Date(2026, 0, 2, 23, 30)), "2026-01-02");
});

test("the form refuses a missing reason, a review date that is not later, and a long note", () => {
  const ok = { reason: "等备件", since: "2026-12-20", until: "2026-12-21", note: "" };
  assert.equal(suspendProblem(ok), "");
  assert.equal(suspendProblem({ ...ok, reason: "待备件" }), "请选择原因。");
  assert.equal(suspendProblem({ ...ok, until: "2026-12-20" }), "复核日期须晚于登记日期。");
  assert.equal(suspendProblem({ ...ok, note: "字".repeat(201) }), "备注最多 200 字。");
  assert.equal(editProblem("2026-12-20", "2026-12-21", "风扇"), "");
  assert.equal(editProblem("2026-12-20", "2026-12-20", ""), "复核日期须晚于登记日期。");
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
