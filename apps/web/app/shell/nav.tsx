import { Ellipsis, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import type { ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router";

import { MORE, PLACES } from "./places";
import { toggleSidebar, useSidebarFolded } from "./sidebar-state";

type PlaceLinkProps = { to: string; className: string; children: ReactNode };

function placeClass(className: string, isActive: boolean): string {
  return `${className} relative rounded-full font-medium ${
    isActive
      ? "bg-primary-soft font-semibold text-ink before:absolute before:inset-y-2 before:left-0 before:w-0.75 before:rounded-full before:bg-bar"
      : "text-muted hover:bg-soft hover:text-ink"
  }`;
}

function PlaceLink({ to, className, children }: PlaceLinkProps) {
  // NavLink sets aria-current="page" on the active link and on pages inside it (/jobs/J-12);
  // `end` on "/" stops Today from matching every page.
  return (
    <NavLink to={to} end={to === "/"} className={({ isActive }) => placeClass(className, isActive)}>
      {children}
    </NavLink>
  );
}

const icon = { size: 20, "aria-hidden": true } as const;

// Collapsed: the label stays in the accessibility tree and shows as a tip on hover and keyboard focus.
const collapsedLabel =
  "pointer-events-none absolute left-full z-10 ml-2 rounded-full border border-line bg-surface px-3 py-1 whitespace-nowrap text-ink shadow-sm opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100";

// children sit at the bottom of the sidebar (the user menu).
export function Sidebar({ children }: { children?: ReactNode }) {
  const collapsed = useSidebarFolded();
  const ToggleIcon = collapsed ? PanelLeftOpen : PanelLeftClose;
  return (
    <div
      className={`sticky top-0 hidden h-dvh shrink-0 flex-col gap-4 border-r border-line bg-sidebar p-3 md:flex ${
        collapsed ? "w-18" : "w-64"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        {!collapsed && (
          <Link to="/" className="px-3 text-h2 font-semibold">
            CareerOS
          </Link>
        )}
        <button
          type="button"
          aria-label={collapsed ? "Expand the sidebar" : "Collapse the sidebar"}
          aria-keyshortcuts="Meta+B Control+B"
          onClick={toggleSidebar}
          className="grid size-11 place-items-center rounded-full text-muted hover:bg-soft hover:text-ink"
        >
          <ToggleIcon {...icon} />
        </button>
      </div>
      <nav aria-label="Main" className="flex flex-1">
        <ul className="flex flex-1 flex-col gap-1">
          {PLACES.map(({ id, path, label, icon: Icon }) => (
            <li key={id} className={id === "settings" ? "mt-auto" : undefined}>
              <PlaceLink to={path} className="group flex items-center gap-3 px-3 py-2.5">
                <Icon {...icon} />
                <span className={collapsed ? collapsedLabel : undefined}>{label}</span>
              </PlaceLink>
            </li>
          ))}
        </ul>
      </nav>
      {children && <div className="min-w-0 border-t border-line pt-3">{children}</div>}
    </div>
  );
}

const MORE_PATHS = [MORE.path, ...PLACES.filter((p) => !p.onPhoneTabBar).map((p) => p.path)];
const tabClass = "flex min-h-12 flex-col items-center justify-center px-1 text-caption";

// More is current on its own page and on every place it lists (Network, Me, Autopilot, Settings).
function MoreTab() {
  const { pathname } = useLocation();
  const active = MORE_PATHS.some((path) => pathname === path || pathname.startsWith(`${path}/`));
  return (
    <Link
      to={MORE.path}
      aria-current={active ? "page" : undefined}
      className={placeClass(tabClass, active)}
    >
      <Ellipsis {...icon} />
      {MORE.label}
    </Link>
  );
}

// Phone: Today, Jobs, Applications, Inbox and More, the rest is on the More page.
export function PhoneTabBar() {
  return (
    <nav
      aria-label="Tabs"
      className="fixed inset-x-0 bottom-0 border-t border-line bg-surface p-1 md:hidden"
    >
      <ul className="flex">
        {PLACES.filter((place) => place.onPhoneTabBar).map(({ id, path, label, icon: Icon }) => (
          <li key={id} className="flex-1">
            <PlaceLink to={path} className={tabClass}>
              <Icon {...icon} />
              {label}
            </PlaceLink>
          </li>
        ))}
        <li className="flex-1">
          <MoreTab />
        </li>
      </ul>
    </nav>
  );
}

export function MoreLinks() {
  return (
    <ul className="flex flex-col gap-1">
      {PLACES.filter((place) => !place.onPhoneTabBar).map(({ id, path, label, icon: Icon }) => (
        <li key={id}>
          <PlaceLink to={path} className="flex min-h-11 items-center gap-3 px-4">
            <Icon {...icon} />
            {label}
          </PlaceLink>
        </li>
      ))}
    </ul>
  );
}
