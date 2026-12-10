import { useListEvidence, useListResumes } from "@careeros/api-client";
import { FileText, MapPin, ShieldCheck, Tag, Wallet } from "lucide-react";
import { Link } from "react-router";

import { TruthTag } from "../../components/truth-tag";
import { type KnownPart, knownParts } from "./known-parts";
import { EMPTY_PREFERENCES } from "./preferences";
import { useDefaultProfile } from "../../lib/default-profile";

const TARGET: Record<KnownPart["id"], string> = {
  status: "#preferences-heading",
  titles: "#preferences-heading",
  places: "#preferences-heading",
  pay: "#preferences-heading",
  resume: "#resumes-heading",
};

const ICON: Record<KnownPart["id"], typeof Tag> = {
  status: ShieldCheck,
  titles: Tag,
  places: MapPin,
  pay: Wallet,
  resume: FileText,
};

/** A ring that fills as parts become known; the words beside it say the same, so it is decoration. */
function Ring({ known, total }: { known: number; total: number }) {
  const r = 28;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 72 72" aria-hidden="true" className="size-18 shrink-0 -rotate-90">
      <circle cx="36" cy="36" r={r} fill="none" strokeWidth="7" className="stroke-primary-soft" />
      <circle
        cx="36"
        cy="36"
        r={r}
        fill="none"
        strokeWidth="7"
        strokeLinecap="round"
        strokeDasharray={`${(c * known) / total} ${c}`}
        className="stroke-bar"
      />
    </svg>
  );
}

/** Top of Me: what the app knows. Own data is "Sure"; things read from a resume wait for a tap. */
export function KnownSummary() {
  const { profiles, profile, preferences } = useDefaultProfile();
  const resumes = useListResumes();
  const evidence = useListEvidence();
  if (profiles.isPending || (profile && preferences.isPending) || resumes.isPending) return null;
  const parts = knownParts(preferences.data ?? EMPTY_PREFERENCES, resumes.data?.length ?? 0);
  const known = parts.filter((p) => p.known);
  const missing = parts.filter((p) => !p.known);
  const read = (evidence.data?.items ?? []).filter((e) => !e.verified && e.source_line != null);
  return (
    <section
      aria-labelledby="known-heading"
      className="flex flex-col gap-4 rounded-2xl border border-line bg-surface p-4 shadow-sm"
    >
      <div className="flex items-center gap-4">
        <Ring known={known.length} total={parts.length} />
        <h2 id="known-heading" className="text-h2 font-semibold">
          Profile {known.length} of {parts.length} known
        </h2>
      </div>
      {known.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Known">
          {known.map((p) => (
            <li key={p.id} className="flex items-center gap-1.5 rounded-full bg-soft px-3 py-1">
              {p.label} <TruthTag kind="fact" source="Sure" />
            </li>
          ))}
        </ul>
      )}
      {missing.length > 0 && (
        <ul className="flex flex-col gap-3" aria-label="Not known yet">
          {missing.map((p) => {
            const Icon = ICON[p.id];
            return (
              <li
                key={p.id}
                className="flex flex-col gap-2 rounded-xl border border-line bg-soft p-3"
              >
                <div className="flex items-start gap-3">
                  <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary-soft text-primary">
                    <Icon aria-hidden="true" className="size-5" />
                  </span>
                  <p className="text-muted">
                    <span className="block font-semibold text-ink">{p.label}</span>
                    <span>→ {p.unlocks}</span>
                  </p>
                </div>
                <a
                  href={TARGET[p.id]}
                  className="inline-flex min-h-11 items-center justify-center self-start rounded-full border border-secondary-border bg-secondary-bg px-4 text-small font-semibold text-secondary-fg no-underline"
                >
                  {p.step}
                </a>
              </li>
            );
          })}
        </ul>
      )}
      {read.length > 0 && (
        <div>
          <p className="font-medium">Read from your resume, not yet confirmed by you</p>
          <ul className="mt-1 flex flex-col gap-1">
            {read.slice(0, 3).map((e) => (
              <li key={e.id} className="flex flex-wrap items-center gap-2">
                <TruthTag
                  kind="fact"
                  source={`Fairly sure · from your resume line ${e.source_line}`}
                />
                <span>{e.where ?? e.situation ?? "A story"}</span>
              </li>
            ))}
          </ul>
          <Link
            to="/evidence"
            className="inline-flex min-h-11 items-center font-medium text-primary underline"
          >
            Check and confirm them
          </Link>
        </div>
      )}
      <p className="text-muted">
        <Link
          to="/me/status"
          className="inline-flex min-h-11 items-center font-medium text-primary underline"
        >
          Work status and its clocks
        </Link>
      </p>
    </section>
  );
}
