import {
  ApiError,
  type RtrCheckOut,
  type RtrFingerprintHit,
  type RtrIn,
  RtrInTaxTerm,
  useCheckRtr,
  useCreateRtr,
} from "@careeros/api-client";
import { type ChangeEvent, type FormEvent, type ReactNode, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { focusOnOpen } from "../../lib/focus-later";
import { TAX_LABELS, dateText, useReloadNetwork } from "./words";

type Fields = {
  vendor: string;
  title: string;
  end_client: string;
  prime_vendor: string;
  rate: string;
  tax_term: string;
  signed: string;
  expires: string;
  rtr_text: string;
  notes: string;
  override_reason: string;
};
type Holder = { vendor: string; end_client: string | null; signed_at: string };
type Notice = {
  holders: Holder[];
  canOverride: boolean;
  avoided: boolean;
  avoidReason: string | null;
  clientUnknown: boolean;
  risky: string | null; // the vendor's trust line, only when it shows a warning
  sameJob: RtrFingerprintHit[]; // CO-RTR-07: matched facts within 7 days; a warning only
};

const DEFAULT_DAYS = 90;
const box = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";

function plusDays(date: string, days: number): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function blank(): Fields {
  // The person's own calendar day, written as YYYY-MM-DD.
  const today = new Date().toLocaleDateString("en-CA");
  const empty = { vendor: "", title: "", end_client: "", prime_vendor: "", rate: "", tax_term: "" };
  return { ...empty, signed: today, expires: "", rtr_text: "", notes: "", override_reason: "" };
}

const expiry = (f: Fields) => f.expires || (f.signed ? plusDays(f.signed, DEFAULT_DAYS) : "");

function fieldProblems(f: Fields): Partial<Record<keyof Fields, string>> {
  const rate = Number(f.rate);
  return Object.fromEntries(
    [
      ["vendor", !f.vendor.trim() && "Write the vendor's name."],
      ["title", !f.title.trim() && "Write the job title."],
      ["rate", f.rate && !(rate >= 0 && rate <= 10000) && "Write a rate from 0 to 10,000."],
    ].filter(([, error]) => error),
  );
}

function bodyOf(f: Fields, blanket: boolean): RtrIn {
  const text = (value: string) => value.trim() || null;
  return {
    vendor: f.vendor.trim(),
    title: f.title.trim(),
    end_client: text(f.end_client),
    prime_vendor: text(f.prime_vendor),
    rate_per_hour: text(f.rate),
    tax_term: Object.values(RtrInTaxTerm).find((t) => t === f.tax_term) ?? null,
    // Midday UTC keeps the picked day the same day in every time zone.
    signed_at: f.signed ? `${f.signed}T12:00:00Z` : null,
    expires_on: expiry(f) || null,
    rtr_text: text(f.rtr_text),
    blanket,
    notes: text(f.notes),
  };
}

function fromCheck(out: RtrCheckOut): Notice | null {
  const risky = out.vendor_trust.level === "risky" ? out.vendor_trust.summary : null;
  const sameJob = out.same_job_hints ?? [];
  if (out.conflicts.length === 0 && !out.vendor_avoided && !risky && sameJob.length === 0)
    return null;
  return {
    holders: out.conflicts,
    canOverride: !out.blocked,
    avoided: out.vendor_avoided ?? false,
    avoidReason: out.avoid_reason ?? null,
    clientUnknown: out.client_unknown,
    risky,
    sameJob,
  };
}

function fromConflict(error: unknown): Notice | null {
  if (!(error instanceof ApiError) || error.code !== "rtr_conflict") return null;
  // The rtr_conflict details shape from the contract: the holder and whether a reason may skip it.
  const held = error.details as Holder & { can_override: boolean };
  return {
    holders: [held],
    canOverride: held.can_override,
    avoided: false,
    avoidReason: null,
    clientUnknown: false,
    risky: null,
    sameJob: [],
  };
}

function failureText(error: unknown): string {
  return error instanceof ApiError && error.code === "idempotency_key_reused"
    ? "This RTR was already sent with other details. Check the list before trying again."
    : "Could not log the RTR. Try again.";
}

type NoticeProps = {
  notice: Notice;
  vendor: string;
  reason: ReactNode;
  saving: boolean;
  onKeep: () => void;
  onLogAnyway: () => void;
  onClose: () => void;
};

/** Before a second vendor is logged: who holds the opening, and what the person can do. */
function ConflictNotice({
  notice,
  vendor,
  reason,
  saving,
  onKeep,
  onLogAnyway,
  onClose,
}: NoticeProps) {
  const id = useId();
  const [holder] = notice.holders;
  let title = "Check this vendor first";
  // A same job or opening is proven; a similar title or a likely copy is only a guess.
  // One block: the same-job facts say it all, so the older holder line is left out for that vendor.
  const sameJob = notice.sameJob.length > 0;
  const holders = notice.holders.filter((h) => !notice.sameJob.some((j) => j.vendor === h.vendor));
  if (holder && !notice.canOverride) title = "Another vendor holds this job";
  else if (sameJob) title = "Another vendor may have sent you for this job";
  else if (holder) title = "Maybe the same job";
  else if (notice.avoided) title = "You marked this vendor avoid";
  return (
    <dialog
      role="alertdialog"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-body`}
      ref={(el) => {
        if (el && !el.open) el.showModal();
      }}
      onClose={onClose}
      className="mx-auto mt-[12vh] w-[min(32rem,calc(100%-2rem))] rounded-card border border-line bg-surface p-0 text-ink backdrop:bg-soft/80"
    >
      <div className="flex flex-col gap-3 p-5">
        <h2 id={`${id}-title`} className="text-h2 font-semibold">
          {title}
        </h2>
        <div id={`${id}-body`} className="flex flex-col gap-2">
          {holders.map((h) => (
            <p key={`${h.vendor}-${h.signed_at}`}>
              <bdi className="font-semibold">{h.vendor}</bdi> already holds your RTR
              {h.end_client && (
                <>
                  {" "}
                  at <bdi>{h.end_client}</bdi>
                </>
              )}
              , signed {dateText(h.signed_at)}.
            </p>
          ))}
          {holder && !notice.canOverride && (
            <p>
              It is the same job, so a second vendor cannot be logged. Two submissions for one job
              can get you rejected.
            </p>
          )}
          {holder && notice.canOverride && !sameJob && (
            <p>
              It looks like the same opening. Two vendors submitting you for one job can get you
              rejected. Log it only if you are sure it is a different job.
            </p>
          )}
          {notice.sameJob.map((hit) => (
            <div key={hit.rtr_id} className="flex flex-col gap-1">
              <p>
                <bdi className="font-semibold">{hit.vendor}</bdi> gave you an RTR{" "}
                {hit.days_apart === 0 ? "today" : `${hit.days_apart} days ago`} that matches on:
              </p>
              <ul className="list-disc pl-5">
                {hit.facts.map((f) => (
                  <li key={f.fact}>
                    {f.fact}: <bdi>{f.ours}</bdi>
                    {f.ours === f.theirs ? (
                      ""
                    ) : (
                      <>
                        {" "}
                        (theirs: <bdi>{f.theirs}</bdi>)
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
          {notice.sameJob.length > 0 && (
            <p>
              Two vendors sending you to one job can get you rejected. Ask the vendor to confirm the
              client has not seen you yet. You can still log it.
            </p>
          )}
          {notice.avoided && (
            <p className="text-warn">
              You marked <bdi>{vendor}</bdi> avoid
              {notice.avoidReason ? (
                <>
                  : <bdi>{notice.avoidReason}</bdi>
                </>
              ) : null}
              .
            </p>
          )}
          {notice.risky && <p className="text-warn">{notice.risky}</p>}
          {notice.clientUnknown && (
            <p className="text-small">
              The end client is not named, so this vendor could submit you anywhere.
            </p>
          )}
        </div>
        {holder && notice.canOverride && reason}
        <div className="flex flex-wrap gap-2">
          {holder ? (
            <PrimaryButton onClick={onKeep}>Keep {holder.vendor}</PrimaryButton>
          ) : (
            <PrimaryButton onClick={onClose}>Cancel</PrimaryButton>
          )}
          {(!holder || notice.canOverride) && (
            <SecondaryButton busy={saving} onClick={onLogAnyway}>
              Log it anyway
            </SecondaryButton>
          )}
        </div>
      </div>
    </dialog>
  );
}

/** "Log an RTR": asks the API who holds this opening before anything is saved. */
export function RtrForm({ onDone }: { onDone: () => void }) {
  const id = useId();
  // A new Idempotency-Key whenever the RTR changes: a resend of the same RTR is then saved once.
  const [draft, setDraft] = useState(() => ({ fields: blank(), key: crypto.randomUUID() }));
  const [blanket, setBlanket] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<keyof Fields, string>>>({});
  const [notice, setNotice] = useState<Notice | null>(null);
  const [noReason, setNoReason] = useState(false);
  const sending = useRef(false);
  const reload = useReloadNetwork();
  const fields = draft.fields;

  const checkRtr = useCheckRtr();
  const create = useCreateRtr({
    request: { headers: { "Idempotency-Key": draft.key } },
    mutation: {
      onSuccess: () => {
        void reload();
        onDone();
      },
      onError: (error) => setNotice(fromConflict(error) ?? null),
    },
  });

  const change = (next: Partial<Fields>) =>
    setDraft({ fields: { ...fields, ...next }, key: crypto.randomUUID() });

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (sending.current) return;
    const found = fieldProblems(fields);
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    sending.current = true;
    const body = bodyOf(fields, blanket);
    try {
      const out = await checkRtr.mutateAsync({
        data: {
          vendor: body.vendor,
          title: body.title,
          end_client: body.end_client,
          rate_per_hour: body.rate_per_hour,
          rtr_text: body.rtr_text,
        },
      });
      const warning = fromCheck(out);
      if (warning) setNotice(warning);
      else await create.mutateAsync({ data: body });
    } catch {
      // Shown below through the mutations' errors.
    } finally {
      sending.current = false;
    }
  }

  function logAnyway() {
    const needsReason = (notice?.holders.length ?? 0) > 0;
    const reason = fields.override_reason.trim();
    setNoReason(needsReason && !reason);
    if (needsReason && !reason) return;
    const data = { ...bodyOf(fields, blanket), override_reason: needsReason ? reason : null };
    create.mutate({ data });
  }

  const control = (key: keyof Fields) => ({
    id: `${id}-${key}`,
    value: fields[key],
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      change({ [key]: event.target.value }),
    "aria-invalid": errors[key] ? true : undefined,
    "aria-describedby": errors[key] ? `${id}-${key}-error` : undefined,
  });
  const field = (key: keyof Fields, label: string, input: ReactNode, wide = false) => (
    <div className={`flex flex-col gap-1 ${wide ? "sm:col-span-2" : ""}`}>
      <label htmlFor={`${id}-${key}`} className="text-small font-medium">
        {label}
      </label>
      {input}
      {errors[key] && (
        <p id={`${id}-${key}-error`} className="text-small text-danger">
          {errors[key]}
        </p>
      )}
    </div>
  );

  const failure = checkRtr.isError
    ? "Could not check this RTR. Try again."
    : create.isError && !notice
      ? failureText(create.error)
      : null;

  const reason = (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-reason`} className="text-small font-medium">
        Why log a second vendor? (needed)
      </label>
      <textarea
        id={`${id}-reason`}
        maxLength={500}
        value={fields.override_reason}
        onChange={(e) => change({ override_reason: e.target.value })}
        aria-invalid={noReason ? true : undefined}
        aria-describedby={noReason ? `${id}-reason-error` : undefined}
        className={`${box} py-2`}
      />
      {noReason && (
        <p id={`${id}-reason-error`} className="text-small text-danger">
          Write why, so you remember later.
        </p>
      )}
    </div>
  );

  return (
    <form
      aria-label="Log an RTR"
      noValidate
      onSubmit={(event) => void submit(event)}
      className="grid gap-3 rounded-2xl border border-line bg-surface p-4 sm:grid-cols-2"
    >
      {/* The form replaces the button that opened it, so the focus starts in its first field. */}
      {field(
        "vendor",
        "Vendor",
        <input {...control("vendor")} ref={focusOnOpen} maxLength={200} className={box} />,
      )}
      {field("title", "Job title", <input {...control("title")} maxLength={200} className={box} />)}
      {field(
        "end_client",
        "End client",
        <input {...control("end_client")} maxLength={200} className={box} />,
      )}
      {field(
        "prime_vendor",
        "Prime vendor",
        <input {...control("prime_vendor")} maxLength={200} className={box} />,
      )}
      {field(
        "rate",
        "Rate per hour ($)",
        <input
          {...control("rate")}
          type="number"
          inputMode="decimal"
          min="0"
          step="any"
          className={box}
        />,
      )}
      {field(
        "tax_term",
        "Tax term",
        <select {...control("tax_term")} className={box}>
          <option value="">Not sure</option>
          {Object.values(RtrInTaxTerm).map((t) => (
            <option key={t} value={t}>
              {TAX_LABELS[t]}
            </option>
          ))}
        </select>,
      )}
      {field("signed", "Signed on", <input {...control("signed")} type="date" className={box} />)}
      {field(
        "expires",
        `Ends on (${DEFAULT_DAYS} days after signing unless you change it)`,
        <input {...control("expires")} value={expiry(fields)} type="date" className={box} />,
      )}
      {field(
        "rtr_text",
        "RTR text (paste the email or document)",
        <>
          <textarea {...control("rtr_text")} maxLength={20000} rows={3} className={`${box} py-2`} />
          <p className="text-small text-muted">
            We call it the same job when the client, title, a rate within 10% and at least 2 of the
            top 3 skills match within 7 days.
          </p>
        </>,
        true,
      )}
      {field(
        "notes",
        "Notes",
        <textarea {...control("notes")} maxLength={2000} rows={2} className={`${box} py-2`} />,
        true,
      )}
      <label className="flex items-center gap-2 sm:col-span-2">
        <input
          type="checkbox"
          checked={blanket}
          onChange={(e) => {
            setBlanket(e.target.checked);
            change({});
          }}
          className="size-5"
        />
        Blanket RTR: the vendor may submit me for any job at this end client
      </label>
      {failure && (
        <p role="alert" className="text-danger sm:col-span-2">
          {failure}
        </p>
      )}
      <div className="flex gap-2 sm:col-span-2">
        <PrimaryButton type="submit" busy={checkRtr.isPending || create.isPending}>
          Save RTR
        </PrimaryButton>
        <SecondaryButton onClick={onDone}>Cancel</SecondaryButton>
      </div>
      {notice && (
        <ConflictNotice
          notice={notice}
          vendor={fields.vendor.trim()}
          reason={reason}
          saving={create.isPending}
          onKeep={onDone}
          onLogAnyway={logAnyway}
          onClose={() => setNotice(null)}
        />
      )}
    </form>
  );
}
