import { Link } from "react-router";
import { HOME } from "../lib/sections";
import { Empty } from "../parts/Notes";
import { useNext } from "../state";

export function AdminOnly({ name }: { name: string }) {
  return <Empty>「{name}」只给管理员看。</Empty>;
}

export function NotFound() {
  const { link } = useNext();
  return (
    <>
      <header className="page-head">
        <h1>没有这个页面</h1>
      </header>
      <Link className="btn" to={link(HOME)}>
        回到总览
      </Link>
    </>
  );
}
