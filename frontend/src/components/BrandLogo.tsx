interface BrandLogoProps {
  className?: string;
  size?: number;
}

/**
 * Minimalist monochrome document + AI geometric silhouette.
 * Uses currentColor so it adapts cleanly to both light and dark surfaces.
 */
export function BrandLogo({ className = '', size = 28 }: BrandLogoProps) {
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-lg border border-zinc-900/15 bg-zinc-950 text-white dark:border-white/15 dark:bg-white dark:text-zinc-950 ${className}`}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg
        width={Math.round(size * 0.62)}
        height={Math.round(size * 0.62)}
        viewBox="0 0 24 24"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <path
          d="M6 3.5H14.5L18.5 7.5V20.5H6V3.5Z"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinejoin="round"
        />
        <path d="M14 3.5V8H18.5" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
        <path
          d="M12 11.5L13 13.7L15.2 14.7L13 15.7L12 17.9L11 15.7L8.8 14.7L11 13.7L12 11.5Z"
          fill="currentColor"
        />
      </svg>
    </span>
  );
}
