import { useMatches } from "react-router";

import { AuthPage } from "../features/auth/auth-page";

const TITLES: Record<string, string> = { terms: "Terms", privacy: "Privacy notice" };

// Public pages, linked from the sign-up questions; the route id says which one.
export default function Legal() {
  const title = TITLES[useMatches().at(-1)?.id ?? ""] ?? "Terms";
  return (
    <AuthPage title={title}>
      <h1 className="text-2xl font-semibold">{title}</h1>
      <p className="mt-3 text-muted">Draft. The final text is coming.</p>
    </AuthPage>
  );
}
