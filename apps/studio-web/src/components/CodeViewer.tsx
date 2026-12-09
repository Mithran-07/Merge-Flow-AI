import type { SourceAnchor } from "../types/api";

export function CodeViewer({
  content,
  path,
  revision,
  anchors = [],
  highlightAnchor,
  onSelectAnchor,
}: {
  content: string;
  path: string;
  revision: string;
  anchors?: SourceAnchor[];
  highlightAnchor?: SourceAnchor | null;
  onSelectAnchor?: (a: SourceAnchor) => void;
}) {
  const lines = content.split("\n");
  return (
    <div className="surface-card overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-xs">
        <span className="font-mono-code font-medium text-[var(--text-primary)]">{path}</span>
        <div className="flex flex-wrap items-center gap-2">
          <span className="px-2 py-0.5 rounded bg-[var(--bg-elevated)] font-mono-code text-[11px] text-[var(--text-secondary)]">
            rev:{revision} ({lines.length} lines)
          </span>
        </div>
      </div>
      {anchors.length > 0 && (
        <div className="px-3.5 py-2 border-b border-[var(--border-subtle)] flex flex-wrap gap-1.5 bg-[var(--bg-surface)]">
          {anchors.slice(0, 12).map((a) => {
            const selected = highlightAnchor?.anchor_id === a.anchor_id;
            return (
              <button
                key={a.anchor_id}
                type="button"
                onClick={() => onSelectAnchor?.(a)}
                className={`px-2 py-0.5 rounded text-[11px] font-mono-code border cursor-pointer ${
                  selected
                    ? "border-[var(--accent-primary)] bg-[var(--accent-primary-dim)] text-[var(--text-primary)]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {a.symbol.split(".").slice(-2).join(".")} (L{a.start_line}–{a.end_line})
              </button>
            );
          })}
        </div>
      )}
      <div className="overflow-x-auto max-h-[440px] font-mono-code text-xs leading-5 bg-[var(--bg-canvas)]">
        <table className="w-full border-collapse">
          <tbody>
            {lines.map((line, idx) => {
              const ln = idx + 1;
              const hi =
                highlightAnchor && ln >= highlightAnchor.start_line && ln <= highlightAnchor.end_line;
              return (
                <tr key={ln} className={hi ? "bg-[var(--accent-primary-dim)]" : ""}>
                  <td className="select-none text-right pr-3 pl-3 text-[var(--text-muted)] w-10 border-r border-[var(--border-subtle)] tabular-nums">
                    {ln}
                  </td>
                  <td className="pl-3 pr-4 whitespace-pre text-[var(--text-primary)]">{line}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
