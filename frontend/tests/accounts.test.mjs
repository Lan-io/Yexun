import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { accessOf } from "../src/lib/access.ts";
import { AUDIT_LABEL, accountState, auditDetail, auditQuery, changesOf, personText, problemText } from "../src/lib/accounts.ts";

const me = (role) => ({ username: "ann", display_name: "小安", role, source: "local", can_ask: false, totp_on: false });
const account = (over = {}) => ({
  username: "ann", display_name: "小安", role: "viewer", source: "local", can_ask: false, enabled: true, has_password: true,
  must_change: false, totp_on: false, created_at: 0, last_login_at: null, locked_until: null, sessions: 0, ...over,
});
const row = (detail, over = {}) => ({ id: 1, at: 0, kind: "login_fail", actor: "", target: "", ip: "", detail, ...over });

test("only an administrator is offered downloads once accounts are in use", () => {
  assert.equal(accessOf("accounts", true, me("viewer")).canDownload, false);
  assert.equal(accessOf("accounts", true, me("admin")).canDownload, true);
  assert.equal(accessOf("accounts", true, null).canDownload, false);
  assert.equal(accessOf("accounts", true, me("viewer")).admin, false);
});

test("without personal accounts everything stays as it was", () => {
  for (const mode of ["", "1"]) {
    const access = accessOf(mode, true, null);
    assert.deepEqual([access.canDownload, access.admin, access.accounts, access.me], [true, false, false, null]);
    assert.equal(accessOf(mode, true, me("admin")).admin, false);
  }
  assert.equal(accessOf("", false, null).canDownload, false);
});

test("the labels cover exactly the audit kinds of the service", () => {
  const store = readFileSync(new URL("../../src/aion/auth/store.py", import.meta.url), "utf8");
  const block = /AUDIT_KINDS = \(([\s\S]*?)\n\)/.exec(store)[1];
  const kinds = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
  assert.ok(kinds.length > 10);
  assert.deepEqual(Object.keys(AUDIT_LABEL).sort(), kinds.sort());
});

test("the most pressing account state wins", () => {
  assert.equal(accountState(account({ enabled: false, locked_until: 9 })).text, "已停用");
  assert.equal(accountState(account({ locked_until: 9, sessions: 2 })).text, "已锁定");
  assert.equal(accountState(account({ must_change: true })).text, "待改密码");
  assert.equal(accountState(account({ must_change: true, source: "radius" })).text, "正常");
  assert.equal(accountState(account({ sessions: 1 })).text, "在线");
});

test("only changed fields are sent", () => {
  assert.deepEqual(changesOf(account(), { ...account(), role: "admin" }), { role: "admin" });
  assert.deepEqual(changesOf(account(), account()), {});
});

test("audit words", () => {
  assert.equal(auditDetail(row({ factor: "password" })), "密码错误或账号不可用");
  assert.equal(auditDetail(row({ factor: "password", radius: "down timeout" })), "AAA 没有应答");
  assert.equal(auditDetail(row({ seconds: 900 })), "15 分钟");
  assert.equal(auditDetail(row({ enabled: 0, can_ask: 1 })), "问答：开 · 停用");
  assert.equal(auditDetail(row({ something: "new" })), "");
  assert.equal(personText("(unknown)"), "不存在的用户名");
  assert.equal(auditQuery("a b", "", 7), "audit?user=a+b&before=7");
  assert.equal(auditQuery("", ""), "audit");
  assert.ok(problemText("never heard of").length > 0);
});

test("every download link asks first", () => {
  for (const name of ["next/Shell", "next/pages/History", "next/pages/Backups", "next/pages/backups/Difference"]) {
    assert.match(readFileSync(new URL(`../src/${name}.tsx`, import.meta.url), "utf8"), /canDownload/);
  }
});
