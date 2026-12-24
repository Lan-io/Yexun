// LAN-248: questions and accounts of the new cockpit.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import { commandName, memberValue, sensorStatus } from "../src/next/lib/device.ts";
import { kindName, vendorName } from "../src/next/lib/find.ts";
import { partState, portState } from "../src/next/lib/panel.ts";
import { auditTarget, auditTime, loginTime, matching, stateOf } from "../src/next/lib/accounts.ts";
import { nodeOf } from "../src/next/lib/arch.ts";
import { sourcesOf, textOf, turnState } from "../src/next/lib/ask.ts";
import { idleSeconds } from "../src/lib/idle.ts";
import { CODE_LABEL, codeLabel, roleLabel, typeLabel } from "../src/lib/status.ts";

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

test("a hold in the audit names the device and the problem as the risk page does", () => {
  const devices = [{ device_id: "dev-07", hostname: "SITE-B-Access-07", management_ip: "192.0.2.7" }];
  const target = (kind, text) => auditTarget({ kind, target: text, detail: {} }, devices);
  assert.equal(target("hold_created", "dev-07 env_fan_fault"), "SITE-B-Access-07（192.0.2.7） 风扇故障");
  assert.equal(target("hold_restored", "dev-07 alarm_optical_rx_low"), "SITE-B-Access-07（192.0.2.7） 收光偏低");
  // Nobody knows the device or the code any more: kept as stored.
  assert.equal(target("hold_updated", "dev-99 ntp_unsync"), "dev-99 NTP 未同步");
  assert.equal(target("hold_updated", "dev-07 brand_new"), "SITE-B-Access-07（192.0.2.7） brand_new");
  assert.equal(target("assist_run", "AI-OM-assist"), "计划任务 AI-OM-assist");
  assert.equal(target("login_fail", "(unknown)"), "不存在的用户名");
});

