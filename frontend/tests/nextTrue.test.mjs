// LAN-261: what the first full test of the new cockpit found.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { problemText } from "../src/lib/accounts.ts";
import { askProblem, loginProblem, statusProblem } from "../src/lib/ask.ts";
import { assistView } from "../src/lib/assist.ts";
import { startProblem } from "../src/lib/assistRun.ts";
import { Behind } from "../src/lib/behind.ts";
import { clockText } from "../src/next/lib/dates.ts";
import { EXTRA } from "../src/next/lib/history.ts";
import { explained } from "../src/lib/holds.ts";
import { newcomers } from "../src/next/lib/nights.ts";
import { buildOverview, inGroup, missedText } from "../src/next/lib/overview.ts";
import { statusText } from "../src/next/lib/wording.ts";

test("an open page is as old as its oldest figures, and says nothing once all are new again", () => {
  const behind = new Behind();
  const heard = [];
  const leave = behind.subscribe(() => heard.push(behind.since()));
  const [fleet, days] = [{}, {}];
  assert.equal(behind.since(), null);
  behind.add(fleet, 2000);
  behind.add(days, 1000);
  behind.add(days, 1000); // the next failure changes nothing: no second word of it
  behind.drop(days);
  behind.drop(fleet);
  behind.drop(fleet);
  assert.deepEqual(heard, [2000, 1000, 2000, null]);
  leave();
  behind.add(fleet, 3000);
  assert.equal(heard.length, 4);
});

test("the time of old figures is Taipei time, with the date once that is over", () => {
  const at = Date.parse("2026-12-24T15:58:00Z");
  assert.equal(clockText(at, new Date("2026-12-24T15:59:00Z")), "23:58");
  assert.equal(clockText(at, new Date("2026-12-24T16:10:00Z")), "12月24日 23:58");
  assert.equal(clockText(Date.parse("2026-12-24T16:05:00Z"), new Date("2026-12-24T17:00:00Z")), "00:05");
});

test("a refused request is told in Chinese, without its code", () => {
  for (const status of [400, 401, 403, 404, 405, 408, 429, 500, 502, 503, 504, 599]) {
    assert.match(statusText(status), /^[\u4e00-\u9fff，]+$/, String(status));
  }
  assert.equal(statusText(429), "请求太频繁，请稍后再试");
  assert.equal(statusText(500), "驾驶舱服务出错");
  assert.notEqual(statusText(503), statusText(500));
});

const row = (device_id, ...states) => ({ seen_before: false, device_id, hostname: device_id, cells: states.map((status, i) => ({ date: `2026-12-2${i}`, status })) });
const seen = (...devices) => [...newcomers({ matrix: { dates: [], devices } })];

test("a device that was never collected yet is new, not missed", () => {
  assert.deepEqual(seen(row("old", "healthy", "not_run"), row("new", "no_data", "not_run")), ["new"]);
  assert.deepEqual(seen(row("a", "healthy", "warning"), row("b", "not_run", "collect_failed")), [], "tried and failed is a record");
  assert.deepEqual(seen(row("a", "no_data", "not_run"), row("b", "no_data", "not_run")), [], "nobody was collected: that is no news of one device");
  assert.deepEqual([...newcomers(null)], []);
  const long = { ...row("long", "not_run", "not_run"), seen_before: true };
  assert.deepEqual(seen(row("a", "healthy", "healthy"), long), [], "collected before these nights: missed, not new");
  const unsaid = { ...row("unsaid", "not_run", "not_run"), seen_before: undefined };
  assert.deepEqual(seen(row("a", "healthy", "healthy"), unsaid), [], "new only when that is known");
});

const card = (device_id, status, extra = {}) => ({
  device_id, hostname: device_id, management_ip: "192.0.2.1", status, data_present: status !== "not_run", collect: {}, ...extra,
});
const fleet = (analysis = null) => ({
  date: "2026-12-23", day: { counts: {} }, analysis, holds: { items: [], errors: [] },
  devices: [card("a", "healthy"), card("b", "not_run"), card("c", "not_run"), card("d", "not_run", { enabled: false })],
});

test("the overview counts what was due that night and names the new device", () => {
  const plain = buildOverview(fleet(), "昨夜");
  assert.deepEqual([plain.collected, plain.total], [1, 3]);
  const view = buildOverview(fleet(), "昨夜", new Set(["c", "d"]));
  assert.deepEqual([view.collected, view.total], [1, 2], "a device switched off was never counted, so it is not taken off twice");
  assert.equal(view.rows.length, plain.rows.length, "it stays in the list");
  const byId = Object.fromEntries(view.rows.map((r) => [r.id, r]));
  assert.equal(byId.c.note, "还没有采集过这台设备");
  assert.equal(missedText(byId.c, false), "还没有采集过这台设备。");
  assert.equal(missedText(byId.b, false), "当夜没有巡检这台设备，风险未评定。");
  assert.equal(byId.d.waits, false);
  assert.equal(buildOverview(fleet(), "昨夜", new Set(["a"])).total, 3, "one with data is not new, whatever the nights say");
  assert.ok(["hot", "held", "watch", "ok"].every((group) => Array.isArray(inGroup(view, group))));
});

test("history counts new risks like the list of risks, not like the ports of the report", () => {
  const extra = EXTRA.find((item) => item.name === "较前日新增");
  assert.equal(extra.value({ new_risks: 2, trend_counts: { new: 5 } }), 2);
  assert.equal(extra.value({ new_risks: null, trend_counts: { new: 0 } }), null);
});

test("an answer that failed is tried again on the next run, not when the model machine comes back", () => {
  const note = (daily) => assistView({ day: "2026-12-23", label: "", configured: true, briefing: daily }).note;
  assert.equal(note({ state: "queued", last_error: null }), "排队中：模型机连上后自动解读");
  assert.equal(note({ state: "queued", last_error: "command not allowed" }), "上次没有成功，下次运行时再解读");
});

test("the sign-in page is told which page was asked for, wherever a session ends", () => {
  const client = readFileSync(new URL("../src/api/client.ts", import.meta.url), "utf8");
  assert.equal((client.match(/location\.assign\(/g) ?? []).length, 1);
  assert.match(client, /_gate\/\?to=\$\{window\.location\.pathname\}\$\{window\.location\.search\}/);
});

test("too many requests are told in the same words everywhere (LAN-262)", () => {
  const wanted = "请求太频繁，请稍后再试。";
  const failure = { status: 429, code: "too_many" }; // what client.ts makes of a 429 of nginx, which is a page
  for (const said of [explained(failure.code), problemText(failure.code), startProblem(failure.code), askProblem(failure), loginProblem(failure), statusProblem(failure)]) {
    assert.equal(said, wanted);
  }
  assert.equal(`${statusText(429)}。`, wanted);
  assert.match(askProblem({ status: 429, code: "rate" }), /问得太快/, "the Q&A service's own limit keeps its words");
  assert.match(statusProblem({ status: 502, code: "http_error" }), /没有响应/);
  const client = readFileSync(new URL("../src/api/client.ts", import.meta.url), "utf8");
  assert.match(client, /data\?\.error \?\? \(res\.status === 429 \? "too_many" : "http_error"\)/);
});
