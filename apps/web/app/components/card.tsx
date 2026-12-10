import type { ReactNode } from "react";

// The colours for each tone live in app.css ([data-tone]).
export type Tone = "mint" | "rose" | "butter" | "peach" | "lavender" | "sky";

export function Card({
  tone,
  labelledBy,
  children,
}: {
  tone: Tone;
  labelledBy?: string;
  children: ReactNode;
}) {
  return (
    <article
      data-tone={tone}
      aria-labelledby={labelledBy}
      className="flex flex-col overflow-hidden rounded-card border border-line bg-tone"
    >
      {children}
    </article>
  );
}

export function CardFooter({ children }: { children: ReactNode }) {
  return <div className="mt-auto bg-tone-footer px-5 py-4 md:px-4 md:py-3">{children}</div>;
}
