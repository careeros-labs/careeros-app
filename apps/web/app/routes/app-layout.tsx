import { Outlet } from "react-router";

import { ActiveMinutePing } from "../features/autopilot/effort";
import { RequireSignIn } from "../features/auth/require-sign-in";
import { LiveUpdates } from "../lib/live-events";

export default function AppLayout() {
  return (
    <RequireSignIn>
      <LiveUpdates />
      <ActiveMinutePing />
      <Outlet />
    </RequireSignIn>
  );
}
