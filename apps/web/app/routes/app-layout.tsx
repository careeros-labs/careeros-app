import { Outlet } from "react-router";

import { RequireSignIn } from "../features/auth/require-sign-in";
import { UserMenu } from "../features/auth/user-menu";

export default function AppLayout() {
  return (
    <RequireSignIn>
      <header className="flex justify-end px-6 pt-4">
        <UserMenu />
      </header>
      <Outlet />
    </RequireSignIn>
  );
}
