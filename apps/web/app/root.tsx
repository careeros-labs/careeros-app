import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Link, Links, Meta, Outlet, Scripts, ScrollRestoration } from "react-router";
import "./app.css";

export function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <meta charSet="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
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

// Shared cache for server data.
const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000 } } });

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Outlet />
    </QueryClientProvider>
  );
}
