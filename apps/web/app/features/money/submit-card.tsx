import {
  type ContactDetails,
  type PreferencesOutput,
  type RateFloorOutput as RateFloor,
  useGetContact,
  useListAnswers,
} from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { PrimaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { useDefaultProfile } from "../../lib/default-profile";
import { WORK_STATUS_LABELS } from "../../lib/job-labels";

const FLOOR_TERMS: Record<RateFloor["tax_term"], string> = {
  c2c: "C2C",
  w2: "W2",
  "1099": "1099",
  full_time: "Full time",
};
const PERIOD_WORDS: Record<RateFloor["period"], string> = {
  hour: "hour",
  day: "day",
  week: "week",
  month: "month",
  year: "year",
  unknown: "time",
};
const PER: Record<RateFloor["period"], string> = {
  hour: "/hr",
  day: "/day",
  week: "/wk",
  month: "/mo",
  year: "/yr",
  unknown: "",
};

function rateText(floor: RateFloor): string {
  const amount = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: floor.currency,
    trailingZeroDisplay: "stripIfInteger",
  }).format(Number(floor.amount));
  return `${amount}${PER[floor.period]} ${FLOOR_TERMS[floor.tax_term]}`;
}

const AMOUNT = /^[0-9]{1,7}(\.[0-9]{1,2})?$/;
const validAmount = (amount: string) => AMOUNT.test(amount) && Number(amount) > 0;

/** The card's lines; a fact the person left empty is left out, never guessed. `rates` are the
 * ones the person chose to show, never the floors by themselves. */
export function cardLines(
  contact: ContactDetails | undefined,
  preferences: PreferencesOutput | undefined,
  answers: Record<string, unknown>,
  { showStatus, rates: shown }: { showStatus: boolean; rates: RateFloor[] },
): string[] {
  const name = [contact?.first_name, contact?.last_name].filter(Boolean).join(" ");
  const title = contact?.current_title ?? preferences?.titles?.[0];
  const years = contact?.years_experience;
  const place = [contact?.city, contact?.state].filter(Boolean).join(", ");
  const rates = shown.map(rateText).join(" · ");
  const status = preferences?.work_status_consent ? preferences.work_status : null;
  const skills = (preferences?.skills ?? []).slice(0, 8).join(", ");
  const text = (key: string) => (typeof answers[key] === "string" ? answers[key] : "");
  return [
    name,
    [title, years != null && `${years} years of experience`].filter(Boolean).join(" · "),
    place,
    rates && `Rate: ${rates}`,
    showStatus && status ? `Work status: ${WORK_STATUS_LABELS[status]}` : "",
    text("start_date") && `Available: ${text("start_date")}`,
    text("notice_period") && `Notice: ${text("notice_period")}`,
    skills && `Top skills: ${skills}`,
  ].filter(Boolean);
}

/** A "submit me" card for vendors: shown and copied, never sent. */
export function SubmitCard() {
  const { profiles, profile, preferences } = useDefaultProfile();
  const contact = useGetContact(profile?.id ?? "", { query: { enabled: !!profile } });
  const answers = useListAnswers(profile?.id ?? "", { query: { enabled: !!profile } });
  // Off each time: work status is shared only when the person chooses to, card by card.
  const [showStatus, setShowStatus] = useState(false);
  // Off each time too: the floor is the lowest pay the person takes, so it starts the box only.
  const [showRate, setShowRate] = useState(false);
  const [typed, setTyped] = useState<Partial<Record<RateFloor["tax_term"], string>>>({});
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);

  if (profiles.isSuccess && !profile) {
    return (
      <p className="py-6">
        Your card is made from your profile.{" "}
        <Link to="/me" className="font-medium text-primary underline">
          Fill in your profile
        </Link>
      </p>
    );
  }
  const byKey = Object.fromEntries((answers.data?.items ?? []).map((a) => [a.key, a.answer]));
  const floors = preferences.data?.rate_floors ?? [];
  const boxes = floors.map((floor) => ({ floor, amount: typed[floor.tax_term] ?? floor.amount }));
  const rates = showRate
    ? boxes
        .filter(({ amount }) => validAmount(amount))
        .map(({ floor, amount }) => ({ ...floor, amount }))
    : [];
  const text = cardLines(contact.data, preferences.data, byKey, { showStatus, rates }).join("\n");
  const hasStatus = !!(preferences.data?.work_status && preferences.data.work_status_consent);

  return (
    <div className="flex max-w-xl flex-col gap-4">
      <h2 id="card-heading" className="font-semibold">
        Your submit card
      </h2>
      <p className="text-small text-muted">
        Made from your profile: your title, skills and answers. Copy it into a message to a vendor.
        CareerOS sends nothing.
      </p>
      <section
        aria-labelledby="card-heading"
        className="rounded-2xl border border-line bg-surface p-4"
      >
        <p dir="auto" className="whitespace-pre-line">
          {text}
        </p>
      </section>
      {floors.length > 0 && (
        <Checkbox label="Show a rate on this card" checked={showRate} onChange={setShowRate} />
      )}
      {showRate && (
        <fieldset className="flex flex-col gap-3">
          <legend className="text-small text-muted">
            Starts at your lowest pay from your profile. Raise it before you copy.
          </legend>
          {boxes.map(({ floor, amount }) => {
            const id = `rate-${floor.tax_term}`;
            const bad = !validAmount(amount);
            return (
              <div key={floor.tax_term} className="flex flex-col gap-1">
                <label htmlFor={id} className="font-medium">
                  {`${FLOOR_TERMS[floor.tax_term]} rate (${floor.currency} per ${PERIOD_WORDS[floor.period]})`}
                </label>
                <input
                  id={id}
                  inputMode="decimal"
                  value={amount}
                  aria-invalid={bad || undefined}
                  aria-describedby={bad ? `${id}-error` : undefined}
                  onChange={(event) =>
                    setTyped((now) => ({ ...now, [floor.tax_term]: event.target.value.trim() }))
                  }
                  className="min-h-9 w-40 rounded-full border border-line-strong bg-surface px-3"
                />
                {bad && (
                  <p id={`${id}-error`} className="text-danger">
                    Enter an amount like 85 or 85.50.
                  </p>
                )}
              </div>
            );
          })}
        </fieldset>
      )}
      {hasStatus && (
        <Checkbox
          label="Show my work status on this card"
          checked={showStatus}
          onChange={setShowStatus}
        />
      )}
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton
          disabled={!text}
          onClick={() =>
            navigator.clipboard.writeText(text).then(
              () => setCopied("yes"),
              () => setCopied("no"),
            )
          }
        >
          Copy card
        </PrimaryButton>
        <output>
          {copied === "yes" && "Copied. Paste it into your message."}
          {copied === "no" && "Could not copy. Select the card text and copy it yourself."}
        </output>
      </div>
    </div>
  );
}
