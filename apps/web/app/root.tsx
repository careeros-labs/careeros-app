import type { ReactNode } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { Link, Links, Meta, Outlet, Scripts, ScrollRestoration } from "react-router";
import "./app.css";
import { queryClient } from "./features/auth/query-client";
import { SignInOutdated } from "./features/auth/sign-in-outdated";

export function Layout({ children }: { children: ReactNode }) {
  return (
    // data-theme is set before hydration (entry.client.tsx), so React must not warn about it.
    <html lang="en" suppressHydrationWarning>
      <head>
        <meta charSet="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {/* Installable on a phone's home screen; the colours are the --primary and dark --page tokens. */}
        <link rel="manifest" href="/manifest.webmanifest" />
        <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
        <meta name="theme-color" media="(prefers-color-scheme: light)" content="#1f3d2f" />
        <meta name="theme-color" media="(prefers-color-scheme: dark)" content="#121413" />
        <Meta />
        <Links />
      </head>
      <body>
        {children}
        <ScrollRestoration />
        <Scripts />
      </body>
    </html>
  );
}

// In SPA mode only the root may have this; it shows while a page's loader runs on first load,
// for example while the sign-in link page checks its link.
export function HydrateFallback() {
  return <output className="block p-6 text-muted">Loading CareerOS…</output>;
}

// Each page sets its own <title> (React moves it into <head>).
export function ErrorBoundary() {
  return (
    <main className="mx-auto max-w-xl p-6">
      <title>Something went wrong · CareerOS</title>
      <h1 className="text-h1 font-semibold">Something went wrong</h1>
      <p className="mt-2 text-muted">This page could not be shown. Your data is safe.</p>
      <Link to="/" reloadDocument className="mt-4 inline-block text-primary underline">
        Reload CareerOS
      </Link>
    </main>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <SignInOutdated />
      <Outlet />
    </QueryClientProvider>
  );
}
