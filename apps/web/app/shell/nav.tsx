import { Ellipsis, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";

import { MORE } from "./places";
import { ALSO_UNDER, SEVEN_PLACES } from "./places-seven";
import { toggleSidebar, useSidebarFolded } from "./sidebar-state";

type PlaceLinkProps = { id: string; to: string; className: string; children: ReactNode };

const isOn = (pathname: string, path: string) =>
  path === "/" ? pathname === "/" : pathname === path || pathname.startsWith(`${path}/`);

function placeClass(className: string, isActive: boolean): string {
  return `${className} relative rounded-full font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
    isActive
      ? "bg-primary-soft font-semibold text-ink before:absolute before:inset-y-2 before:left-0 before:w-0.75 before:rounded-full before:bg-primary"
      : "text-muted hover:bg-soft hover:text-ink"
  }`;
}

// Current on its own pages and on the pages that moved under it (Saved searches under Jobs).
const isCurrent = (pathname: string, id: string, to: string) =>
  isOn(pathname, to) || (ALSO_UNDER[id] ?? []).some((path) => isOn(pathname, path));

function PlaceLink({ id, to, className, children }: PlaceLinkProps) {
  const current = isCurrent(useLocation().pathname, id, to);
  return (
    <Link
      to={to}
      aria-current={current ? "page" : undefined}
      className={placeClass(className, current)}
    >
      {children}
    </Link>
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
      className={`sticky top-0 hidden h-dvh shrink-0 flex-col gap-3 border-r border-line bg-sidebar p-3 md:flex ${
        collapsed ? "w-16" : "w-52"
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
          className="grid size-11 place-items-center md:size-8 rounded-full text-muted hover:bg-soft hover:text-ink"
        >
          <ToggleIcon {...icon} />
        </button>
      </div>
      <nav aria-label="Main" className="flex flex-1">
        <ul className="flex flex-1 flex-col gap-1">
          {SEVEN_PLACES.map(({ id, path, label, icon: Icon }) => (
            <li key={id} className={id === "settings" ? "mt-auto" : undefined}>
              <PlaceLink
                id={id}
                to={path}
                className="group flex items-center gap-3 px-3 py-2 text-small md:gap-2 md:py-1"
              >
                {/* The place's own soft colour (app.css [data-place]); the word carries the meaning. */}
                <span
                  data-place={id}
                  className="grid size-6.5 shrink-0 place-items-center rounded-lg bg-(--pb) text-(--pc)"
                >
                  <Icon size={16} aria-hidden />
                </span>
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

const MORE_PLACES = SEVEN_PLACES.filter((p) => !p.onPhoneTabBar);
const tabClass = "flex min-h-12 flex-col items-center justify-center px-1 text-caption";

// More is current on its own page and on every place it lists (Network, Me, Settings).
function MoreTab() {
  const { pathname } = useLocation();
  const active =
    isOn(pathname, MORE.path) || MORE_PLACES.some((p) => isCurrent(pathname, p.id, p.path));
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
        {SEVEN_PLACES.filter((place) => place.onPhoneTabBar).map(
          ({ id, path, label, icon: Icon }) => (
            <li key={id} className="flex-1">
              <PlaceLink id={id} to={path} className={tabClass}>
                <Icon {...icon} />
                {label}
              </PlaceLink>
            </li>
          ),
        )}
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
      {SEVEN_PLACES.filter((place) => !place.onPhoneTabBar).map(
        ({ id, path, label, icon: Icon }) => (
          <li key={id}>
            <PlaceLink id={id} to={path} className="flex min-h-11 items-center gap-3 px-4">
              <Icon {...icon} />
              {label}
            </PlaceLink>
          </li>
        ),
      )}
    </ul>
  );
}
