import {
  type BenchCardOut,
  type RateFloorOutput as RateFloor,
  type ShareInFieldsItem,
  type ShareOut,
  getListCardSharesQueryKey,
  useConvertRate,
  useGetBenchCard,
  useListCardShares,
  useShareCard,
  useStillLooking,
  useWithdrawCardShare,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { useDefaultProfile } from "../../lib/default-profile";
import { SafeLink } from "../../lib/safe-link";
import { serverReason } from "../../lib/server-reason";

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

type Pick = "place" | "skills" | "highlights" | "links";
const PICKS: [Pick, string][] = [
  ["place", "Location and remote"],
  ["skills", "Top skills"],
  ["highlights", "Highlights from my case studies"],
  ["links", "My links"],
];
type Estimate = { from: RateFloor; to: "w2" | "c2c"; amount: string };

const usd = (amount: string) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    trailingZeroDisplay: "stripIfInteger",
  }).format(Number(amount));

/** The card's lines, from the server's card (its lines already passed the private-number check).
 * A fact the person left empty is left out, never guessed. `rates` are the ones the person chose
 * to show, never the floors by themselves; an estimate says it is one. */
export function cardLines(
  card: BenchCardOut | undefined,
  {
    showStatus,
    showJob = false,
    rates: shown,
    estimate,
    picks,
  }: {
    showStatus: boolean;
    showJob?: boolean;
    rates: RateFloor[];
    estimate: Estimate | null;
    picks: Set<Pick>;
  },
): string[] {
  if (!card) return [];
  const years = card.years_experience;
  const place = [card.location, card.workplace, card.relocate && "Open to relocation"]
    .filter(Boolean)
    .join(" · ");
  const rates = [
    ...shown.map(rateText),
    estimate &&
      `about ${usd(estimate.amount)}/hr ${FLOOR_TERMS[estimate.to]} (estimate from my ${FLOOR_TERMS[estimate.from.tax_term]} rate)`,
  ]
    .filter(Boolean)
    .join(" · ");
  const skills = card.skills.map((s) => s.skill).join(", ");
  const job = [
    card.current_client,
    card.employer_of_record && `paid by ${card.employer_of_record}`,
    card.tax_type,
  ]
    .filter(Boolean)
    .join(" · ");
  return [
    card.name ?? "",
    [card.title, years != null && `${years} years of experience`].filter(Boolean).join(" · "),
    picks.has("place") ? place : "",
    rates && `Rate: ${rates}`,
    showStatus && card.work_status ? `Work status: ${card.work_status}` : "",
    showJob && job ? `Current job: ${job}` : "",
    card.available_from ? `Available: ${card.available_from}` : "",
    card.notice ? `Notice: ${card.notice}` : "",
    picks.has("skills") && skills ? `Top skills: ${skills}` : "",
    ...(picks.has("highlights") && card.highlights.length
      ? ["Highlights:", ...card.highlights.map((h) => `- ${h}`)]
      : []),
    ...(picks.has("links") ? card.links.map((l) => `${l.label}: ${l.url}`) : []),
  ].filter(Boolean);
}

/** Which parts of the card are on it now, for the share record (CO-PROF-09). */
function shownFields(
  card: BenchCardOut,
  { showStatus, rates, picks }: { showStatus: boolean; rates: RateFloor[]; picks: Set<Pick> },
): ShareInFieldsItem[] {
  const shown: [ShareInFieldsItem, unknown][] = [
    ["name", card.name],
    ["title", card.title ?? card.years_experience],
    ["location", picks.has("place") && (card.location || card.workplace || card.relocate)],
    ["rate", rates.length],
    ["work_status", showStatus && card.work_status],
    ["available", card.available_from],
    ["notice", card.notice],
    ["skills", picks.has("skills") && card.skills.length],
    ["highlights", picks.has("highlights") && card.highlights.length],
    ["links", picks.has("links") && card.links.length],
  ];
  return shown
    .filter(([, value]) => value != null && value !== false && value !== 0)
    .map(([f]) => f);
}

const HOW: Record<ShareOut["how"], string> = {
  copy: "copied",
  print: "printed",
  download: "saved as .txt",
};
const when = new Intl.DateTimeFormat("en-US", { day: "numeric", month: "short", year: "numeric" });

