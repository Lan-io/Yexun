import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { EXAMPLES, MAX_QUESTION, askProblem, isModelText, loginProblem, pageMode, turnBadge } from "../src/lib/ask.ts";

const status = (over = {}) => ({ enabled: true, passcode_required: true, passcode_set: true, signed_in: false, model_online: null, ...over });
const turn = (over = {}) => ({ key: 1, question: "q", state: "queued", ...over });
const done = (s) => turn({ state: "done", answer: { status: s, code: s, text: "t", sources: [], commands: [], day: null } });

test("page mode follows the service state", () => {
  assert.equal(pageMode(null, false), "loading");
  assert.equal(pageMode(null, true), "off");
  assert.equal(pageMode(status({ enabled: false }), false), "off");
  assert.equal(pageMode(status({ passcode_set: false }), false), "no_passcode");
  assert.equal(pageMode(status(), false), "login");
  assert.equal(pageMode(status({ signed_in: true }), false), "ready");
  assert.equal(pageMode(status({ signed_in: true }), true), "off");
  const byAccount = { accounts: true, passcode_required: false };
  assert.equal(pageMode(status(byAccount), false), "not_allowed");
  assert.equal(pageMode(status({ ...byAccount, signed_in: true }), false), "ready");
});

test("every turn state has its own words", () => {
  assert.equal(turnBadge(turn({ state: "sending" })).text, "排队中");
  assert.equal(turnBadge(turn()).text, "排队中");
  assert.equal(turnBadge(turn({ state: "thinking" })).text, "思考中");
  assert.equal(turnBadge(turn({ state: "lost" })).busy, false);
  const words = ["answered", "refused", "no_data", "uncertain", "offline", "unavailable"].map((s) => turnBadge(done(s)));
  assert.deepEqual(words.map((b) => b.text), ["已回答", "不回答", "无数据", "答不准", "本地模型不在线", "暂不可用"]);
  assert.ok(words.every((b) => !b.busy));
});

test("only a model-written answer carries the AI label", () => {
  assert.equal(isModelText(done("answered")), true);
  for (const s of ["refused", "no_data", "uncertain", "offline"]) assert.equal(isModelText(done(s)), false);
});

test("problems are explained", () => {
  assert.match(loginProblem({ status: 403, code: "wrong", remaining: 3 }), /3 次/);
  assert.match(loginProblem({ status: 403, code: "locked" }), /锁定/);
  assert.match(askProblem({ status: 403, code: "passcode_required" }), /口令/);
  assert.match(askProblem({ status: 403, code: "ask_off" }), /管理员/);
  assert.match(askProblem({ status: 429, code: "pending" }), /没答完/);
  assert.match(askProblem({ status: 404, code: "unknown_id" }), /重启/);
  assert.match(askProblem({ status: 0, code: "network" }), /没有响应/);
});

test("answers are text nodes and examples fit the limit", () => {
  const page = readFileSync(new URL("../src/next/pages/Ask.tsx", import.meta.url), "utf8");
  assert.ok(!page.includes("dangerouslySetInnerHTML") && !page.includes("innerHTML"));
  assert.ok(EXAMPLES.every((q) => q.length <= MAX_QUESTION));
});
