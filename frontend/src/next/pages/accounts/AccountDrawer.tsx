import { useEffect, useRef, useState, type ReactNode } from "react";
import { authCall } from "../../../api/client";
import type { Role, Source } from "../../../lib/access";
import { changesOf, ROLE_LABEL, SOURCE_LABEL, type AccountRow, type AccountsPayload, type Draft } from "../../../lib/accounts";
import { loginTime } from "../../lib/accounts";
import { Icon } from "../../parts/Icon";
import { reasonOf } from "./reason";

interface Props {
  /** Null: a new account. */
  account: AccountRow | null;
  radius: AccountsPayload["radius"];
  own: boolean;
  onChanged: () => Promise<void>;
  onClose: () => void;
  /** The account is made or gone: shuts the drawer and says so above the table. */
  onDone: (text: string) => void;
}

export function AccountDrawer({ account, radius, own, onChanged, onClose, onDone }: Props) {
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus({ preventScroll: true }), []);
  const name = account?.display_name ?? "新建账号";
  return (
    <aside className="drawer account-drawer" aria-label={name}>
      <header>
        <div>
          <h2 ref={title} tabIndex={-1}>
            {name}
          </h2>
          {account && (
            <p>
              <span>{account.username}</span>
              <span>{account.last_login_at === null ? "从未登录" : `上次登录 ${loginTime(account.last_login_at)}`}</span>
              {account.enabled && account.locked_until !== null && <span>锁定到 {loginTime(account.locked_until).slice(-5)}</span>}
            </p>
          )}
        </div>
        <button type="button" className="btn small" aria-label="关闭" onClick={onClose}>
          <Icon name="close" />
        </button>
      </header>
      {account ? (
        <Edit account={account} radius={radius} own={own} onChanged={onChanged} onClose={onClose} onDone={onDone} />
      ) : (
        <Create radius={radius} onChanged={onChanged} onClose={onClose} onDone={onDone} />
      )}
    </aside>
  );
}

/** One change at a time. Says what was done or why not; the list is read again after a change. */
function useChange(onChanged: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ text: string; bad: boolean } | null>(null);
  const run = async (action: string, body: Record<string, unknown>, done: string): Promise<boolean> => {
    if (busy) return false;
    setBusy(true);
    setSaid(null);
    try {
      await authCall(action, body);
      await onChanged();
      setSaid({ text: done, bad: false });
      return true;
    } catch (error) {
      setSaid({ text: reasonOf(error), bad: true });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const note = (
    <p className="account-said" data-bad={said?.bad || undefined} role={said?.bad ? "alert" : "status"}>
      {said?.text}
    </p>
  );
  return { busy, run, note };
}

function Field({ name, children }: { name: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{name}</span>
      {children}
    </label>
  );
}

function Pick<T extends string>({ name, value, options, onChange }: { name: string; value: T; options: readonly [T, string][]; onChange: (value: T) => void }) {
  return (
    <Field name={name}>
      <select value={value} onChange={(event) => onChange(event.target.value as T)}>
        {options.map(([key, label]) => (
          <option key={key} value={key}>
            {label}
          </option>
        ))}
      </select>
    </Field>
  );
}

function Check({ name, on, onChange }: { name: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <Field name={name}>
      <input type="checkbox" checked={on} onChange={(event) => onChange(event.target.checked)} />
    </Field>
  );
}

const ROLES = Object.entries(ROLE_LABEL) as [Role, string][];

/** RADIUS is offered once it is set up, or when the account already uses it. */
function sources(radius: AccountsPayload["radius"], current: Source): [Source, string][] {
  const keys: Source[] = radius === "none" && current === "local" ? ["local"] : ["local", "radius"];
  return keys.map((key) => [key, SOURCE_LABEL[key]]);
}

function Create({ radius, onChanged, onClose, onDone }: Omit<Props, "account" | "own">) {
  const [form, setForm] = useState({ username: "", display_name: "", role: "viewer" as Role, source: "local" as Source, can_ask: false, password: "" });
  const { busy, run, note } = useChange(onChanged);
  const set = (part: Partial<typeof form>) => setForm((was) => ({ ...was, ...part }));
  const local = form.source === "local";
  const submit = async () => {
    const { password, ...rest } = form;
    const display_name = form.display_name.trim() || form.username;
    if (await run("create", { ...rest, display_name, ...(password ? { password } : {}) }, "")) onDone(`已新建 ${display_name}（${form.username}）。`);
  };
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      <Field name="用户名">
        <input type="text" value={form.username} maxLength={32} autoComplete="off" autoCapitalize="none" spellCheck={false} onChange={(event) => set({ username: event.target.value.trim() })} />
      </Field>
      <Field name="姓名">
        <input type="text" value={form.display_name} maxLength={32} autoComplete="off" onChange={(event) => set({ display_name: event.target.value })} />
      </Field>
      <Pick name="角色" value={form.role} options={ROLES} onChange={(role) => set({ role })} />
      <Pick name="登录方式" value={form.source} options={sources(radius, form.source)} onChange={(source) => set({ source })} />
      <Field name={local ? "初始密码" : "备用密码"}>
        <input type="password" value={form.password} maxLength={128} autoComplete="new-password" onChange={(event) => set({ password: event.target.value })} />
      </Field>
      <p className="account-hint">{local ? "至少 12 个字符，本人首次登录时须修改。" : "可以不填。只在 AAA 没有应答时使用，至少 12 个字符。"}</p>
      <Check name="开通问答" on={form.can_ask} onChange={(can_ask) => set({ can_ask })} />
      <footer>
        <button type="submit" className="btn main" disabled={busy || !form.username || (local && !form.password)}>
          创建
        </button>
        <button type="button" className="btn" onClick={onClose}>
          取消
        </button>
      </footer>
      {note}
    </form>
  );
}

