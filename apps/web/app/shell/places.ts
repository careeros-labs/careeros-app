import {
  BellRing,
  Briefcase,
  CircleUser,
  ClipboardList,
  Inbox,
  type LucideIcon,
  Settings,
  Sun,
  Users,
  Wallet,
  Zap,
} from "lucide-react";

// The places of the app, defined once: routes, the sidebar, the phone tab bar and page titles read this list.
export type Place = {
  id: string;
  path: string;
  label: string;
  purpose: string;
  icon: LucideIcon;
  onPhoneTabBar?: boolean;
};

export const PLACES: readonly Place[] = [
  {
    id: "today",
    icon: Sun,
    path: "/",
    label: "Today",
    purpose: "What needs you today, and the best new jobs.",
    onPhoneTabBar: true,
  },
  {
    id: "jobs",
    icon: Briefcase,
    path: "/jobs",
    label: "Jobs",
    purpose: "Find jobs that fit you and save the good ones.",
    onPhoneTabBar: true,
  },
  {
    id: "saved-searches",
    icon: BellRing,
    path: "/saved-searches",
    label: "Saved searches",
    purpose: "Searches you saved, and which ones email you new jobs.",
  },
  {
    id: "applications",
    icon: ClipboardList,
    path: "/applications",
    label: "Applications",
    purpose: "Every job you saved or applied to, and where each one stands.",
    onPhoneTabBar: true,
  },
  {
    id: "inbox",
    icon: Inbox,
    path: "/inbox",
    label: "Inbox",
    purpose: "Job emails from employers and vendors.",
    onPhoneTabBar: true,
  },
  {
    id: "network",
    icon: Users,
    path: "/network",
    label: "Network",
    purpose: "People, companies and vendors you know.",
  },
  {
    id: "money",
    icon: Wallet,
    path: "/money",
    label: "Money",
    purpose: "Offers, contracts, timesheets and invoices.",
  },
  {
    id: "me",
    icon: CircleUser,
    path: "/me",
    label: "Me",
    purpose: "Your profile, work status, documents and proof.",
  },
  {
    id: "autopilot",
    icon: Zap,
    path: "/autopilot",
    label: "Autopilot",
    purpose: "What CareerOS does for you, and how much.",
  },
  {
    id: "settings",
    icon: Settings,
    path: "/settings",
    label: "Settings",
    purpose: "Account, privacy, email, AI and export.",
  },
];

// On a phone, the places that are not on the tab bar are listed on this page.
export const MORE = { path: "/more", label: "More" };

export function placeById(id: string | undefined): Place {
  const place = PLACES.find((p) => p.id === id);
  if (!place) throw new Error(`No place with id ${id}`);
  return place;
}
