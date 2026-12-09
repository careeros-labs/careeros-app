import { Outlet } from "react-router";

import { UserMenu } from "../features/auth/user-menu";
import { WelcomeRedirect } from "../features/profile/welcome-redirect";
import { PhoneTabBar, Sidebar } from "../shell/nav";
import { TopBar } from "../shell/top-bar";

export default function Shell() {
  return (
    <>
      <WelcomeRedirect />
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-10 focus:rounded-full focus:bg-surface focus:px-4 focus:py-2"
      >
        Skip to content
      </a>
      <div className="flex min-h-dvh">
        <Sidebar>
          <UserMenu />
        </Sidebar>
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar />
          {/* The bottom padding keeps the last line above the phone tab bar. */}
          <main
            id="main"
            tabIndex={-1}
            className="mx-auto w-full max-w-7xl px-4 py-6 pb-24 md:px-8 md:pb-6"
          >
            <Outlet />
          </main>
        </div>
      </div>
      <PhoneTabBar />
    </>
  );
}
