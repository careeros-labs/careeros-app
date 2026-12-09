import type { ReactNode } from "react";

/** The calm, centred card the public sign-in pages share. */
export function AuthPage({ title = "Sign in", children }: { title?: string; children: ReactNode }) {
  return (
    <main className="grid min-h-screen place-items-center bg-page p-6 text-ink">
      <title>{`${title} · CareerOS`}</title>
      <div className="w-full max-w-md rounded-3xl border border-line bg-surface p-8">
        <p className="mb-6 text-lg font-semibold">CareerOS</p>
        {children}
      </div>
    </main>
  );
}

export const pillButton =
  "inline-flex min-h-11 items-center justify-center rounded-full bg-primary px-6 font-medium text-primary-ink disabled:opacity-60";
