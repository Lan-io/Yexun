import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { assistView } from "../src/lib/assist.ts";

const payload = (briefing, configured = true) => ({ day: "2026-12-14", label: "AI 解读 · 仅供参考", configured, briefing });

test("an answer shows the label with the model display name", () => {
  const v = assistView(payload({ state: "done", last_error: null, summary: "全网正常。", focus: [], commands: [], model: "本地模型" }));
  assert.equal(v.show, true);
  assert.equal(v.tone, "ai");
  assert.equal(v.head, "AI 解读 · 仅供参考 · 本地模型");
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
  const raw = readFileSync(new URL("../src/next/pages/overview/AiBox.tsx", import.meta.url), "utf8");
  const src = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  assert.doesNotMatch(src, /dangerouslySetInnerHTML|innerHTML|marked|markdown/i);
  assert.match(src, /splitLead\(briefing\.summary\)/);
  assert.match(src, /\{lead\}/);
  assert.match(src, /\{rest\}/);
});

test("LAN-224: the first sentence is the conclusion, nothing is lost or split on a number", async () => {
  const { splitLead } = await import("../src/lib/assist.ts");
  assert.deepEqual(splitLead("全网 22 台正常。先看温度。再看内存。"), { lead: "全网 22 台正常。", rest: "先看温度。再看内存。" });
  assert.deepEqual(splitLead("CPU 85.5%，192.0.2.1 偏高。其余正常"), { lead: "CPU 85.5%，192.0.2.1 偏高。", rest: "其余正常" });
  assert.deepEqual(splitLead("他说“正常。”其余待查。"), { lead: "他说“正常。”", rest: "其余待查。" });
  assert.deepEqual(splitLead("第一行\n第二行"), { lead: "第一行", rest: "第二行" });
  assert.deepEqual(splitLead("没有句号"), { lead: "没有句号", rest: "" });
  assert.deepEqual(splitLead(undefined), { lead: "", rest: "" });
});

test("LAN-224: the commentary is open, only the commands are folded", () => {
  const src = readFileSync(new URL("../src/next/pages/overview/AiBox.tsx", import.meta.url), "utf8");
  assert.equal(src.match(/<details/g).length, 1);
  assert.match(src, /人工登录执行/);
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
  const raw = readFileSync(new URL("../src/next/pages/risks/Alarms.tsx", import.meta.url), "utf8");
  const src = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  assert.doesNotMatch(src, /dangerouslySetInnerHTML|innerHTML|marked|markdown/i);
});

test("LAN-195: config commentary hidden until a config-level host produced it", async () => {
  const { configChangeView, baselineAssistView } = await import("../src/lib/assist.ts");
  const base = { day: "2026-12-14", label: "AI 解读 · 仅供参考", configured: true, briefing: { state: "none", last_error: null } };
  assert.equal(configChangeView(base, "dev-01").show, false);
  assert.equal(baselineAssistView(base).show, false);
  const none = { ...base, config_changes: { "dev-01": { state: "none", last_error: null } }, baseline: { state: "none", last_error: null } };
  assert.equal(configChangeView(none, "dev-01").show, false);
  assert.equal(baselineAssistView(none).show, false);
  const done = {
    ...base,
    config_changes: { "dev-01": { state: "done", last_error: null, summary: "新增一条静态路由。", model: "m", changes: [] } },
    baseline: { state: "done", last_error: null, summary: "集中在管理面。", model: "m", rules: [] },
  };
  assert.deepEqual(configChangeView(done, "dev-01"), { show: true, tone: "ai", head: "AI 解读 · 仅供参考 · m", note: "" });
  assert.equal(configChangeView(done, "dev-02").show, false);
  assert.equal(baselineAssistView(done).tone, "ai");
  const queued = { ...base, config_changes: { "dev-01": { state: "queued", last_error: null } } };
  assert.equal(configChangeView(queued, "dev-01").tone, "wait");
});

