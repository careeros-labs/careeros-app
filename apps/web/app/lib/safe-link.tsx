import type { ReactNode } from "react";

/** The address when it is a full http(s) URL, else null. Text from postings never becomes a script link. */
export function safeHref(url: string | null | undefined): string | null {
  try {
    const parsed = new URL(url ?? "");
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

// shortcut: http and https only; add mailto when a screen needs it.
export function SafeLink({ href, children }: { href: string | null; children: ReactNode }) {
  const safe = safeHref(href);
  if (!safe) return <span>{children}</span>;
  return (
    <a
      href={safe}
      target="_blank"
      rel="noopener noreferrer nofollow"
      className="font-medium text-primary underline"
    >
      {children}
    </a>
  );
}
