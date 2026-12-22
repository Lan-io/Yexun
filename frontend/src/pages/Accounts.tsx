// LAN-217: accounts and audit, administrators only. The sign-in service checks every request.
import { useCallback, useEffect, useRef, useState } from "react";
import { QaError, authCall } from "../api/client";
import { Back, Confirm, Field } from "../components/Form";
import { Seg } from "../components/Seg";
import { Sheet, useNarrow } from "../components/Sheet";
import { Shell } from "../components/Shell";
import { Sky } from "../components/Sky";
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
import { useWidth } from "../lib/useWidth";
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
      {access.admin && access.me ? (
        <Manage own={access.me.username} />
      ) : (
        <div className="yx-state">
          <h1>{access.accounts && !access.me ? "正在读取账号" : "这一页只给管理员看"}</h1>
          {!access.accounts && <p>这里没有启用个人账号。</p>}
        </div>
      )}
    </Shell>
  );
}

function Manage({ own }: { own: string }) {
  const narrow = useNarrow();
  const [data, setData] = useState<AccountsPayload | null>(null);
  const [failed, setFailed] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  // The newest rows, whatever the filter of the table says.
  const [recent, setRecent] = useState<AuditRow[] | null>(null);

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

  if (!data) {
    return (
      <div className="yx-state" role={failed ? "alert" : "status"}>
        <h1>{failed ? "账号没有读到" : "正在读取账号"}</h1>
        {failed && (
          <>
            <p>{failed}</p>
            <button type="button" className="yx-btn" onClick={() => void load()}>
              重试
            </button>
          </>
        )}
      </div>
    );
  }
  const { accounts, radius } = data;
  const account = accounts.find((a) => a.username === picked);
  const close = () => setPicked(null);
  const side =
    picked === NEW ? (
      <Create key="new" radius={radius} onDone={load} onClose={close} />
    ) : account ? (
      <Edit key={account.username} account={account} radius={radius} own={account.username === own} onDone={load} onClose={close} />
    ) : null;
  const alerts = <Alerts rows={recent} />;

  return (
    <div className="yx-today">
      <div className="yx-left">
        <Sky title={`账号与审计，${accounts.length} 个账号，${accounts.filter((a) => a.sessions > 0).length} 个已登录`}>
          <Rooms accounts={accounts} picked={picked} onPick={setPicked} />
        </Sky>
        {failed && (
          <p className="yx-problem yx-gap" role="alert">
            {failed}
          </p>
        )}
        <div className="yx-span">
          <h2>账号</h2>
          <button type="button" className="yx-btn" onClick={() => setPicked(NEW)}>
            新建账号
          </button>
        </div>
        <table className="yx-table yx-people">
          <thead>
            <tr>
              <th scope="col">姓名</th>
              <th scope="col">状态</th>
              <th scope="col">角色</th>
              <th scope="col">登录方式</th>
              <th scope="col">问答</th>
              <th scope="col">双因素</th>
              <th scope="col">上次登录</th>
            </tr>
          </thead>
          <tbody>
            {accounts.map((a) => {
              const state = accountState(a);
              return (
                <tr key={a.username} data-on={a.username === picked || undefined} onClick={() => setPicked(a.username)}>
                  <th scope="row">
                    <button type="button" aria-pressed={a.username === picked} aria-label={`设置 ${a.display_name}`}>
                      <b>{a.display_name}</b>
                    </button>
                    <small>
                      {a.username}
                      {a.username === own && "，我"}
                    </small>
                  </th>
                  <td data-bad={state.s === "critical" || undefined}>{state.text}</td>
                  <td>{ROLE_LABEL[a.role]}</td>
                  <td>{SOURCE_LABEL[a.source]}</td>
                  <td>{a.can_ask ? "开" : <span className="yx-quiet">关</span>}</td>
                  <td>{a.totp_on ? "已开" : <span className="yx-quiet">未开</span>}</td>
                  <td className="yx-num">{a.last_login_at === null ? <span className="yx-quiet">从未</span> : when(a.last_login_at).slice(0, 16)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <Audit accounts={accounts} version={version} onRecent={setRecent} />
      </div>
      <aside className="yx-side" aria-label={side && !narrow ? "账号设置" : "最近的异常"}>
        {narrow ? alerts : (side ?? alerts)}
      </aside>
      {narrow && side && (
        <Sheet label="账号设置" onClose={close}>
          {side}
        </Sheet>
      )}
    </div>
  );
}

/** One house per account: a window is lit for every place it is signed in, the top floor is red while it is locked. */
function Rooms({ accounts, picked, onPick }: { accounts: AccountRow[]; picked: string | null; onPick: (name: string) => void }) {
  const [ref, width] = useWidth();
  const far = width / accounts.length < 84;
  // From far away a house is 20 px wide; when even that is too much, those with something to see go first.
  const fit = far ? Math.max(1, Math.floor(width / 20)) : accounts.length;
  const seen = accounts.length > fit ? [...accounts].sort((a, b) => Number(b.locked_until !== null) - Number(a.locked_until !== null) || b.sessions - a.sessions).slice(0, fit) : accounts;
  return (
    <div className="yx-rooms" ref={ref} data-far={far || undefined} aria-hidden="true">
      {seen.map((a) => {
        const rooms = a.role === "admin" ? 8 : 6;
        return (
          <button key={a.username} type="button" tabIndex={-1} title={far ? a.display_name : undefined} data-off={!a.enabled || undefined} data-on={a.username === picked || undefined} onClick={() => onPick(a.username)}>
            <span className="yx-room">
              {Array.from({ length: rooms }, (_, i) => (
                <i key={i} data-lit={i < a.sessions || undefined} data-locked={(a.locked_until !== null && i < 2) || undefined} />
              ))}
            </span>
            <span className="yx-room-name">{a.display_name}</span>
          </button>
        );
      })}
    </div>
  );
}

function Alerts({ rows }: { rows: AuditRow[] | null }) {
  const hits = rows?.filter((r) => AUDIT_ALERT.has(r.kind));
  return (
    <article className="yx-brief">
      <h2>最近的异常</h2>
      {hits && hits.length === 0 && <p className="yx-quiet">最近 {rows?.length} 条记录里没有登录失败、锁定或被拒的下载。</p>}
      {hits && hits.length > 0 && (
        <ul className="yx-changes yx-hits">
          {hits.map((r) => (
            <li key={r.id}>
              <b>
                {AUDIT_LABEL[r.kind] ?? r.kind}，{personText(r.kind === "export_denied" ? r.actor : r.target || r.actor) || "未知"}
              </b>
              <span>
                {when(r.at).slice(5, 16)} {r.ip} {auditDetail(r)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </article>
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
  const note = said && (
    <p className={said.bad ? "yx-problem" : "yx-done"} role="status">
      {said.text}
    </p>
  );
  return { busy, run, note };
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
    <article className="yx-risk" aria-label="新建账号">
      <Back onClick={onClose}>关闭</Back>
      <h2>新建账号</h2>
      <form
        className="yx-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <Field label="用户名">
          <input value={form.username} maxLength={32} autoComplete="off" autoCapitalize="none" spellCheck={false} onChange={(e) => set({ username: e.target.value.trim() })} />
        </Field>
        <Field label="姓名">
          <input value={form.display_name} maxLength={32} autoComplete="off" onChange={(e) => set({ display_name: e.target.value })} />
        </Field>
        <Field label="角色" group>
          <Seg label="角色" options={ROLES} value={form.role} onChange={(role) => set({ role })} />
        </Field>
        <Field label="登录方式" group>
          <Seg label="登录方式" options={sources(radius, form.source)} value={form.source} onChange={(source) => set({ source })} />
        </Field>
        <Field label="问答" group>
          <Seg label="问答" options={ON_OFF} value={form.can_ask ? "on" : "off"} onChange={(v) => set({ can_ask: v === "on" })} />
        </Field>
        <Field
          label={local ? "初始密码" : "备用密码"}
          hint={local ? "至少 12 个字符。本人第一次登录时必须改掉。" : "可以不填。只在 AAA 没有应答时使用，至少 12 个字符。"}
        >
          <input type="password" value={form.password} maxLength={128} autoComplete="new-password" onChange={(e) => set({ password: e.target.value })} />
        </Field>
        <button type="submit" className="yx-btn" data-main disabled={busy || !form.username || (local && !form.password)}>
          新建
        </button>
        {note}
      </form>
    </article>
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
  const local = account.source === "local";
  const save = async () => {
    if (await run("update", { username, ...changes }, "已保存。")) setEdits({});
  };
  const reset = async () => {
    const done = local ? "密码已重置，本人下次登录必须改掉。" : "备用密码已设置。";
    if (await run("reset-password", { username, password }, done)) setPassword("");
  };
  return (
    <article className="yx-risk" aria-label={account.display_name}>
      <Back onClick={onClose}>关闭</Back>
      <h2>{account.display_name}</h2>
      <p className="yx-quiet">{username}</p>
      <form
        className="yx-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (dirty) void save();
        }}
      >
        <Field label="姓名">
          <input value={draft.display_name} maxLength={32} autoComplete="off" onChange={(e) => set({ display_name: e.target.value })} />
        </Field>
        {!own && (
          <>
            <Field label="角色" group>
              <Seg label="角色" options={ROLES} value={draft.role} onChange={(role) => set({ role })} />
            </Field>
            <Field label="登录方式" group>
              <Seg label="登录方式" options={sources(radius, account.source)} value={draft.source} onChange={(source) => set({ source })} />
            </Field>
          </>
        )}
        <Field label="问答" group>
          <Seg label="问答" options={ON_OFF} value={draft.can_ask ? "on" : "off"} onChange={(v) => set({ can_ask: v === "on" })} />
        </Field>
        {!own && (
          <Field label="账号" group>
            <Seg
              label="账号"
              options={[
                { key: "on", label: "启用" },
                { key: "off", label: "停用" },
              ]}
              value={draft.enabled ? "on" : "off"}
              onChange={(v) => set({ enabled: v === "on" })}
            />
          </Field>
        )}
        <p className="yx-quiet">
          {own ? "自己的角色、登录方式和停用由另一位管理员改；密码和双因素在右上角菜单里。" : "改角色、登录方式或停用后，此人会立即退出登录。"}
        </p>
        <button type="submit" className="yx-btn" data-main disabled={busy || !dirty}>
          保存
        </button>
      </form>
      {note}
      {!own && (
        <>
          <form
            className="yx-form yx-form-row"
            onSubmit={(e) => {
              e.preventDefault();
              void reset();
            }}
          >
            <Field label={local ? "重置密码" : "备用密码"}>
              <input type="password" value={password} maxLength={128} autoComplete="new-password" onChange={(e) => setPassword(e.target.value)} />
            </Field>
            <button type="submit" className="yx-btn" disabled={busy || !password}>
              {local ? "重置" : "设置"}
            </button>
          </form>
          <footer>
            {account.locked_until !== null && (
              <button type="button" className="yx-btn" disabled={busy} onClick={() => void run("unlock", { username }, "已解锁。")}>
                解锁
              </button>
            )}
            {account.sessions > 0 && <Confirm label="踢下线" ask="确认踢下线" disabled={busy} onYes={() => void run("kick", { username }, "已踢下线。")} />}
            {account.totp_on && (
              <Confirm label="重置双因素" ask="确认重置双因素" disabled={busy} onYes={() => void run("reset-totp", { username }, "双因素已去掉，可以重新绑定。")} />
            )}
            <Confirm
              label="删除账号"
              ask="确认删除，不能恢复"
              disabled={busy}
              onYes={() => void run("delete", { username }, "已删除。").then((ok) => ok && onClose())}
            />
          </footer>
        </>
      )}
    </article>
  );
}

function Audit({ accounts, version, onRecent }: { accounts: AccountRow[]; version: number; onRecent: (rows: AuditRow[]) => void }) {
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
        if (!user && !kind && before === undefined) onRecent(page.rows);
        setMore(page.more);
        setFailed("");
      } catch (error) {
        if (turn === asked.current) setFailed(problemOf(error));
      }
    },
    [user, kind, onRecent],
  );
  useEffect(() => {
    void load();
  }, [load, version]);

  return (
    <section className="yx-audit-sec">
      <div className="yx-span">
        <h2>审计</h2>
        <div className="yx-pick">
          <select aria-label="人员" value={user} onChange={(e) => setUser(e.target.value)}>
            <option value="">所有人</option>
            {accounts.map((a) => (
              <option key={a.username} value={a.username}>
                {a.display_name}（{a.username}）
              </option>
            ))}
            <option value="(unknown)">不存在的用户名</option>
            <option value="(command line)">本机命令行</option>
          </select>
          <select aria-label="事件" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">所有事件</option>
            {Object.entries(AUDIT_LABEL).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
          <button type="button" className="yx-btn" onClick={() => void load()}>
            刷新
          </button>
        </div>
      </div>
      {failed && (
        <p className="yx-problem" role="alert">
          {failed}
        </p>
      )}
      {rows === null ? (
        !failed && <p className="yx-quiet yx-wait">正在读取审计</p>
      ) : rows.length === 0 ? (
        <p className="yx-none">没有符合条件的记录。</p>
      ) : (
        <div className="yx-scroll">
          <table className="yx-table yx-audit">
            <thead>
              <tr>
                <th scope="col">时间</th>
                <th scope="col">事件</th>
                <th scope="col">操作人</th>
                <th scope="col">对象</th>
                <th scope="col">地址</th>
                <th scope="col">说明</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td className="yx-num">{when(row.at)}</td>
                  <td data-bad={AUDIT_ALERT.has(row.kind) || undefined}>{AUDIT_LABEL[row.kind] ?? row.kind}</td>
                  <td>{personText(row.actor)}</td>
                  <td>{personText(row.target)}</td>
                  <td>
                    <code>{row.ip}</code>
                  </td>
                  <td>{auditDetail(row)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="yx-fine">
        审计保留最近 180 天。
        {more && rows && (
          <button type="button" className="yx-on" onClick={() => void load(rows[rows.length - 1].id)}>
            更早的记录
          </button>
        )}
      </p>
    </section>
  );
}