test("every risk code the nightly report can write has a Chinese name", () => {
  const read = (name) => readFileSync(new URL(`../../src/aion/analysis/${name}.py`, import.meta.url), "utf8");
  const kinds = [...read("alarm_text").match(/_KIND_COPY[^=]*= \{([\s\S]*?)\n\}/)[1].matchAll(/^ {4}"(\w+)": \{/gm)].map((m) => `alarm_${m[1]}`);
  const fixed = ["risk_engine", "load_day"].flatMap((name) => [...read(name).matchAll(/\bcode="(\w+)"/g)].map((m) => m[1]));
  assert.ok(kinds.length >= 9 && fixed.length >= 10);
  assert.deepEqual([...kinds, ...fixed].filter((code) => !CODE_LABEL[code]), []);
});

test("a download in the audit names the file and its day (LAN-234)", () => {
  const devices = [{ device_id: "dev-07", hostname: "SITE-B-Access-07", management_ip: "192.0.2.7" }];
  const target = (text, detail = {}) => auditTarget({ kind: "export", target: text, detail }, devices, NOW);
  assert.equal(target("/export/daily_inspection.html?date=2026-12-22"), "拂晓简报 12月22日");
  assert.equal(target("/export/registration.xlsx?date=2025-12-31"), "登记表 2025年12月31日");
  assert.equal(target("/export/backup/2026-12-22/dev-07.cfg"), "SITE-B-Access-07（192.0.2.7） 配置备份 12月22日");
  assert.equal(target("/export/backup/2026-12-22/dev-99.cfg"), "dev-99 配置备份 12月22日");
  // Written before the day was kept, or asked for with a day that is none.
  assert.equal(target("/export/registration.xlsx"), "登记表，没有记日期");
  assert.equal(target("/export/registration.xlsx", { bad_date: true }), "登记表，日期不对");
  assert.equal(target("/registration.xlsx"), "/registration.xlsx");
  assert.equal(target("/export/other.zip?date=2026-12-22"), "/export/other.zip?date=2026-12-22");
  assert.equal(auditTarget({ kind: "export_denied", target: "/export/registration.xlsx?date=2026-12-22", detail: {} }, [], NOW), "登记表 12月22日");
});

test("a word from outside that every object knows is shown as it was written", () => {
  for (const word of ["constructor", "toString", "valueOf", "hasOwnProperty", "__proto__"]) {
    const asked = `/export/${word}`;
    assert.equal(auditTarget({ kind: "askeddenied", target: asked, detail: {} }, [], NOW), asked);
    assert.equal(auditTarget({ kind: "export", target: `${asked}?date=2026-12-22`, detail: {} }, [], NOW), `${asked}?date=2026-12-22`);
    assert.equal(auditTarget({ kind: "hold_add", target: `dev-07 ${word}`, detail: {} }, [], NOW), `dev-07 ${word}`);
    assert.equal(codeLabel(word), word);
    assert.equal(typeLabel(word), word);
    assert.equal(roleLabel(word), word);
    assert.equal(vendorName(word), word);
    assert.equal(kindName({ role: word, device_type: word }), word);
    assert.equal(sensorStatus(word), word);
    assert.equal(commandName(word), word);
    assert.equal(memberValue("role", word), word);
    assert.equal(portState(word), "other");
    assert.deepEqual(partState({ state: word }), { text: word, state: "plain" });
  }
});

test("LAN-235: every request says how long ago the person did something", () => {
  const at = (wall, page = wall) => ({ wall, page });
  assert.equal(idleSeconds(at(7_201_999), at(1_000)), 7200);
  assert.equal(idleSeconds(at(1_000), at(1_000)), 0);
  assert.equal(idleSeconds(at(-9_000_000, 61_000), at(0, 0)), 61, "the clock was set back");
  assert.equal(idleSeconds(at(3_600_000, 5_000), at(0, 0)), 3600, "the computer slept");
  // Both cockpits ask through one file; a request that forgets the header would count as something done.
  const files = readdirSync(new URL("../src", import.meta.url), { recursive: true }).filter((name) => /\.tsx?$/.test(name));
  const asking = files.flatMap((name) => [...readFileSync(new URL(`../src/${name.replaceAll("\\", "/")}`, import.meta.url), "utf8").matchAll(/\bfetch\((?:[^;]|;(?!\n))*?headers: \{[^\n]*|\bfetch\(|XMLHttpRequest|sendBeacon|EventSource/g)].map((hit) => [name.replaceAll("\\", "/"), hit[0]]));
  assert.deepEqual(asking.map(([name]) => name), ["api/client.ts", "api/client.ts"]);
  for (const [, call] of asking) assert.match(call, /\.\.\.idleHeader\(\)/);
});

test("LAN-236: the numbers and services on the map are those of the back end", () => {
  const read = (path) => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");
  const policy = read("src/aion/auth/store.py");
  const value = (name) => {
    const [, sum] = new RegExp(`^ {4}${name}: int = ([\\d *]+)`, "m").exec(policy);
    return sum.split("*").reduce((total, part) => total * Number(part), 1);
  };
  const { role } = nodeOf("entry");
  assert.ok(role.includes(`${value("fail_window_s") / 3600} 小时内连错 ${value("user_max_fails")} 次锁 ${value("user_lock_s") / 60} 分钟`), role);
  assert.ok(role.includes(`管理员登录最长 ${value("session_s") / 3600} 小时`) && role.includes(`${value("idle_s") / 3600} 小时没有操作`), role);
  const port = /^DEFAULT_PORT = (\d+)/m;
  assert.ok(role.includes(`:${port.exec(read("src/aion/auth/service.py"))[1]}`), "sign-in service");
  assert.ok(nodeOf("qa").role.includes(`:${/127\.0\.0\.1:(\d+)/.exec(read("deploy/aiom/setup_qa.ps1").match(/.*embed.*127\.0\.0\.1:\d+.*/i)[0])[1]}`), "embedding service");
});
