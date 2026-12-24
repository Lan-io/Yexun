import { Link } from "react-router";
import type { FleetPayload, ParseWarning } from "../../../api/types";
import { codeLabel } from "../../../lib/status";
import { HOME } from "../../lib/sections";
import { Table, type Column } from "../../parts/Table";
import { useNext } from "../../state";

/** What could not be read this night, and is therefore not judged. */
export function Unparsed({ rows, fleet }: { rows: ParseWarning[]; fleet: FleetPayload }) {
  const { link, word } = useNext();
  const cards = new Map(fleet.devices.map((card) => [card.device_id, card]));
  const lines = rows.map((row, i) => ({ ...row, key: String(i) }));
  const columns: Column<ParseWarning & { key: string }>[] = [
    {
      key: "device",
      head: "设备",
      cell: (row) => {
        const card = cards.get(row.device_id);
        const name = card?.hostname ?? row.hostname ?? row.device_id;
        const ip = card?.management_ip ?? row.management_ip;
        if (!name) return "全部设备";
        const text = `${name}${ip ? `（${ip}）` : ""}`;
        return card ? <Link to={link(`${HOME}/device/${encodeURIComponent(row.device_id)}`)}>{text}</Link> : text;
      },
    },
    { key: "kind", head: "类型", label: "类型", cell: (row) => <span className="nowrap">{codeLabel(row.code)}</span> },
    { key: "file", head: "文件", label: "文件", cell: (row) => <span className="mono nowrap">{row.file || "—"}</span> },
    { key: "text", head: "说明", label: "说明", cell: (row) => row.message || "—" },
  ];
  if (!lines.length) return <p className="pane risk-note">{word}没有解析提示。</p>;
  return (
    <div className="pane risk-tables">
      <p className="quiet">命令失败、输出未识别，或该型号不支持此项查询。这些项目按「未评估」处理，不能当作正常；不定级，也不影响健康设备率。</p>
      <Table caption="解析提示" columns={columns} rows={lines} rowKey={(row) => row.key} />
    </div>
  );
}
