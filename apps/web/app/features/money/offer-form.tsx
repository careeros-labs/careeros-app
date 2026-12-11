import { type OfferIn, useCreateOffer } from "@careeros/api-client";
import { type FormEvent, type ReactNode, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { TAX_TYPE_LABELS, useReloadMoney } from "./words";

type TaxType = OfferIn["tax_term"];
const TAX_TYPES = Object.keys(TAX_TYPE_LABELS) as TaxType[];
const input = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";

function Field({ label, children }: { label: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-small font-medium">
        {label}
      </label>
      {children(id)}
    </div>
  );
}

const orNull = (text: string) => text.trim() || null;
const numberOrNull = (text: string) => (text.trim() ? Number(text) : null);

/** Add one offer you are weighing. The money maths happens in the API. */
export function OfferForm({
  onDone,
  applicationId,
}: {
  onDone: () => void;
  applicationId?: string;
}) {
  const titleId = useId();
  const rateHint = useId();
  const reload = useReloadMoney();
  const [f, setF] = useState({
    vendor: "",
    prime: "",
    client: "",
    tax: "c2c" as TaxType,
    rate: "",
    net: "",
    start: "",
    months: "",
    replyBy: "",
    notes: "",
    payWhenPaid: false,
  });
  const set = (key: keyof typeof f) => (value: string | boolean) =>
    setF((old) => ({ ...old, [key]: value }));
  const create = useCreateOffer({ mutation: { onSuccess: onDone, onSettled: reload } });

  function save(event: FormEvent) {
    event.preventDefault();
    const data: OfferIn = {
      vendor_chain: [f.vendor, f.prime].map((v) => v.trim()).filter(Boolean),
      application_id: applicationId ?? null,
      end_client: orNull(f.client),
      tax_term: f.tax,
      rate_amount: f.rate.trim(),
      net_days: numberOrNull(f.net),
      pay_when_paid: f.payWhenPaid,
      start_date: orNull(f.start),
      duration_months: numberOrNull(f.months),
      reply_by: orNull(f.replyBy),
      notes: orNull(f.notes),
    };
    create.mutate({ data });
  }

  return (
    <form
      aria-labelledby={titleId}
      onSubmit={save}
      className="flex flex-col gap-3 rounded-2xl border border-line p-4"
    >
      <h3 id={titleId} className="font-semibold">
        Add an offer
      </h3>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Vendor">
          {(id) => (
            <input
              id={id}
              value={f.vendor}
              onChange={(e) => set("vendor")(e.target.value)}
              className={input}
            />
          )}
        </Field>
        <Field label="Prime vendor (if any)">
          {(id) => (
            <input
              id={id}
              value={f.prime}
              onChange={(e) => set("prime")(e.target.value)}
              className={input}
            />
          )}
        </Field>
        <Field label="End client">
          {(id) => (
            <input
              id={id}
              value={f.client}
              onChange={(e) => set("client")(e.target.value)}
              className={input}
            />
          )}
        </Field>
        <Field label="Pay type">
          {(id) => (
            <select
              id={id}
              value={f.tax}
              onChange={(e) => set("tax")(e.target.value)}
              className={input}
            >
              {TAX_TYPES.map((t) => (
                <option key={t} value={t}>
                  {TAX_TYPE_LABELS[t]}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Rate">
          {(id) => (
            <input
              id={id}
              required
              inputMode="decimal"
              aria-describedby={rateHint}
              value={f.rate}
              onChange={(e) => set("rate")(e.target.value)}
              className={input}
            />
          )}
        </Field>
        <p id={rateHint} className="self-end text-small text-muted">
          Dollars per hour; per year for a salary.
        </p>
        <Field label="Days until an invoice is paid">
          {(id) => (
            <input
              id={id}
              type="number"
              min={0}
              max={180}
              step={1}
              value={f.net}
              onChange={(e) => set("net")(e.target.value)}
              className={input}
            />
          )}
        </Field>
        <Field label="Start date">
          {(id) => (
            <input
              id={id}
              type="date"
              value={f.start}
              onChange={(e) => set("start")(e.target.value)}
              className={input}
            />
          )}
        </Field>
        <Field label="Length in months">
          {(id) => (
            <input
              id={id}
              type="number"
              min={0}
              max={60}
              step={1}
              value={f.months}
              onChange={(e) => set("months")(e.target.value)}
              className={input}
            />
          )}
        </Field>
        <Field label="Reply by">
          {(id) => (
            <input
              id={id}
              type="date"
              value={f.replyBy}
              onChange={(e) => set("replyBy")(e.target.value)}
              className={input}
            />
          )}
        </Field>
      </div>
      <Checkbox
        label="Pay when paid: the vendor pays you only after the client pays them"
        checked={f.payWhenPaid}
        onChange={set("payWhenPaid")}
      />
      <Field label="Notes (only you see them)">
        {(id) => (
          <textarea
            id={id}
            rows={2}
            value={f.notes}
            onChange={(e) => set("notes")(e.target.value)}
            className={`${input} py-2`}
          />
        )}
      </Field>
      {create.isError && (
        <p role="alert" className="text-danger">
          The offer could not be saved. Check the fields and try again.
        </p>
      )}
      <div className="flex gap-2">
        <PrimaryButton type="submit" busy={create.isPending}>
          Save offer
        </PrimaryButton>
        <SecondaryButton onClick={onDone}>Cancel</SecondaryButton>
      </div>
    </form>
  );
}
