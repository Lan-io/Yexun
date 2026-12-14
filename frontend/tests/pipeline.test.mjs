import assert from "node:assert/strict";
import test from "node:test";
import { pipelineSummary, stageDue, stageLabel, stageReason, stageTone } from "../src/lib/pipeline.ts";

const row = (stage, due, state, reason = "") => ({
  stage,
  due,
  state,
  reason,
  started_at: null,
  finished_at: null,
  exit_code: null,
  skip_count: 0,
  last_skip_at: null,
  lock_wait_s: null,
  wait_started_at: null,
});

const payload = (level, stages, extra = {}) => ({
  day: "2026-12-12",
  now: "2026-12-12T09:00:00",
  runbook: "docs/ops-windows-recovery.md",
  total: 4,
  available: true,
  reason: null,
  level,
  complete_count: stages.filter((s) => s.state === "complete").length,
  stages,
  ...extra,
});

const done = (stage, due) => row(stage, due, "complete", "batch_complete");

test("all four complete reads 4/4 with no alert", () => {
  const s = pipelineSummary(
    payload("ok", [done("basic", "02:30"), done("standard", "03:30"), done("report", "04:00"), done("registration", "04:15")]),
  );
  assert.equal(s.count, "4/4");
  assert.equal(s.tone, "ok");
  assert.equal(s.headline, "四段均已完成");
  assert.deepEqual(s.problems, []);
});

test("a skipped stage raises the alert bar with its reason, and blocked stages follow", () => {
  const s = pipelineSummary(
    payload("alert", [
      done("basic", "02:30"),
      row("standard", "03:30", "skipped", "pipeline_busy"),
      row("report", "04:00", "blocked", "collection_incomplete"),
      row("registration", "04:15", "blocked", "report_incomplete"),
    ]),
  );
  assert.equal(s.count, "1/4");
  assert.equal(s.tone, "bad");
  assert.equal(s.headline, "有阶段未完成，需人工处置");
  assert.deepEqual(s.problems, [
    "03:30 标准巡检 跳过（锁被占用）",
    "04:00 拂晓简报 受阻（上游采集未完成）",
    "04:15 登记表 · 索引 受阻（上游简报未完成）",
  ]);
});

test("a nonzero exit shows the exit code", () => {
  const r = row("report", "04:00", "failed", "exit_2");
  assert.equal(stageLabel(r), "失败");
  assert.equal(stageReason(r), "退出码 2");
  assert.equal(stageTone(r), "bad");
});

test("an open start is running while young, then ambiguous", () => {
  const running = pipelineSummary(
    payload("pending", [
      row("basic", "02:30", "running", "start_without_exit"),
      row("standard", "03:30", "pending", "not_due"),
      row("report", "04:00", "pending", "not_due"),
      row("registration", "04:15", "pending", "not_due"),
    ]),
  );
  assert.equal(running.tone, "wait");
  assert.equal(running.headline, "基础巡检运行中");
  assert.deepEqual(running.problems, []);
  const stale = row("basic", "02:30", "ambiguous", "start_without_exit");
  assert.equal(stageLabel(stale), "含糊");
  assert.equal(stageReason(stale), "有开始无结束");
});

test("before 02:30 nothing is due and the next stage is named", () => {
  const s = pipelineSummary(
    payload("pending", [
      row("basic", "02:30", "pending", "not_due"),
      row("standard", "03:30", "pending", "not_due"),
      row("report", "04:00", "pending", "not_due"),
      row("registration", "04:15", "pending", "not_due"),
    ]),
  );
  assert.equal(s.count, "0/4");
  assert.equal(s.headline, "下一段 02:30 基础巡检");
  assert.equal(stageLabel(row("basic", "02:30", "pending", "starting")), "待启动");
  assert.equal(stageReason(row("basic", "02:30", "pending", "not_due")), "");
});

test("a missed start is an alert", () => {
  const s = pipelineSummary(
    payload("alert", [
      row("basic", "02:30", "missing", "not_run"),
      row("standard", "03:30", "pending", "not_due"),
      row("report", "04:00", "pending", "not_due"),
      row("registration", "04:15", "pending", "not_due"),
    ]),
  );
  assert.deepEqual(s.problems, ["02:30 基础巡检 未运行（过点未启动）"]);
});

