import type { ReactNode } from "react";

export interface Column<T> {
  key: string;
  head: ReactNode;
  /** Label beside the value on a phone, where rows are stacked. Leave out when the value needs none. */
  label?: string;
  cell: (row: T) => ReactNode;
  /** Numbers line up on the right. */
  right?: boolean;
  /** Column as narrow as its content. */
  fit?: boolean;
}

/** Plain table with a header that stays in view. On a phone each row becomes a block. */
export function Table<T>({
  caption,
  columns,
  rows,
  rowKey,
  current,
}: {
  /** Read out by screen readers, not shown. */
  caption: string;
  columns: Column<T>[];
  rows: readonly T[];
  rowKey: (row: T) => string;
  /** Key of the row that is open beside the table. */
  current?: string | null;
}) {
  const kind = (column: Column<T>) => [column.right && "right", column.fit && "fit"].filter(Boolean).join(" ") || undefined;
  return (
    <table className="table">
      <caption className="sr">{caption}</caption>
      <thead>
        <tr>
          {columns.map((column) => (
            <th key={column.key} scope="col" className={kind(column)}>
              {column.head}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={rowKey(row)} data-current={rowKey(row) === current || undefined}>
            {columns.map((column) => (
              <td key={column.key} className={kind(column)} data-label={column.label}>
                {column.cell(row)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