function Edit({ account, radius, own, onChanged, onClose, onDone }: Props & { account: AccountRow }) {
  const [edits, setEdits] = useState<Partial<Draft>>({});
  const [password, setPassword] = useState("");
  const { busy, run, note } = useChange(onChanged);
  const draft: Draft = { ...account, ...edits };
  const changes = changesOf(account, draft);
  const set = (part: Partial<Draft>) => setEdits((was) => ({ ...was, ...part }));
  const { username } = account;
  const local = account.source === "local";
  const signsOut = "role" in changes || "source" in changes || changes.enabled === false;

  const save = async () => {
    if (await run("update", { username, ...changes }, "已保存。")) setEdits({});
  };
  const reset = async () => {
    const done = local ? "密码已重置，本人下次登录时须修改。" : "备用密码已设置。";
    if (await run("reset-password", { username, password }, done)) setPassword("");
  };
  const remove = async () => {
    if (await run("delete", { username }, "")) onDone(`已删除 ${account.display_name}（${username}）。`);
  };
  return (
    <>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <Field name="姓名">
          <input type="text" value={draft.display_name} maxLength={32} autoComplete="off" onChange={(event) => set({ display_name: event.target.value })} />
        </Field>
        {!own && (
          <>
            <Pick name="角色" value={draft.role} options={ROLES} onChange={(role) => set({ role })} />
            <Pick name="登录方式" value={draft.source} options={sources(radius, account.source)} onChange={(source) => set({ source })} />
          </>
        )}
        <Check name="开通问答" on={draft.can_ask} onChange={(can_ask) => set({ can_ask })} />
        {!own && <Check name="启用" on={draft.enabled} onChange={(enabled) => set({ enabled })} />}
        {own && <p className="account-hint">本人的角色、登录方式和停用由另一位管理员改；改密码和双因素在姓名菜单里。</p>}
        {signsOut && <p className="account-hint">保存后，此人会立即退出登录。</p>}
        <footer>
          <button type="submit" className="btn main" disabled={busy || Object.keys(changes).length === 0}>
            保存
          </button>
          <button type="button" className="btn" onClick={onClose}>
            取消
          </button>
        </footer>
      </form>
      {!own && (
        <>
          <form
            className="account-password"
            onSubmit={(event) => {
              event.preventDefault();
              void reset();
            }}
          >
            <Field name={local ? "重置密码" : "备用密码"}>
              <input type="password" placeholder="至少 12 个字符" value={password} maxLength={128} autoComplete="new-password" onChange={(event) => setPassword(event.target.value)} />
            </Field>
            <button type="submit" className="btn" disabled={busy || !password}>
              {local ? "重置" : "设置"}
            </button>
          </form>
          <div className="account-acts">
            {account.locked_until !== null && (
              <button type="button" className="btn" disabled={busy} onClick={() => void run("unlock", { username }, "已解锁。")}>
                解锁
              </button>
            )}
            {account.sessions > 0 && <TwoPress name="踢下线" sure="确认踢下线" busy={busy} onYes={() => void run("kick", { username }, "已踢下线。")} />}
            {account.totp_on && (
              <TwoPress name="重置双因素" sure="确认重置双因素" busy={busy} onYes={() => void run("reset-totp", { username }, "双因素已去掉，本人可以重新绑定。")} />
            )}
            <TwoPress name="删除账号" sure="确认删除，不能恢复" busy={busy} onYes={() => void remove()} />
          </div>
        </>
      )}
      {note}
    </>
  );
}

/** The first press only changes the words; they change back after a while or when the focus leaves. */
function TwoPress({ name, sure, busy, onYes }: { name: string; sure: string; busy: boolean; onYes: () => void }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const timer = window.setTimeout(() => setArmed(false), 5000);
    return () => window.clearTimeout(timer);
  }, [armed]);
  return (
    <button
      type="button"
      className="btn"
      data-armed={armed || undefined}
      disabled={busy}
      onBlur={() => setArmed(false)}
      onClick={() => {
        if (armed) onYes();
        setArmed(!armed);
      }}
    >
      {armed ? sure : name}
    </button>
  );
}
