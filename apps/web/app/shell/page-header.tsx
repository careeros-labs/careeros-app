export function PageHeader({ title, purpose }: { title: string; purpose: string }) {
  // One compact line: the title, then the purpose small and muted beside it (it wraps under on a phone).
  return (
    <div className="mb-4 flex md:mb-3 flex-wrap items-baseline gap-x-3">
      <title>{`${title} · CareerOS`}</title>
      <h1 className="text-h1 font-semibold">{title}</h1>
      <p className="text-small text-muted">{purpose}</p>
    </div>
  );
}
