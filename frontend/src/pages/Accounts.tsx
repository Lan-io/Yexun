// LAN-217: accounts and audit, administrators only. The sign-in service checks every request.
import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { QaError, authCall } from "../api/client";
import { Shell } from "../components/Shell";
import { Empty, Loader, PageHead, Panel, SecHead, Seg } from "../components/ui";
import type { Role, Source } from "../lib/access";
import {
  AUDIT_ALERT,
  AUDIT_LABEL,
  ROLE_LABEL,
  SOURCE_LABEL,
  accountState,
  auditDetail,
  auditQuery,
  changesOf,
  personText,
  problemText,
  when,
  type AccountRow,
  type AccountsPayload,
  type AuditPayload,
  type AuditRow,
  type Draft,
} from "../lib/accounts";
import { useDeck } from "../state";

const NEW = "";
const ROLES = (["viewer", "admin"] as Role[]).map((key) => ({ key, label: ROLE_LABEL[key] }));
const ON_OFF = [
  { key: "off", label: "关" },
  { key: "on", label: "开" },
];

function problemOf(error: unknown): string {
  return problemText(error instanceof QaError ? error.failure.code : "network");
}

export default function Accounts() {
  const { access } = useDeck();
  return (
    <Shell crumbs={[{ label: "账号与审计" }]}>
      <div className="page acc-page">
        <PageHead code="08 / ACCOUNTS" title="账号与审计" sub="谁能进驾驶舱、能做什么，以及谁在什么时候做过什么。" />
        {access.admin && access.me ? (
          <Manage own={access.me.username} />
        ) : access.accounts && !access.me ? (
          <Loader text="读取账号" />
        ) : (
          <div className="note">
            <b>看不到这一页</b>
            <span>{access.accounts ? "只有管理员能管理账号和查看审计。" : "这里没有启用个人账号。"}</span>
          </div>
        )}
      </div>
    </Shell>
  );
}

