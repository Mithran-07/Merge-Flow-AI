export function DiffViewer({
  diffText,
  title = "Patch Diff",
}: {
  diffText: string;
  title?: string;
}) {
  if (!diffText.trim()) {
    return (
      <div className="surface-card p-4 text-xs text-[var(--text-secondary)]">
        No patch diff lines available for this item.
      </div>
    );
  }
  const lines = diffText.split("\n");
  return (
    <div className="surface-card overflow-hidden">
      <div className="px-3.5 py-2 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] flex items-center justify-between text-xs">
        <span className="font-semibold text-[var(--text-primary)]">{title}</span>
        <span className="font-mono-code text-[var(--text-muted)]">{lines.length} lines</span>
      </div>
      <div className="overflow-x-auto max-h-[420px] font-mono-code text-xs leading-5 bg-[var(--bg-canvas)]">
        {lines.map((line, i) => {
          const isAdd = line.startsWith("+") && !line.startsWith("+++");
          const isDel = line.startsWith("-") && !line.startsWith("---");
          const isHunk = line.startsWith("@@") || line.startsWith("diff ");
          return (
            <div
              key={i}
              className="flex px-3 whitespace-pre"
              style={{
                backgroundColor: isAdd
                  ? "var(--diff-add-bg)"
                  : isDel
                    ? "var(--diff-del-bg)"
                    : isHunk
                      ? "var(--bg-elevated)"
                      : "transparent",
                color: isAdd
                  ? "var(--diff-add-text)"
                  : isDel
                    ? "var(--diff-del-text)"
                    : isHunk
                      ? "var(--accent-primary)"
                      : "var(--text-primary)",
              }}
            >
              <span className="select-none w-9 shrink-0 text-right pr-3 text-[var(--text-muted)] tabular-nums">
                {i + 1}
              </span>
              <span>{line}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
