import { useGetMe } from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { hueOf, initialsOf } from "../../components/logo-tile";
import { useDefaultProfile } from "../../lib/default-profile";
import { TAX_TERM_LABELS } from "../../lib/job-labels";
import { WORKPLACES } from "../profile/preference-fields";
import { metrics } from "./pipeline";
import { useTodayData } from "./today-board";

const PER: Record<string, string> = {
  hour: "/hr",
  day: "/day",
  week: "/wk",
  month: "/mo",
  year: "/yr",
};
const day = new Intl.DateTimeFormat("en", { month: "short", day: "numeric" });

/** The person's targets as short words: titles, terms, rate floor, places, workplace. Empty when nothing is set. */
export function wantsOf(p: {
  titles?: string[];
  tax_terms?: string[];
  rate_floors?: { amount: string; currency: string; period: string }[];
  places?: string[];
  workplace?: string | null;
}): string[] {
  const floor = p.rate_floors?.[0];
  const money = floor
    ? new Intl.NumberFormat("en", {
        style: "currency",
        currency: floor.currency,
        maximumFractionDigits: 0,
      })
    : null;
  return [
    p.titles?.length ? `Wants ${p.titles.join(", ")}` : "",
    (p.tax_terms ?? [])
      .map((t) => TAX_TERM_LABELS[t as keyof typeof TAX_TERM_LABELS] ?? t)
      .join(" or "),
    floor && money ? `${money.format(Number(floor.amount))}${PER[floor.period] ?? ""} or more` : "",
    (p.places ?? []).join(" or "),
    WORKPLACES.find(([id]) => id === p.workplace)?.[1] ?? "",
  ].filter(Boolean);
}

/** Who is searching, what they want, and the numbers since they started: the top of Today (lab today-c). */
export function TodayHero() {
  const me = useGetMe().data;
  const { preferences } = useDefaultProfile();
  const { off, today, apps } = useTodayData();
  const [now] = useState(() => Date.now());
  const name = me?.name || me?.email || "You";
  const hue = hueOf(name);
  const wants = preferences.data ? wantsOf(preferences.data) : [];
  const items = apps.data?.items ?? [];
  const tiles =
    !off && today.data && apps.data
      ? metrics(items, today.data, now, apps.data.next_cursor !== null)
      : [];
  const since = items.length
    ? day.format(new Date(Math.min(...items.map((a) => Date.parse(a.created_at)))))
    : null;
  return (
    <section
      aria-label="Your search"
      className="grid gap-4 border-b border-line pb-5 md:grid-cols-[minmax(0,1fr)_auto] md:items-end md:gap-x-10"
    >
      <div className="flex min-w-0 items-center gap-3.5">
        <span
          aria-hidden
          className="grid size-12 shrink-0 place-items-center rounded-xl text-body font-medium"
          style={{ background: `var(--h-${hue}-bg)`, color: `var(--h-${hue})` }}
        >
          {initialsOf(name)}
        </span>
        <div className="min-w-0">
          <h2 className="text-h2 font-medium">{name}</h2>
          {/* No targets yet: the "Finish setting up" block below already asks for them, once. */}
          {wants.length > 0 && (
            <p className="text-small text-muted">
              {wants.join(" · ")}
              <Link to="/me" className="ml-3 font-medium text-primary no-underline">
                Edit
              </Link>
            </p>
          )}
        </div>
      </div>
      {tiles.length > 0 && (
        <div>
          {since && <p className="mb-1 text-caption text-muted">Since you started on {since}</p>}
          <ul aria-label="Numbers" className="flex flex-wrap gap-x-7 gap-y-2">
            {tiles.map((t) => (
              <li key={t.label} className="whitespace-nowrap">
                <p className="text-[28px] leading-tight font-normal tracking-tight tabular-nums">
                  {t.value}
                </p>
                <p className="text-small text-muted">{t.label}</p>
                <p className="text-caption text-muted">{t.note}</p>
                <p className="text-caption">
                  {t.truth} <span className="text-muted">· {t.source}</span>
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
