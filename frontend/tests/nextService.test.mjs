// LAN-248: questions, architecture and accounts of the new cockpit.
import assert from "node:assert/strict";
import test from "node:test";
import { EDGES, layerOf, NODES } from "../src/lib/archmap.ts";
import { auditTime, loginTime, matching, stateOf } from "../src/next/lib/accounts.ts";
import { FOLDER_NOTE, flowsOf, layerOfEdge, LAYERS, nodeOf, pickFor, stagesOf } from "../src/next/lib/arch.ts";
import { sourcesOf, textOf, turnState } from "../src/next/lib/ask.ts";

const at = (iso) => Date.parse(iso) / 1000;
const NOW = at("2026-12-24T04:00:00+08:00");
const row = (over = {}) => ({
  username: "duty1",
  display_name: "值班一",
  role: "viewer",
  source: "local",
  can_ask: false,
  enabled: true,
  has_password: true,
  must_change: false,
  totp_on: false,
  created_at: 0,
  last_login_at: null,
  locked_until: null,
  sessions: 0,
  ...over,
});

test("times are Taipei wherever the browser is, with the year only when it is another one", () => {
  for (const zone of ["America/New_York", "Asia/Taipei", "UTC"]) {
    process.env.TZ = zone;
    assert.equal(auditTime(at("2026-12-23T16:20:11Z"), NOW), "12-24 00:20:11");
    assert.equal(auditTime(at("2025-12-31T15:59:59Z"), NOW), "2025-12-31 23:59:59");
    assert.equal(auditTime(at("2025-12-31T16:00:00Z"), NOW), "01-01 00:00:00");
    assert.equal(loginTime(at("2026-12-22T23:41:00Z"), NOW), "12月23日 07:41");
    assert.equal(loginTime(at("2025-11-30T01:12:00Z"), NOW), "2025年11月30日 09:12");
  }
  assert.equal(loginTime(null, NOW), "从未");
});

test("only what somebody must act on stands out in the account table", () => {
  assert.deepEqual(stateOf(row()), { text: "正常" });
  assert.deepEqual(stateOf(row({ sessions: 2 })), { text: "在线" });
  assert.deepEqual(stateOf(row({ locked_until: NOW })), { text: "已锁定", tone: "bad" });
  assert.deepEqual(stateOf(row({ must_change: true })), { text: "待改密码", tone: "bad" });
  assert.deepEqual(stateOf(row({ enabled: false, locked_until: NOW })), { text: "已停用", tone: "end" });
});

test("accounts are found by name or user name", () => {
  const all = [row(), row({ username: "Admin2", display_name: "管理员二" })];
  assert.equal(matching(all, "").length, 2);
  assert.deepEqual(matching(all, " admin ").map((a) => a.username), ["Admin2"]);
  assert.deepEqual(matching(all, "值班").map((a) => a.username), ["duty1"]);
  assert.equal(matching(all, "nobody").length, 0);
});

const answer = (status, over = {}) => ({ status, code: "", text: "", sources: [], commands: [], day: null, ...over });

test("every state of a question has a word, and trouble is told apart from no answer", () => {
  const done = (status) => turnState({ key: 1, question: "", state: "done", answer: answer(status) });
  assert.deepEqual(turnState({ key: 1, question: "", state: "sending" }), { text: "排队中", tone: undefined, busy: true });
  assert.deepEqual(turnState({ key: 1, question: "", state: "queued" }), { text: "排队中", tone: undefined, busy: true });
  assert.deepEqual(turnState({ key: 1, question: "", state: "thinking" }), { text: "思考中", tone: undefined, busy: true });
  assert.deepEqual(turnState({ key: 1, question: "", state: "lost" }), { text: "未完成", tone: "bad", busy: false });
  assert.deepEqual(done("answered"), { text: "已回答", tone: undefined, busy: false });
  assert.deepEqual(done("refused"), { text: "不回答", tone: "end", busy: false });
  assert.deepEqual(done("no_data"), { text: "无数据", tone: "end", busy: false });
  assert.equal(done("uncertain").text, "答不准");
  assert.deepEqual(done("offline"), { text: "本地模型不在线", tone: "bad", busy: false });
  assert.equal(done("unavailable").tone, "bad");
});

test("a source is named once, with every place it was read", () => {
  const sources = [
    { title: "拂晓简报", kind: "day", ref: "a.json" },
    { title: "平台文档", kind: "doc", ref: "docs/profiles.md" },
    { title: "拂晓简报", kind: "day", ref: "b.json" },
  ];
  assert.deepEqual(sourcesOf(answer("answered", { sources })), [
    { title: "拂晓简报", refs: "a.json，b.json" },
    { title: "平台文档", refs: "docs/profiles.md" },
  ]);
});

test("「无数据」 is said once", () => {
  assert.equal(textOf(answer("no_data", { text: "无数据：平台里没有查到能回答这个问题的资料。" })), "平台里没有查到能回答这个问题的资料。");
  assert.equal(textOf(answer("answered", { text: "无数据：照原样" })), "无数据：照原样");
});

test("LAN-218 / LAN-219: the map no longer speaks of a gate code or passcode on aiom", () => {
  assert.equal(nodeOf("entry").title, "登录 + nginx");
  for (const id of ["entry", "qa"]) assert.doesNotMatch(JSON.stringify(nodeOf(id)), /门禁|口令/, id);
  assert.match(nodeOf("qa").role, /按账号开通/);
});

test("every line belongs to one part, and a filter always leaves a component selected inside it", () => {
  assert.equal(layerOfEdge(EDGES.find((e) => e.id === "e-storage-assist")), "ai");
  assert.equal(layerOfEdge(EDGES.find((e) => e.id === "e-briefing-api")), "ai");
  assert.equal(layerOfEdge(EDGES.find((e) => e.id === "e-api-cloud")), "demo");
  assert.equal(layerOfEdge(EDGES.find((e) => e.id === "e-parsers-storage")), "main");
  for (const [layer] of LAYERS) {
    for (const { id } of NODES) assert.equal(layerOf(nodeOf(pickFor(layer, id))), layer);
    const inside = NODES.find((n) => layerOf(n) === layer).id;
    assert.equal(pickFor(layer, inside), inside);
  }
  assert.equal(pickFor("", "qa"), "qa");
});

test("what a component is joined to matches the lines drawn", () => {
  assert.deepEqual(flowsOf("storage"), {
    from: ["采集编排", "厂商解析器"],
    to: ["规则引擎", "登记表", "驾驶舱索引", "AI-OM-assist", "问答服务", "脱敏数据集"],
    both: [],
  });
  assert.deepEqual(flowsOf("qa"), { from: ["文件真源"], to: [], both: ["驾驶舱前端", "本地模型"] });
  for (const { id } of NODES) {
    const { from, to, both } = flowsOf(id);
    assert.equal(from.length + to.length + both.length, EDGES.filter((e) => e.from === id || e.to === id).length, id);
  }
});

test("the list for phones holds every component once, and folder notes name real folders", () => {
  const listed = LAYERS.flatMap(([layer]) => stagesOf(layer).flatMap((group) => group.nodes.map((n) => n.id)));
  assert.deepEqual([...listed].sort(), NODES.map((n) => n.id).sort());
  assert.deepEqual(stagesOf("main").at(-1).nodes.map((n) => n.id), ["index", "api", "entry", "spa"]);
  const folders = nodeOf("storage").lines.map(([folder]) => folder);
  for (const folder of Object.keys(FOLDER_NOTE)) assert.ok(folders.includes(folder), folder);
});
