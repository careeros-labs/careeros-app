import { Outlet } from "react-router";

import { RequireSignIn } from "../features/auth/require-sign-in";

export default function AppLayout() {
  return (
    <RequireSignIn>
      <Outlet />
    </RequireSignIn>
  );
}
