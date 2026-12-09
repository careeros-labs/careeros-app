import { Ellipsis, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link, NavLink } from "react-router";

import { PLACES } from "./places";

type PlaceLinkProps = { to: string; className: string; title?: string; children: ReactNode };

function PlaceLink({ to, className, title, children }: PlaceLinkProps) {
  // NavLink sets aria-current="page" on the active link; `end` stops "/" from matching every page.
  return (
    <NavLink
      to={to}
      end
      title={title}
      className={({ isActive }) =>
        `${className} rounded-full font-medium ${
          isActive ? "bg-primary-soft text-ink" : "text-muted hover:bg-soft hover:text-ink"
        }`
      }
    >
      {children}
    </NavLink>
  );
}

const icon = { size: 20, "aria-hidden": true } as const;

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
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
          onClick={() => setCollapsed(!collapsed)}
          className="grid size-11 place-items-center rounded-full text-muted hover:bg-soft hover:text-ink"
        >
          <ToggleIcon {...icon} />
        </button>
      </div>
      <nav aria-label="Main" className="flex flex-1">
        <ul className="flex flex-1 flex-col gap-1">
          {PLACES.map(({ id, path, label, icon: Icon }) => (
            <li key={id} className={id === "settings" ? "mt-auto" : undefined}>
              <PlaceLink
                to={path}
                title={collapsed ? label : undefined}
                className="flex items-center gap-3 px-3 py-2.5"
              >
                <Icon {...icon} />
                <span className={collapsed ? "sr-only" : undefined}>{label}</span>
              </PlaceLink>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}

// Phone: Today, Jobs, Applications, Inbox and More, the rest is on the More page.
export function PhoneTabBar() {
  const tabs = [
    ...PLACES.filter((place) => place.onPhoneTabBar),
    { id: "more", path: "/more", label: "More", icon: Ellipsis },
  ];
  return (
    <nav
      aria-label="Tabs"
      className="fixed inset-x-0 bottom-0 border-t border-line bg-surface p-1 md:hidden"
    >
      <ul className="flex">
        {tabs.map(({ id, path, label, icon: Icon }) => (
          <li key={id} className="flex-1">
            <PlaceLink
              to={path}
              className="flex min-h-12 flex-col items-center justify-center px-1 text-caption"
            >
              <Icon {...icon} />
              {label}
            </PlaceLink>
          </li>
        ))}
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
