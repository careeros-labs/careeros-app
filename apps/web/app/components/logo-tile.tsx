// A company's letter tile: its first letters on its own soft colour, the same on every page (Huntr does this
// with card colours). The colour has no meaning, so it needs no legend; slate is kept for "closed" and stays out.
const HUES = ["blue", "peri", "lav", "plum", "rose", "coral", "honey"] as const;

export function hueOf(name: string): (typeof HUES)[number] {
  const hash = [...name.toLowerCase()].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
  return HUES[hash % HUES.length]!;
}

export function initialsOf(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => [...w][0]!.toUpperCase()) // whole character, so an emoji is not cut in half
    .join("");
}

export function LogoTile({ name, small = false }: { name: string; small?: boolean }) {
  const hue = hueOf(name);
  return (
    <span
      aria-hidden
      className={`grid shrink-0 place-items-center rounded-lg font-semibold ${small ? "size-6 text-[11px]" : "size-8 text-caption"}`}
      style={{ background: `var(--h-${hue}-bg)`, color: `var(--h-${hue})` }}
    >
      {initialsOf(name)}
    </span>
  );
}
