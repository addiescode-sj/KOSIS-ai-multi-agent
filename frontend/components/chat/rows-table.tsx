// A chart's rows as a table: the `table` chart itself, and (T3-78) the screen-reader copy of every drawn chart.
// No scroll box of its own: a hidden copy must not be a scrollable region (axe scrollable-region-focusable).
export function RowsTable({ columns, rows, caption }: { columns: string[]; rows: string[][]; caption?: string }) {
  return (
    <table className="w-full text-[13px]">
      {caption && <caption className="sr-only">{caption}</caption>}
      <thead className="bg-canvas text-left text-xs text-sub">
        <tr>{columns.map((c) => <th key={c} scope="col" className="px-3 py-2 font-medium">{c}</th>)}</tr>
      </thead>
      <tbody className="divide-y divide-line">
        {rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="px-3 py-2 tabular-nums">{c}</td>)}</tr>)}
      </tbody>
    </table>
  );
}
