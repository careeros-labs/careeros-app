import { type ReactNode, useEffect, useRef, useState } from "react";

/** A table box that scrolls sideways on a narrow screen. It is a labelled region, and it is a
 * Tab stop only while its content is wider than the box, so the arrow keys can scroll it
 * (WCAG 2.1.1; axe scrollable-region-focusable) and a box that fits adds no extra stop. */
export function ScrollBox({
  label,
  className = "",
  children,
}: {
  label: string;
  className?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLElement>(null);
  const [overflows, setOverflows] = useState(false);
  useEffect(() => {
    const box = ref.current;
    if (!box) return;
    const check = () => setOverflows(box.scrollWidth > box.clientWidth);
    check();
    if (typeof ResizeObserver === "undefined") return;
    // The box changes with the screen, the table with its rows: either can make it scroll.
    const watch = new ResizeObserver(check);
    watch.observe(box);
    for (const child of box.children) watch.observe(child);
    return () => watch.disconnect();
  }, []);
  return (
    <section
      ref={ref}
      aria-label={label}
      // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- only while it scrolls
      tabIndex={overflows ? 0 : undefined}
      className={`overflow-x-auto ${className}`}
    >
      {children}
    </section>
  );
}
