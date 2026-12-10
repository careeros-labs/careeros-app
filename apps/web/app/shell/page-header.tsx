export function PageHeader({ title, purpose }: { title: string; purpose?: string }) {
  return (
    <div className="mb-6">
      <title>{`${title} · CareerOS`}</title>
      <h1 className="text-h1 font-semibold">{title}</h1>
      {purpose && <p className="mt-1 text-muted">{purpose}</p>}
    </div>
  );
}
