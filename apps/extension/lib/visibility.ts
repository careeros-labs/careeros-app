/*
 * Clickjacking guard. A company page that embeds an application form could hide the iframe
 * (opacity 0), cover it, or clip it, and trick the user into clicking Fill in it. So an embedded
 * form is filled only when IntersectionObserver v2 says the panel area is fully on screen and
 * not covered. A top-level page has no parent page, so it is trusted.
 */

type Win = {
  top: unknown;
  IntersectionObserver: typeof IntersectionObserver;
  IntersectionObserverEntry: { prototype: object };
};

// The browser checks covering and opacity at most once per `delay` ms (100 ms is the minimum).
const OPTIONS = { threshold: [1], trackVisibility: true, delay: 100 };
// No answer by then counts as hidden: the check fails closed.
const TIMEOUT_MS = 2_000;

/** True when `target` is fully on screen and nothing hides or covers it. */
export function seenByUser(win: Win | null, target: Element): Promise<boolean> {
  if (!win) return Promise.resolve(false);
  if (win === win.top) return Promise.resolve(true);
  // isVisible is Chromium-only; without it an embedded form cannot be proven visible.
  if (!("isVisible" in win.IntersectionObserverEntry.prototype)) return Promise.resolve(false);
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      observer.disconnect();
      resolve(false);
    }, TIMEOUT_MS);
    const observer = new win.IntersectionObserver(([entry]) => {
      clearTimeout(timer);
      observer.disconnect();
      resolve(
        entry !== undefined &&
          entry.intersectionRatio >= 0.99 &&
          "isVisible" in entry &&
          entry.isVisible === true,
      );
    }, OPTIONS);
    observer.observe(target);
  });
}

/** Whether the corner where the panel would appear is visible to the user right now. */
export async function frameIsShown(doc: Document): Promise<boolean> {
  const win = doc.defaultView;
  if (win && win === win.top) return true;
  const probe = doc.createElement("careeros-visibility-probe");
  probe.style.cssText =
    "all: initial; display: block; position: fixed; top: 16px; right: 16px; width: 320px; height: 120px; pointer-events: none;";
  doc.documentElement.append(probe);
  try {
    return await seenByUser(win, probe);
  } finally {
    probe.remove();
  }
}
