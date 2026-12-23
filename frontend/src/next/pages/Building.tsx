import { Link, useParams } from "react-router";
import type { Section } from "../lib/sections";
import { HOME } from "../lib/sections";
import { Empty } from "../parts/Notes";
import { useNext } from "../state";

/** A page of the new cockpit that is not built yet: says so and opens the same night in the current one. */
export function Building({ section }: { section: Section }) {
  const { access, currentLink } = useNext();
  if (section.adminOnly && !access.admin) return <Empty>「{section.name}」只给管理员看。</Empty>;
  return <Pending title={section.name} href={currentLink(section.current)} />;
}

export function DevicePlaceholder() {
  const { id = "" } = useParams();
  const { currentLink, fleet } = useNext();
  const name = fleet.data?.devices.find((device) => device.device_id === id)?.hostname ?? id;
  return <Pending title={name} href={currentLink(`/deck/device/${encodeURIComponent(id)}`)} />;
}

function Pending({ title, href }: { title: string; href: string }) {
  return (
    <>
      <header className="page-head">
        <h1>{title}</h1>
        <p>这一页还没有做好，内容先看旧界面。</p>
      </header>
      <a className="btn" href={href}>
        打开旧界面
      </a>
    </>
  );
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