test("LAN-195: config commentary renders text only", () => {
  const diffSrc = readFileSync(new URL("../src/next/pages/backups/Difference.tsx", import.meta.url), "utf8");
  const baseSrc = readFileSync(new URL("../src/next/pages/backups/Baseline.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(diffSrc, /dangerouslySetInnerHTML|innerHTML|marked|markdown/i);
  assert.doesNotMatch(baseSrc, /dangerouslySetInnerHTML|innerHTML|marked|markdown/i);
});

test("LAN-199: fault guidance card states", async () => {
  const { faultGuideView, faultGuideKey } = await import("../src/lib/assist.ts");
  const base = { day: "2026-12-14", label: "AI 解读 · 仅供参考", configured: true, briefing: { state: "none", last_error: null } };
  assert.equal(faultGuideKey("dev-01", "alarm_port_down"), "dev-01::alarm_port_down");
  assert.equal(faultGuideView(base, "dev-01", "alarm_port_down").show, false); // never queued
  assert.equal(faultGuideView(null, "dev-01", "x").show, false);
  const card = (g) => ({ ...base, fault_guides: { "dev-01::alarm_port_down": { from_day: "2026-12-14", last_error: null, ...g } } });
  const q = faultGuideView(card({ state: "queued" }), "dev-01", "alarm_port_down");
  assert.deepEqual([q.show, q.tone, q.note], [true, "wait", "排队中：模型机连上后自动解读"]);
  assert.match(faultGuideView(card({ state: "failed", last_error: "x" }), "dev-01", "alarm_port_down").note, /^解读失败/);
  assert.match(faultGuideView(card({ state: "expired" }), "dev-01", "alarm_port_down").note, /^已过期/);
  assert.equal(faultGuideView(card({ state: "none" }), "dev-01", "alarm_port_down").show, false);
  const done = card({ state: "done", causes: ["光模块老化"], steps: ["查看端口状态"], commands: [], model: "m" });
  const v = faultGuideView(done, "dev-01", "alarm_port_down");
  assert.deepEqual([v.show, v.tone, v.head, v.note, v.since], [true, "ai", "AI 解读 · 仅供参考 · m", "", ""]);
  assert.equal(faultGuideView(done, "dev-02", "alarm_port_down").show, false); // other risk row
  // A card made on an earlier day for an unchanged risk says so.
  const older = card({ state: "done", from_day: "2026-12-12", causes: ["a"], steps: ["b"], model: "m" });
  assert.equal(faultGuideView(older, "dev-01", "alarm_port_down").since, "2026-12-12 生成，风险未变");
  // Done without causes or steps (should not happen) is not shown as an answer.
  assert.equal(faultGuideView(card({ state: "done", causes: [], steps: ["b"] }), "dev-01", "alarm_port_down").tone, "muted");
});

test("LAN-199: fault guidance card renders text only and runs nothing", () => {
  const raw = readFileSync(new URL("../src/next/pages/risks/Detail.tsx", import.meta.url), "utf8");
  const src = raw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  assert.doesNotMatch(src, /dangerouslySetInnerHTML|innerHTML|marked|markdown|fetch\(/i);
  assert.match(src, /人工登录执行/);
});

test("LAN-201: the brief's source line follows the commentary", async () => {
  const { briefSource, RULE_SOURCE } = await import("../src/lib/assist.ts");
  assert.equal(RULE_SOURCE, "规则引擎 · 不调用模型");
  const done = payload({ state: "done", last_error: null, summary: "全网正常。", focus: [], commands: [], model: "本地模型" });
  assert.equal(briefSource(done), "规则研判 + 本地模型解读");
  assert.equal(briefSource(payload({ ...done.briefing, model: null })), "规则研判 + 本地模型解读");
  assert.equal(briefSource(payload({ state: "queued", last_error: null })), RULE_SOURCE);
  assert.equal(briefSource(payload({ state: "done", last_error: null, summary: null })), RULE_SOURCE);
  assert.equal(briefSource(payload({ state: "none", last_error: null }, false)), RULE_SOURCE);
  assert.equal(briefSource(null), RULE_SOURCE);
});

test("LAN-201: the overview AiBox uses plain model text and keeps rule output separate", () => {
  const src = readFileSync(new URL("../src/next/pages/overview/AiBox.tsx", import.meta.url), "utf8");
  assert.match(src, /AI 解读 · 仅供参考/);
  assert.doesNotMatch(src, /规则引擎 · 不调用模型/);
});

test("LAN-201: the architecture map shows the daytime assist band, not the recovery coordinator", async () => {
  const { NODES, EDGES } = await import("../src/lib/archmap.ts");
  const ids = new Set(NODES.map((n) => n.id));
  for (const id of ["llm", "assist", "queue", "briefing", "faultcard"]) assert.ok(ids.has(id), id);
  assert.ok(!ids.has("recovery"));
  for (const e of EDGES) assert.ok(ids.has(e.from) && ids.has(e.to), e.id);
  assert.equal(new Set(NODES.map((n) => n.no)).size, NODES.length);
});
