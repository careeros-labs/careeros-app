import { type ReactNode, useEffect, useRef, useState } from "react";

/** A row that scrolls sideways on a narrow screen, with a fade and "→" at the right edge while
 * part of it is still off screen, so a person sees there is more (research/09: no hidden choices).
 * The hint is decoration only: every button stays in the tab order. */
export function SideScroll({
  className = "",
  children,
}: {
  /** Classes for the scrolling box, e.g. "lg:overflow-visible" when a wide screen wraps instead. */
  className?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  useEffect(() => {
    const box = ref.current;
    if (!box) return;
    // 1 px of slack: zoomed screens report fractional sizes.
    const check = () => setMore(box.scrollLeft + box.clientWidth < box.scrollWidth - 1);
    check();
    box.addEventListener("scroll", check, { passive: true });
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(check);
    watch?.observe(box);
    // Content that loads or grows later changes scrollWidth, not the box: watch it too.
    for (const child of box.children) watch?.observe(child);
    return () => {
      box.removeEventListener("scroll", check);
      watch?.disconnect();
    };
  }, []);
  return (
    <div className="relative min-w-0">
      <div ref={ref} className={`overflow-x-auto ${className}`}>
        {children}
      </div>
      {more && (
        <span
          aria-hidden="true"
          data-more-hint
          className="pointer-events-none absolute inset-y-0 right-0 flex w-12 items-center justify-end bg-linear-to-l from-page from-40% to-transparent pr-1 font-semibold text-muted"
        >
          →
        </span>
      )}
    </div>
  );
}
