import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { assistView } from "../src/lib/assist.ts";

const payload = (briefing, configured = true) => ({ day: "2026-12-14", label: "AI 解读 · 仅供参考", configured, briefing });

test("an answer shows the label with the model name", () => {
  const v = assistView(payload({ state: "done", last_error: null, summary: "全网正常。", focus: [], commands: [], model: "ornith-1.5-35b-a3b-uncensored-mlx" }));
  assert.equal(v.show, true);
  assert.equal(v.tone, "ai");
  assert.equal(v.head, "AI 解读 · 仅供参考 · ornith-1.5-35b-a3b-uncensored-mlx");
  assert.equal(v.note, "");
});

test("no answer shows the queue state", () => {
  assert.equal(assistView(payload({ state: "queued", last_error: null })).note, "排队中：模型机连上后自动解读");
  assert.equal(assistView(payload({ state: "queued", last_error: null })).tone, "wait");
  assert.match(assistView(payload({ state: "failed", last_error: "x" })).note, /^解读失败/);
  assert.match(assistView(payload({ state: "expired", last_error: null })).note, /^已过期/);
  assert.match(assistView(payload({ state: "none", last_error: null })).note, /^尚未排队/);
});

test("assist not in use on this data root shows nothing", () => {
  assert.equal(assistView(payload({ state: "none", last_error: null }, false)).show, false);
  assert.equal(assistView(null).show, false);
});

test("AI text is never rendered as HTML", () => {
  const raw = readFileSync(new URL("../src/components/AssistNote.tsx", import.meta.url), "utf8");
  const src = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  assert.doesNotMatch(src, /dangerouslySetInnerHTML|innerHTML|marked|markdown/i);
  assert.match(src, /\{b\.summary\}/);
});

test("LAN-193: log triage panel states", async () => {
  const { logsView } = await import("../src/lib/assist.ts");
  const base = payload({ state: "none", last_error: null });
  assert.equal(logsView(base).show, false); // no logs section
  assert.equal(logsView({ ...base, logs: { state: "none", last_error: null } }).show, false); // nothing queued that day
  const q = logsView({ ...base, logs: { state: "queued", last_error: null } });
  assert.equal(q.show, true);
  assert.equal(q.tone, "wait");
  const done = logsView({ ...base, logs: { state: "done", last_error: null, summary: "两类。", groups: [], model: "m" } });
  assert.equal(done.head, "AI 解读 · 仅供参考 · m");
  assert.equal(done.note, "");
  assert.equal(logsView({ ...base, configured: false, logs: { state: "none", last_error: null } }).show, false);
});

test("LAN-193: log panel never renders HTML", () => {
  const raw = readFileSync(new URL("../src/components/AssistLogs.tsx", import.meta.url), "utf8");
  const src = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  assert.doesNotMatch(src, /dangerouslySetInnerHTML|innerHTML|marked|markdown/i);
});
