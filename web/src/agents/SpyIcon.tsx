/** The spy: hat, dark glasses, turned-up collar (from the approved mockup). Draws in currentColor. */
export function SpyIcon({ size = 16 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <path fill="currentColor" d="M9 11.5c0-3.6 1.6-6 3.4-6 1.2 0 1.9.8 3.6.8s2.4-.8 3.6-.8c1.8 0 3.4 2.4 3.4 6z" />
      <path fill="currentColor" d="M3 12.6c0-1 5.8-1.9 13-1.9s13 .9 13 1.9-5.8 2-13 2-13-1-13-2z" />
      <path fill="currentColor" opacity=".55" d="M9.2 10.2h13.6v1.3H9.2z" />
      <path fill="currentColor" d="M10.5 16h4.3c.6 0 .9.4.8 1l-.3 1.3c-.2.7-.7 1.1-1.4 1.1h-2.2c-.8 0-1.3-.5-1.4-1.2zM17.2 16h4.3l.2 2.2c-.1.7-.6 1.2-1.4 1.2h-2.2c-.7 0-1.2-.4-1.4-1.1l-.3-1.3c-.1-.6.2-1 .8-1zM14.8 16.4h2.4v.9h-2.4z" />
      <path fill="currentColor" d="M4 30l3.2-9.5 4.6 3.6L16 30l4.2-5.9 4.6-3.6L28 30z" />
    </svg>
  );
}
