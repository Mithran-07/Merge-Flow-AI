export function MergeFlowMark({
  size = 28,
  className = "",
}: {
  size?: number;
  className?: string;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      className={className}
      aria-hidden="true"
    >
      <rect
        x="2"
        y="2"
        width="60"
        height="60"
        rx="14"
        fill="var(--bg-surface)"
        stroke="var(--border-strong)"
        strokeWidth="2"
      />
      <path
        d="M14 20 C25 20, 27 32, 36 32"
        stroke="var(--branch-x)"
        strokeWidth="4.2"
        strokeLinecap="round"
      />
      <path
        d="M14 44 C25 44, 27 32, 36 32"
        stroke="var(--terracotta)"
        strokeWidth="4.2"
        strokeLinecap="round"
      />
      <path
        d="M36 32 H50"
        stroke="var(--accent-primary)"
        strokeWidth="4.2"
        strokeLinecap="round"
      />
      <circle
        cx="36"
        cy="32"
        r="4.5"
        fill="var(--bg-surface)"
        stroke="var(--accent-primary)"
        strokeWidth="2.5"
      />
    </svg>
  );
}