function SharedWith({ items }: { items: ShareOut[] }) {
  const queryClient = useQueryClient();
  const withdraw = useWithdrawCardShare({
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getListCardSharesQueryKey() }),
    },
  });
  const [asking, setAsking] = useState<string | null>(null);
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="shared-heading" className="flex flex-col gap-2 print:hidden">
      <h3 id="shared-heading" className="font-semibold">
        Shared with
      </h3>
      <ul className="flex flex-col gap-2 text-small">
        {items.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-2">
            <span dir="auto">
              {s.grantee} · {when.format(new Date(s.shared_at))} · {HOW[s.how]} ·{" "}
              {s.fields.join(", ")}
              {s.withdrawn_at && ` · withdrawn ${when.format(new Date(s.withdrawn_at))}`}
            </span>
            {!s.withdrawn_at &&
              (asking === s.id ? (
                <>
                  <SecondaryButton
                    disabled={withdraw.isPending}
                    onClick={() => withdraw.mutate({ shareId: s.id })}
                  >
                    Yes, withdraw
                  </SecondaryButton>
                  <SecondaryButton onClick={() => setAsking(null)}>Keep it</SecondaryButton>
                </>
              ) : (
                <SecondaryButton
                  aria-label={`Withdraw the card shared with ${s.grantee}`}
                  onClick={() => setAsking(s.id)}
                >
                  Withdraw
                </SecondaryButton>
              ))}
          </li>
        ))}
      </ul>
      {withdraw.isError && (
        <p role="alert" className="text-danger">
          {serverReason(withdraw.error, "That did not work. Try again.")}
        </p>
      )}
      <p className="text-muted">
        Withdrawing tells you and CareerOS that this vendor no longer has your OK. Tell the vendor
        too: CareerOS sends nothing.
      </p>
    </section>
  );
}

