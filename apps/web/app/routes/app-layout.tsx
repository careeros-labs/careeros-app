import { Outlet } from "react-router";

import { RequireSignIn } from "../features/auth/require-sign-in";
import { LiveUpdates } from "../lib/live-events";

export default function AppLayout() {
  return (
    <RequireSignIn>
      <LiveUpdates />
      <Outlet />
    </RequireSignIn>
  );
}