test("demo and log-less roots say no data and never invent a count", () => {
  const demo = pipelineSummary(payload("unavailable", [], { available: false, reason: "demo_root", complete_count: null }));
  assert.equal(demo.count, "—");
  assert.equal(demo.tone, "muted");
  assert.equal(demo.headline, "无数据：演示数据不含日批日志");
  const unreadable = pipelineSummary(payload("unavailable", [], { available: false, reason: "logs_unreadable", complete_count: null }));
  assert.equal(unreadable.tone, "bad");
});

test("an unknown reason code is shown as is", () => {
  assert.equal(stageReason(row("basic", "02:30", "ambiguous", "summary_partial")), "summary_partial");
});

// LAN-186: bounded lock wait and the basic hard limit.

test("a stage waiting for the lock is not an alert", () => {
  const s = pipelineSummary(
    payload("pending", [
      done("basic", "02:30"),
      row("standard", "03:30", "waiting", "lock_wait"),
      row("report", "04:00", "pending", "not_due"),
      row("registration", "04:15", "pending", "not_due"),
    ]),
  );
  assert.equal(s.tone, "wait");
  assert.equal(s.headline, "标准巡检等待上一段释放锁");
  assert.deepEqual(s.problems, []);
  assert.equal(stageTone(row("standard", "03:30", "waiting", "lock_wait")), "wait");
  assert.equal(stageLabel(row("standard", "03:30", "waiting", "lock_wait")), "等锁中");
});

test("completed after a wait shows how long it waited", () => {
  const waited = { ...done("standard", "03:30"), lock_wait_s: 668 };
  assert.equal(stageLabel(waited), "完成 · 等锁 12 分");
  assert.equal(stageLabel({ ...done("report", "04:00"), lock_wait_s: 5 }), "完成 · 等锁 1 分");
  assert.equal(stageLabel(done("basic", "02:30")), "完成");
  assert.equal(stageTone(waited), "ok");
});

test("wait timeout and basic timeout read as their own problems", () => {
  const s = pipelineSummary(
    payload("alert", [
      { ...row("basic", "02:30", "failed", "timeout"), exit_code: 5 },
      row("standard", "03:30", "skipped", "wait_timeout"),
      done("report", "04:00"),
      done("registration", "04:15"),
    ]),
  );
  assert.equal(s.tone, "bad");
  assert.deepEqual(s.problems, ["02:30 基础巡检 超时（已终止，锁已释放）", "03:30 标准巡检 跳过（等锁超时）"]);
  assert.equal(stageReason(row("basic", "02:30", "failed", "exit_5")), "退出码 5");
});

test("sequential mode: later stages are queued behind a slow one, not missed (LAN-196)", () => {
  const p = payload(
    "pending",
    [
      done("basic", "02:30"),
      row("standard", "03:30", "running", "start_without_exit"),
      row("report", "04:00", "pending", "queued"),
      row("registration", "04:15", "pending", "queued"),
    ],
    { mode: "sequential", nightly: { started_at: "2026-12-12T02:30:00", ended_at: null, open: true } },
  );
  const s = pipelineSummary(p);
  assert.equal(s.tone, "wait");
  assert.equal(s.headline, "标准巡检运行中");
  assert.equal(stageLabel(p.stages[2]), "排队中");
  assert.equal(stageTone(p.stages[2]), "wait");
  assert.equal(stageReason(p.stages[2]), "");
  assert.equal(stageDue(p, p.stages[0]), "02:30");
  assert.equal(stageDue(p, p.stages[2]), "随后");
  assert.equal(stageLabel(row("standard", "03:30", "running", "nightly_started")), "启动中");
});

test("sequential mode: next-stage headline has no fixed time, fixed mode keeps it", () => {
  const stages = [done("basic", "02:30"), row("standard", "03:30", "pending", "queued"), row("report", "04:00", "pending", "queued"), row("registration", "04:15", "pending", "queued")];
  assert.equal(pipelineSummary(payload("pending", stages, { mode: "sequential" })).headline, "下一段 标准巡检（顺序执行）");
  assert.equal(pipelineSummary(payload("pending", stages, { mode: "fixed" })).headline, "下一段 03:30 标准巡检");
  assert.equal(stageDue(payload("pending", stages, { mode: "fixed" }), stages[1]), "03:30");
});

test("sequential mode: a failed stage reads without a clock time", () => {
  const p = payload("alert", [done("basic", "02:30"), done("standard", "03:30"), row("report", "04:00", "failed", "exit_2"), done("registration", "04:15")], { mode: "sequential" });
  assert.deepEqual(pipelineSummary(p).problems, ["随后 拂晓简报 失败（退出码 2）"]);
});
