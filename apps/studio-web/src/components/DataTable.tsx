import { useMemo, useState, type ReactNode } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  sortValue?: (row: T) => string | number;
  align?: "left" | "right";
  className?: string;
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  onRowClick,
  selectedKey,
  compact = false,
  maxHeight,
  emptyMessage = "No matching records.",
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  selectedKey?: string | null;
  compact?: boolean;
  maxHeight?: string;
  emptyMessage?: string;
}) {
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [asc, setAsc] = useState(true);

  const sorted = useMemo(() => {
    if (!sortKey) return rows;
    const col = columns.find((c) => c.key === sortKey);
    if (!col?.sortValue) return rows;
    const valFn = col.sortValue;
    return [...rows].sort((a, b) => {
      const av = valFn(a);
      const bv = valFn(b);
      if (av === bv) return 0;
      const cmp = av < bv ? -1 : 1;
      return asc ? cmp : -cmp;
    });
  }, [rows, columns, sortKey, asc]);

  const toggleSort = (key: string) => {
    if (sortKey === key) {
      setAsc(!asc);
    } else {
      setSortKey(key);
      setAsc(true);
    }
  };

  if (!rows.length) {
    return (
      <div className="surface-card p-6 text-center text-sm text-[var(--text-secondary)]">
        {emptyMessage}
      </div>
    );
  }

  const cellPad = compact ? "px-3 py-2" : "px-4 py-2.5";

  return (
    <div
      className="surface-card overflow-x-auto overflow-y-auto"
      style={maxHeight ? { maxHeight } : undefined}
    >
      <table className="w-full border-collapse text-left text-xs sm:text-sm">
        <thead className="sticky top-0 z-10">
          <tr className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-xs font-medium text-[var(--text-muted)]">
            {columns.map((c) => (
              <th key={c.key} className={`${cellPad} font-medium whitespace-nowrap ${c.align === "right" ? "text-right" : ""}`}>
                {c.sortValue ? (
                  <button
                    type="button"
                    onClick={() => toggleSort(c.key)}
                    className="inline-flex items-center gap-1 hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    {c.header}
                    {sortKey === c.key && (asc ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
                  </button>
                ) : (
                  c.header
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--border-subtle)]">
          {sorted.map((row) => {
            const k = rowKey(row);
            const active = selectedKey === k;
            return (
              <tr
                key={k}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={`transition-colors duration-150 ${onRowClick ? "cursor-pointer hover:bg-[var(--bg-elevated)]/60" : ""} ${
                  active ? "bg-[var(--accent-primary-dim)]" : ""
                }`}
              >
                {columns.map((c) => (
                  <td
                    key={c.key}
                    className={`${cellPad} align-middle ${c.align === "right" ? "text-right" : ""} ${c.className ?? ""}`}
                  >
                    {c.render(row)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
