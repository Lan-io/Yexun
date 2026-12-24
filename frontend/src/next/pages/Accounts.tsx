import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { authCall } from "../../api/client";
import { ROLE_LABEL, SOURCE_LABEL, type AccountRow, type AccountsPayload } from "../../lib/accounts";
import { loginTime, matching, stateOf } from "../lib/accounts";
import { HOME } from "../lib/sections";
import { Empty, Loading, Missing, Unread } from "../parts/Notes";
import { Table, type Column } from "../parts/Table";
import { useDrawerEscape } from "../parts/useDismiss";
import { useEdgeLight } from "../parts/useEdgeLight";
import { useNext } from "../state";
import { AccountDrawer } from "./accounts/AccountDrawer";
import { Audit } from "./accounts/Audit";
import { reasonOf } from "./accounts/reason";
import { AdminOnly, NotFound } from "./Fallback";

/** LAN-217 in the new cockpit: who may come in, and what they did. Administrators only; the server checks every request. */
export function Accounts() {
  const { access, signIn, signInState } = useNext();
  const { tab = "" } = useParams();
  if (access.admin && access.me) return tab === "" || tab === "audit" ? <Manage own={access.me.username} audit={tab === "audit"} /> : <NotFound />;
  if (signIn === "loading") return <Loading what="账号" />;
  if (signIn === "failed" && signInState.error) return <Missing what="登录身份" error={signInState.error} onRetry={signInState.retry} />;
  return access.accounts ? <AdminOnly name="账号" /> : <Empty>这里没有启用个人账号。</Empty>;
}

function Manage({ own, audit }: { own: string; audit: boolean }) {
  const { link } = useNext();
  const [data, setData] = useState<AccountsPayload | null>(null);
  const [failed, setFailed] = useState("");
  const load = useCallback(async () => {
    try {
      setData(await authCall<AccountsPayload>("accounts"));
      setFailed("");
    } catch (error) {
      setFailed(reasonOf(error));
    }
  }, []);
  useEffect(() => void load(), [load]);
  const page = useRef<HTMLDivElement>(null);
  useEdgeLight(page);
  return (
    <div className="manage" ref={page}>
      <h1 className="sr">账号与审计</h1>
      <nav className="tabs" aria-label="账号与审计">
        <Link to={link(`${HOME}/accounts`)} aria-current={audit ? undefined : "page"}>
          账号<span>{data?.accounts.length ?? "—"}</span>
        </Link>
        <Link to={link(`${HOME}/accounts/audit`)} aria-current={audit ? "page" : undefined}>
          审计
        </Link>
      </nav>
      {audit ? (
        <Audit accounts={data?.accounts ?? []} />
      ) : data ? (
        <List data={data} own={own} failed={failed} onChanged={load} />
      ) : failed ? (
        <Unread what="账号" reason={failed} onRetry={() => void load()} />
      ) : (
        <Loading what="账号" />
      )}
    </div>
  );
}

const NEW = "";

function List({ data, own, failed, onChanged }: { data: AccountsPayload; own: string; failed: string; onChanged: () => Promise<void> }) {
  const [typed, setTyped] = useState("");
  /** User name of the open drawer, "" for a new account, null when it is shut. */
  const [opened, setOpened] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const open = (username: string) => {
    setSaid("");
    setOpened(username);
  };
  const close = useCallback(() => {
    setOpened((was) => {
      if (was !== null) {
        requestAnimationFrame(() => {
          const button = box.current?.querySelector<HTMLElement>(`[data-account="${CSS.escape(was)}"]`);
          (button ?? box.current?.querySelector<HTMLElement>('[data-account=""]'))?.focus();
        });
      }
      return null;
    });
  }, []);
  useDrawerEscape(opened !== null, close);

  const account = data.accounts.find((row) => row.username === opened);
  const rows = matching(data.accounts, typed);
  const columns: Column<AccountRow>[] = [
    {
      key: "name",
      head: "账号",
      label: "账号",
      cell: (row) => (
        <span className="account-name">
          {/* Lit while signed in. */}
          <i aria-hidden="true" data-on={row.sessions > 0 || undefined}>
            {row.display_name.slice(0, 1)}
          </i>
          <b>{row.display_name}</b>
          <span className="quiet">
            {row.username}
            {row.username === own && "（本人）"}
          </span>
        </span>
      ),
    },
    {
      key: "state",
      head: "状态",
      label: "状态",
      cell: (row) => {
        const { text, tone } = stateOf(row);
        return (
          <span className="tone" data-tone={tone}>
            {text}
          </span>
        );
      },
    },
    { key: "role", head: "角色", label: "角色", cell: (row) => ROLE_LABEL[row.role] },
    { key: "source", head: "登录方式", label: "登录方式", cell: (row) => SOURCE_LABEL[row.source] },
    { key: "ask", head: "问答", label: "问答", cell: (row) => (row.can_ask ? "开" : "关") },
    { key: "totp", head: "双因素", label: "双因素", cell: (row) => (row.totp_on ? "已开启" : "未开启") },
    { key: "last", head: "上次登录", label: "上次登录", cell: (row) => loginTime(row.last_login_at) },
    {
      key: "act",
      head: <span className="sr">操作</span>,
      right: true,
      fit: true,
      cell: (row) => (
        <button type="button" className="btn small" data-account={row.username} aria-label={`管理 ${row.display_name}`} onClick={() => open(row.username)}>
          管理
        </button>
      ),
    },
  ];
  return (
    <div className="accounts-stage" data-open={opened !== null || undefined}>
      <div className="pane accounts" ref={box}>
        <div className="filters">
          <input type="search" placeholder="搜索账号或姓名" aria-label="搜索账号或姓名" value={typed} onChange={(event) => setTyped(event.target.value)} />
          <button type="button" className="btn white" data-account="" onClick={() => open(NEW)}>
            新建账号
          </button>
        </div>
        {failed && (
          <p className="accounts-said" role="alert">
            <b>账号没有刷新。</b>
            {failed}
          </p>
        )}
        <p className="accounts-said" role="status">
          {said}
        </p>
        <Table caption="账号" columns={columns} rows={rows} rowKey={(row) => row.username} current={opened} />
        {rows.length === 0 && <p className="note">没有符合条件的账号。</p>}
      </div>
      {(account || opened === NEW) && (
        <AccountDrawer
          key={opened}
          account={account ?? null}
          radius={data.radius}
          own={account?.username === own}
          onChanged={onChanged}
          onClose={close}
          onDone={(text) => {
            setSaid(text);
            close();
          }}
        />
      )}
    </div>
  );
}