function Manage({ own }: { own: string }) {
  const [data, setData] = useState<AccountsPayload | null>(null);
  const [failed, setFailed] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  const load = useCallback(async () => {
    try {
      setData(await authCall<AccountsPayload>("accounts"));
      setFailed("");
    } catch (error) {
      setFailed(problemOf(error));
    }
    setVersion((v) => v + 1);
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  if (!data) return failed ? <div className="note" data-s="critical"><b>读取失败</b><span>{failed}</span></div> : <Loader text="读取账号" />;
  const account = data.accounts.find((a) => a.username === picked);
  return (
    <>
      <SecHead idx="01" title="账号" en="ACCOUNTS">
        <button type="button" className="btn" onClick={() => setPicked(NEW)}>
          新建账号
        </button>
      </SecHead>
      {failed && <p className="acc-problem" role="alert">{failed}</p>}
      <div className="acc-split" data-open={picked !== null || undefined}>
        <section className="panel">
          <div className="tbl-wrap">
            <table className="tbl acc-tbl">
              <thead>
                <tr>
                  <th>账号</th>
                  <th>状态</th>
                  <th>角色</th>
                  <th>登录方式</th>
                  <th>问答</th>
                  <th>双因素</th>
                  <th>上次登录</th>
                </tr>
              </thead>
              <tbody>
                {data.accounts.map((a) => {
                  const state = accountState(a);
                  return (
                    <tr key={a.username} className="click" data-selected={a.username === picked || undefined} onClick={() => setPicked(a.username)}>
                      <td>
                        <button type="button" className="acc-name" aria-label={`设置 ${a.display_name}`}>
                          <b>{a.display_name}</b>
                          <span className="sub mono">{a.username}{a.username === own ? " · 我" : ""}</span>
                        </button>
                      </td>
                      <td><span className="pill" data-s={state.s}>{state.text}</span></td>
                      <td>{ROLE_LABEL[a.role]}</td>
                      <td>{SOURCE_LABEL[a.source]}</td>
                      <td>{a.can_ask ? "开" : <span className="muted">关</span>}</td>
                      <td>{a.totp_on ? "已开" : <span className="muted">未开</span>}</td>
                      <td className="mono">{when(a.last_login_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
        {picked === NEW && <Create key="new" radius={data.radius} onDone={load} onClose={() => setPicked(null)} />}
        {account && (
          <Edit key={account.username} account={account} radius={data.radius} own={account.username === own} onDone={load} onClose={() => setPicked(null)} />
        )}
      </div>
      <SecHead idx="02" title="审计" en="AUDIT" />
      <Audit accounts={data.accounts} version={version} />
    </>
  );
}

/** Runs one change, then reloads. Says what went wrong or what was done. */
function useChange(onDone: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ text: string; bad: boolean } | null>(null);
  const run = async (action: string, body: Record<string, unknown>, done: string): Promise<boolean> => {
    if (busy) return false;
    setBusy(true);
    setSaid(null);
    try {
      await authCall(action, body);
      setSaid({ text: done, bad: false });
      await onDone();
      return true;
    } catch (error) {
      setSaid({ text: problemOf(error), bad: true });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const note = (
    <p className={said?.bad ? "acc-problem" : "acc-done"} role="status">
      {said?.text}
    </p>
  );
  return { busy, run, note };
}

function Side({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest" });
  }, []);
  return (
    <div ref={box} className="acc-side">
      <Panel title={title} meta={<button type="button" className="btn" onClick={onClose}>关闭</button>}>
        {children}
      </Panel>
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="acc-row" role="group" aria-label={label}>
      <span className="acc-k">{label}</span>
      {children}
    </div>
  );
}

/** RADIUS is offered once it is set up, or when the account already uses it. */
function sources(radius: AccountsPayload["radius"], current: Source) {
  const list: Source[] = radius === "none" && current === "local" ? ["local"] : ["local", "radius"];
  return list.map((key) => ({ key, label: SOURCE_LABEL[key] }));
}

function Create({ radius, onDone, onClose }: { radius: AccountsPayload["radius"]; onDone: () => Promise<void>; onClose: () => void }) {
  const blank = { username: "", display_name: "", role: "viewer" as Role, source: "local" as Source, can_ask: false, password: "" };
  const [form, setForm] = useState(blank);
  const { busy, run, note } = useChange(onDone);
  const set = (part: Partial<typeof blank>) => setForm((f) => ({ ...f, ...part }));
  const local = form.source === "local";
  const submit = async () => {
    const { password, ...rest } = form;
    const body = { ...rest, display_name: form.display_name.trim() || form.username, ...(password ? { password } : {}) };
    if (await run("create", body, `已新建 ${form.username}。`)) setForm(blank);
  };
  return (
    <Side title="新建账号" onClose={onClose}>
      <form
        className="acc-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <label className="acc-row">
          <span className="acc-k">用户名</span>
          <input className="field" value={form.username} maxLength={32} autoComplete="off" autoCapitalize="none" spellCheck={false} onChange={(e) => set({ username: e.target.value.trim() })} />
        </label>
        <label className="acc-row">
          <span className="acc-k">姓名</span>
          <input className="field" value={form.display_name} maxLength={32} autoComplete="off" onChange={(e) => set({ display_name: e.target.value })} />
        </label>
        <Row label="角色"><Seg options={ROLES} value={form.role} onChange={(role) => set({ role })} /></Row>
        <Row label="登录方式"><Seg options={sources(radius, form.source)} value={form.source} onChange={(source) => set({ source })} /></Row>
        <Row label="问答"><Seg options={ON_OFF} value={form.can_ask ? "on" : "off"} onChange={(v) => set({ can_ask: v === "on" })} /></Row>
        <label className="acc-row">
          <span className="acc-k">{local ? "初始密码" : "备用密码"}</span>
          <input className="field" type="password" value={form.password} maxLength={128} autoComplete="new-password" onChange={(e) => set({ password: e.target.value })} />
        </label>
        <p className="acc-hint">
          {local ? "至少 12 个字符。本人第一次登录时必须改掉。" : "可以不填。只在 AAA 没有应答时使用，至少 12 个字符。"}
        </p>
        <button type="submit" className="btn ink" disabled={busy || !form.username || (local && !form.password)}>
          新建
        </button>
        {note}
      </form>
    </Side>
  );
}

function Edit({
  account,
  radius,
  own,
  onDone,
  onClose,
}: {
  account: AccountRow;
  radius: AccountsPayload["radius"];
  own: boolean;
  onDone: () => Promise<void>;
  onClose: () => void;
}) {
  const [edits, setEdits] = useState<Partial<Draft>>({});
  const [password, setPassword] = useState("");
  const { busy, run, note } = useChange(onDone);
  const draft: Draft = { ...account, ...edits };
  const changes = changesOf(account, draft);
  const dirty = Object.keys(changes).length > 0;
  const set = (part: Partial<Draft>) => setEdits((e) => ({ ...e, ...part }));
  const { username } = account;

  const save = async () => {
    if (await run("update", { username, ...changes }, "已保存。")) setEdits({});
  };
  const reset = async () => {
    const done = account.source === "local" ? "密码已重置，本人下次登录必须改掉。" : "备用密码已设置。";
    if (await run("reset-password", { username, password }, done)) setPassword("");
  };
  return (
    <Side title={account.display_name} onClose={onClose}>
      <div className="acc-form">
        <label className="acc-row">
          <span className="acc-k">姓名</span>
          <input className="field" value={draft.display_name} maxLength={32} autoComplete="off" onChange={(e) => set({ display_name: e.target.value })} />
        </label>
        {!own && (
          <>
            <Row label="角色"><Seg options={ROLES} value={draft.role} onChange={(role) => set({ role })} /></Row>
            <Row label="登录方式"><Seg options={sources(radius, account.source)} value={draft.source} onChange={(source) => set({ source })} /></Row>
          </>
        )}
        <Row label="问答"><Seg options={ON_OFF} value={draft.can_ask ? "on" : "off"} onChange={(v) => set({ can_ask: v === "on" })} /></Row>
        {!own && (
          <Row label="账号">
            <Seg options={[{ key: "on", label: "启用" }, { key: "off", label: "停用" }]} value={draft.enabled ? "on" : "off"} onChange={(v) => set({ enabled: v === "on" })} />
          </Row>
        )}
        <p className="acc-hint">
          {own ? "自己的角色、登录方式和停用由另一位管理员改；密码和双因素用左下角的入口。" : "改角色、登录方式或停用后，此人会立即退出登录。"}
        </p>
        <button type="button" className="btn ink" disabled={busy || !dirty} onClick={() => void save()}>
          保存
        </button>
        {!own && (
          <>
            <form
              className="acc-pass"
              onSubmit={(e) => {
                e.preventDefault();
                void reset();
              }}
            >
              <label className="acc-row">
                <span className="acc-k">{account.source === "local" ? "重置密码" : "备用密码"}</span>
                <input className="field" type="password" value={password} maxLength={128} autoComplete="new-password" onChange={(e) => setPassword(e.target.value)} />
              </label>
              <button type="submit" className="btn" disabled={busy || !password}>
                {account.source === "local" ? "重置" : "设置"}
              </button>
            </form>
            <div className="acc-acts">
              {account.locked_until !== null && (
                <button type="button" className="btn" disabled={busy} onClick={() => void run("unlock", { username }, "已解锁。")}>
                  解锁
                </button>
              )}
              {account.sessions > 0 && (
                <Confirm label="踢下线" ask="确认踢下线" busy={busy} onYes={() => void run("kick", { username }, "已踢下线。")} />
              )}
              {account.totp_on && (
                <Confirm label="重置双因素" ask="确认重置双因素" busy={busy} onYes={() => void run("reset-totp", { username }, "双因素已去掉，可以重新绑定。")} />
              )}
              <Confirm
                label="删除账号"
                ask="确认删除，不能恢复"
                busy={busy}
                onYes={() => void run("delete", { username }, "已删除。").then((ok) => ok && onClose())}
              />
            </div>
          </>
        )}
        {note}
      </div>
    </Side>
  );
}

/** Two clicks: the first one only changes the words, and they change back after a while. */
function Confirm({ label, ask, busy, onYes }: { label: string; ask: string; busy: boolean; onYes: () => void }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = window.setTimeout(() => setArmed(false), 5000);
    return () => window.clearTimeout(t);
  }, [armed]);
  return (
    <button
      type="button"
      className={`btn${armed ? " acc-armed" : ""}`}
      disabled={busy}
      onBlur={() => setArmed(false)}
      onClick={() => {
        if (armed) onYes();
        setArmed(!armed);
      }}
    >
      {armed ? ask : label}
    </button>
  );
}

function Audit({ accounts, version }: { accounts: AccountRow[]; version: number }) {
  const [user, setUser] = useState("");
  const [kind, setKind] = useState("");
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [more, setMore] = useState(false);
  const [failed, setFailed] = useState("");
  const asked = useRef(0);

  const load = useCallback(
    async (before?: number) => {
      const turn = ++asked.current; // an answer for an older filter is dropped
      try {
        const page = await authCall<AuditPayload>(auditQuery(user, kind, before));
        if (turn !== asked.current) return;
        setRows((old) => (before === undefined ? page.rows : [...(old ?? []), ...page.rows]));
        setMore(page.more);
        setFailed("");
      } catch (error) {
        if (turn === asked.current) setFailed(problemOf(error));
      }
    },
    [user, kind],
  );
  useEffect(() => {
    void load();
  }, [load, version]);

  return (
    <section className="panel">
      <div className="acc-filter">
        <label>
          <span className="acc-k">人员</span>
          <select className="field" value={user} onChange={(e) => setUser(e.target.value)}>
            <option value="">全部</option>
            {accounts.map((a) => (
              <option key={a.username} value={a.username}>{a.display_name}（{a.username}）</option>
            ))}
            <option value="(unknown)">不存在的用户名</option>
            <option value="(command line)">本机命令行</option>
          </select>
        </label>
        <label>
          <span className="acc-k">事件</span>
          <select className="field" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">全部</option>
            {Object.entries(AUDIT_LABEL).map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
        </label>
        <button type="button" className="btn" onClick={() => void load()}>
          刷新
        </button>
      </div>
      {failed && <p className="acc-problem" role="alert">{failed}</p>}
      {rows === null ? (
        !failed && <Loader text="读取审计" />
      ) : rows.length === 0 ? (
        <Empty title="没有符合条件的记录" />
      ) : (
        <div className="tbl-wrap">
          <table className="tbl compact acc-audit">
            <thead>
              <tr>
                <th>时间</th>
                <th>事件</th>
                <th>操作人</th>
                <th>对象</th>
                <th>地址</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td className="mono">{when(row.at)}</td>
                  <td className={AUDIT_ALERT.has(row.kind) ? "acc-alert" : undefined}>{AUDIT_LABEL[row.kind] ?? row.kind}</td>
                  <td>{personText(row.actor) || "—"}</td>
                  <td className="acc-target">{personText(row.target) || "—"}</td>
                  <td className="mono">{row.ip || "—"}</td>
                  <td>{auditDetail(row) || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="acc-foot">
        <span className="muted">保留最近 180 天。</span>
        {more && rows && (
          <button type="button" className="btn" onClick={() => void load(rows[rows.length - 1].id)}>
            更早的记录
          </button>
        )}
      </div>
    </section>
  );
}
