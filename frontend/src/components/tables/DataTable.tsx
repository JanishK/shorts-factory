import { useMemo, useState, type ReactNode } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import { SearchInput } from "../ui";
import { Empty } from "../ui";

export interface Column<T> { key: string; header: string; render?: (row: T) => ReactNode; sort?: (row: T) => string | number; align?: "right" }

/** Sortable, searchable, paginated table. Scrolls sideways on narrow screens. */
export function DataTable<T>({ rows, columns, searchText, pageSize = 6, filters, rowKey, actions }: {
  rows: T[]; columns: Column<T>[]; searchText: (r: T) => string; pageSize?: number; rowKey: (r: T) => string | number;
  filters?: ReactNode; actions?: (r: T) => ReactNode;
}) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [page, setPage] = useState(0);
  const view = useMemo(() => {
    let r = rows.filter((x) => searchText(x).toLowerCase().includes(q.toLowerCase()));
    const col = columns.find((c) => c.key === sort?.key);
    if (col?.sort && sort) r = [...r].sort((a, b) => (col.sort!(a) > col.sort!(b) ? 1 : -1) * sort.dir);
    return r;
  }, [rows, q, sort, columns, searchText]);
  const pages = Math.max(1, Math.ceil(view.length / pageSize));
  const cur = Math.min(page, pages - 1);
  const slice = view.slice(cur * pageSize, cur * pageSize + pageSize);
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2 px-5 sm:px-6">
        <SearchInput value={q} onChange={(v) => { setQ(v); setPage(0); }} className="w-full sm:w-64" />
        {filters}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] text-left">
          <thead>
            <tr className="border-y border-ink-700">
              {columns.map((c) => (
                <th key={c.key} scope="col" className={`th ${c.align === "right" ? "text-right" : ""}`} aria-sort={sort?.key === c.key ? (sort.dir === 1 ? "ascending" : "descending") : undefined}>
                  {c.sort ? (
                    <button className="inline-flex items-center gap-1 hover:text-fg" onClick={() => setSort(sort?.key === c.key ? { key: c.key, dir: (sort.dir * -1) as 1 | -1 } : { key: c.key, dir: 1 })}>
                      {c.header}{sort?.key === c.key && (sort.dir === 1 ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
                    </button>
                  ) : c.header}
                </th>
              ))}
              {actions && <th className="th" />}
            </tr>
          </thead>
          <tbody className="divide-y divide-ink-700/70">
            {slice.map((r) => (
              <tr key={rowKey(r)} className="transition-colors hover:bg-ink-850">
                {columns.map((c) => <td key={c.key} className={`td ${c.align === "right" ? "text-right tabular-nums" : ""}`}>{c.render ? c.render(r) : String((r as Record<string, unknown>)[c.key] ?? "")}</td>)}
                {actions && <td className="td text-right">{actions(r)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!slice.length && <div className="p-5"><Empty title="No results">Try a different search.</Empty></div>}
      <div className="flex items-center justify-between border-t border-ink-700 px-5 py-2.5 text-xs text-zinc-500 sm:px-6">
        <span>{view.length} item{view.length === 1 ? "" : "s"}</span>
        <div className="flex items-center gap-1">
          <button aria-label="Previous page" className="rounded-md p-1 hover:bg-ink-800 disabled:opacity-30" disabled={cur === 0} onClick={() => setPage(cur - 1)}><ChevronLeft className="h-4 w-4" /></button>
          <span className="tabular-nums">{cur + 1} / {pages}</span>
          <button aria-label="Next page" className="rounded-md p-1 hover:bg-ink-800 disabled:opacity-30" disabled={cur >= pages - 1} onClick={() => setPage(cur + 1)}><ChevronRight className="h-4 w-4" /></button>
        </div>
      </div>
    </div>
  );
}
