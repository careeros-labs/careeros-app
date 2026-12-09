// Fades in only after 300 ms, so a fast answer never flashes a skeleton.
export function Skeleton() {
  return (
    <div aria-hidden="true" className="flex flex-col gap-3 py-2">
      {[0, 1, 2].map((row) => (
        <div
          key={row}
          className="h-20 rounded-2xl bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
        />
      ))}
    </div>
  );
}