function download(text: string) {
  const url = URL.createObjectURL(new Blob([text + "\n"], { type: "text/plain" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "submit-card.txt";
  link.click();
  URL.revokeObjectURL(url);
}

/** A "submit me" card for vendors: shown, printed, copied or saved, never sent. */
export function SubmitCard() {
  const { profiles, profile, preferences } = useDefaultProfile();
  const bench = useGetBenchCard({ query: { enabled: !!profile } });
  const convert = useConvertRate();
  // Off each time: work status is shared only when the person chooses to, card by card.
  const [showStatus, setShowStatus] = useState(false);
  // Off each time too: many consultants must not name their client (CO-PARSE-02).
  const [showJob, setShowJob] = useState(false);
  // Off each time too: the floor is the lowest pay the person takes, so it starts the box only.
  const [showRate, setShowRate] = useState(false);
  const [typed, setTyped] = useState<Partial<Record<RateFloor["tax_term"], string>>>({});
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [picks, setPicks] = useState<Set<Pick>>(() => new Set(PICKS.map(([key]) => key)));
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  const [grantee, setGrantee] = useState("");
  const [problem, setProblem] = useState("");
  const queryClient = useQueryClient();
  const reloadShares = () =>
    queryClient.invalidateQueries({ queryKey: getListCardSharesQueryKey() });
  const shared = useListCardShares({ query: { enabled: !!profile } });
  const shareCard = useShareCard({ mutation: { onSettled: reloadShares } });
  const checkIn = useStillLooking({ mutation: { onSettled: reloadShares } });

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
  const card = bench.data;
  const floors = preferences.data?.rate_floors ?? [];
  const boxes = floors.map((floor) => ({ floor, amount: typed[floor.tax_term] ?? floor.amount }));
  const rates = showRate
    ? boxes
        .filter(({ amount }) => validAmount(amount))
        .map(({ floor, amount }) => ({ ...floor, amount }))
    : [];
  // One of W2 / C2C shown and the other not: the rate converter can work the other one out.
  const hourly = rates.filter(
    (r) => (r.tax_term === "w2" || r.tax_term === "c2c") && r.period === "hour",
  );
  const single = hourly.length === 1 ? hourly[0] : undefined;
  const other = single?.tax_term === "w2" ? "c2c" : "w2";
  // An estimate counts only for the amount it was worked out from.
  const fresh =
    estimate &&
    single &&
    estimate.from.tax_term === single.tax_term &&
    estimate.from.amount === single.amount
      ? estimate
      : null;
  const hasJob = !!(card?.current_client || card?.employer_of_record);
  const text = cardLines(card, {
    showStatus,
    showJob: showJob && hasJob,
    rates,
    estimate: fresh,
    picks,
  }).join("\n");
  const hasStatus = !!card?.work_status;
  const needed = shared.data?.still_looking_needed ?? false;
  const blocked = !text || needed || shareCard.isPending;

  /** Each copy, print or save is recorded first: who it is for and which fields (CO-PROF-09). */
  function shareData(how: ShareOut["how"]) {
    if (!grantee.trim()) {
      setProblem("Write who this card is for first.");
      return null;
    }
    if (!card) return null;
    setProblem("");
    return {
      grantee: grantee.trim(),
      how,
      fields: shownFields(card, { showStatus, rates, picks }),
      // Sent only when ticked; the API's default is false.
      ...(showJob && hasJob ? { shows_current_job: true } : {}),
    };
  }

  function act(how: ShareOut["how"], then: () => void) {
    const data = shareData(how);
    if (data) shareCard.mutate({ data }, { onSuccess: then });
  }

  /** Safari copies only inside the click itself, so the clipboard write starts now, with text
   * that arrives once the share is recorded: a refused share copies nothing. */
  function copy() {
    const data = shareData("copy");
    if (!data) return;
    let recorded = false;
    const saving = shareCard.mutateAsync({ data }).then(() => {
      recorded = true;
    });
    const failed = () => setCopied(recorded ? "no" : null);
    if (typeof ClipboardItem !== "undefined" && navigator.clipboard.write) {
      const blob = saving.then(() => new Blob([text], { type: "text/plain" }));
      navigator.clipboard
        .write([new ClipboardItem({ "text/plain": blob })])
        .then(() => setCopied("yes"), failed);
    } else {
      saving.then(() => navigator.clipboard.writeText(text)).then(() => setCopied("yes"), failed);
    }
  }

  function workOut(from: RateFloor) {
    convert.mutate(
      { data: { amount: from.amount, from_tax_type: from.tax_term as "w2" | "c2c" } },
      {
        onSuccess: (out) => {
          const match = out.cases[0]?.equivalents.find((e) => e.tax_type === other);
          setEstimate(match?.amount ? { from, to: other, amount: match.amount } : null);
        },
      },
    );
  }

  return (
    <div className="flex max-w-xl flex-col gap-4">
      <h2 id="card-heading" className="font-semibold print:hidden">
        Your submit card
      </h2>
      <p className="text-small text-muted print:hidden">
        Made from your profile, your proven skills and your case studies. Copy, print or save it for
        a vendor. CareerOS sends nothing, and never puts an SSN, birth date, visa number or ID on
        it.
      </p>
      {card && card.missing.length > 0 && (
        <p className="text-small print:hidden">
          Still to fill (not on the card): {card.missing.join(", ")}.
        </p>
      )}
      <section
        aria-labelledby="card-heading"
        className="rounded-2xl border border-line bg-surface p-4"
      >
        <p dir="auto" className="whitespace-pre-line">
          {text}
        </p>
      </section>
      {picks.has("links") && card && card.links.length > 0 && (
        <p className="mt-2 flex flex-wrap gap-3 text-small print:hidden">
          {card.links.map((l) => (
            <SafeLink key={l.url} href={l.url}>
              Open {l.label}
            </SafeLink>
          ))}
        </p>
      )}
      <fieldset className="flex flex-col gap-2 print:hidden">
        <legend className="text-small text-muted">On this card (pick per vendor)</legend>
        {PICKS.map(([key, label]) => (
          <Checkbox
            key={key}
            label={label}
            checked={picks.has(key)}
            onChange={(on) =>
              setPicks((now) => {
                const next = new Set(now);
                if (on) next.add(key);
                else next.delete(key);
                return next;
              })
            }
          />
        ))}
      </fieldset>
      {floors.length > 0 && (
        <div className="print:hidden">
          <Checkbox label="Show a rate on this card" checked={showRate} onChange={setShowRate} />
        </div>
      )}
      {showRate && (
        <fieldset className="flex flex-col gap-3 print:hidden">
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
                  className="min-h-11 w-40 rounded-full border border-line-strong bg-surface px-3"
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
      {showRate && single && (
        <div className="flex flex-wrap items-center gap-3 print:hidden">
          <SecondaryButton disabled={convert.isPending} onClick={() => workOut(single)}>
            {`Add a ${FLOOR_TERMS[other]} estimate`}
          </SecondaryButton>
          <span className="text-small text-muted">
            Worked out from your {FLOOR_TERMS[single.tax_term]} rate with the rate converter; the
            card says it is an estimate.
          </span>
        </div>
      )}
      {hasStatus && (
        <div className="print:hidden">
          <Checkbox
            label="Show my work status on this card"
            checked={showStatus}
            onChange={setShowStatus}
          />
        </div>
      )}
      {hasJob && (
        <div className="print:hidden">
          <Checkbox
            label="Show my current job on this card (client, who pays me, tax type)"
            checked={showJob}
            onChange={setShowJob}
          />
        </div>
      )}
      {needed && (
        <div className="flex flex-col gap-2 rounded-2xl bg-soft p-3 print:hidden">
          <p>
            Still looking? You have not shared your card for 14 days. Vendors keep old cards, so
            CareerOS asks before you share it again.
          </p>
          <div>
            <PrimaryButton disabled={checkIn.isPending} onClick={() => checkIn.mutate()}>
              Yes, I am still looking
            </PrimaryButton>
          </div>
        </div>
      )}
      <label className="flex flex-col gap-1 print:hidden">
        Who is this card for? (vendor or recruiter)
        <input
          value={grantee}
          maxLength={200}
          onChange={(e) => setGrantee(e.target.value)}
          className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
        />
      </label>
      <div className="flex flex-wrap items-center gap-3 print:hidden">
        <PrimaryButton disabled={blocked} onClick={copy}>
          Copy card
        </PrimaryButton>
        <SecondaryButton disabled={blocked} onClick={() => act("download", () => download(text))}>
          Download .txt
        </SecondaryButton>
        <SecondaryButton disabled={blocked} onClick={() => act("print", () => window.print())}>
          Print
        </SecondaryButton>
        <output>
          {copied === "yes" && "Copied. Paste it into your message."}
          {copied === "no" && "Could not copy. Select the card text and copy it yourself."}
        </output>
      </div>
      <p role="alert" className="text-danger print:hidden">
        {problem ||
          (shareCard.isError ? serverReason(shareCard.error, "That did not work. Try again.") : "")}
      </p>
      <SharedWith items={shared.data?.items ?? []} />
    </div>
  );
}
