import { useEffect, useRef } from "react";
import { Outlet, useNavigate } from "react-router";

import { UserMenu } from "../features/auth/user-menu";
import { WelcomeRedirect } from "../features/profile/welcome-redirect";
import { AssistantDialog } from "../shell/assistant-dialog";
import { PhoneTabBar, Sidebar } from "../shell/nav";
import { CommandPalette } from "../shell/command-palette";
import { ShortcutHelp } from "../shell/shortcut-help";
import { createShortcuts } from "../shell/shortcuts";
import { toggleSidebar } from "../shell/sidebar-state";
import { ShellClock } from "../shell/shell-clock";
import { TopBar } from "../shell/top-bar";

export default function Shell() {
  const palette = useRef<HTMLDialogElement>(null);
  const help = useRef<HTMLDialogElement>(null);
  const assistant = useRef<HTMLDialogElement>(null);
  const navigate = useNavigate();

  // Listening to the whole document is an outside system, so an effect is the right place.
  useEffect(() => {
    const onKeyDown = createShortcuts({
      openPalette: () => palette.current?.showModal(),
      foldSidebar: toggleSidebar,
      openHelp: () => help.current?.showModal(),
      openAssistant: () => assistant.current?.showModal(),
      go: (path) => void navigate(path),
    });
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [navigate]);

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
          <TopBar
            onSearch={() => palette.current?.showModal()}
            onAssistant={() => assistant.current?.showModal()}
          />
          <ShellClock />
          {/* The bottom padding keeps the last line above the phone tab bar. */}
          <main
            id="main"
            tabIndex={-1}
            className="mx-auto w-full max-w-[1600px] px-4 py-5 pb-24 md:px-6 md:py-4 md:pb-6"
          >
            <Outlet />
          </main>
        </div>
      </div>
      <PhoneTabBar />
      <CommandPalette ref={palette} />
      <ShortcutHelp ref={help} />
      <AssistantDialog ref={assistant} />
    </>
  );
}
