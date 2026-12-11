import {
  ApiError,
  type InvoiceOut,
  getExportInvoicesUrl,
  useCreateInvoice,
  useDraftInvoiceReminder,
  useListContracts,
  useListInvoices,
  useSummarizeInvoices,
  useUpdateInvoice,
} from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { serverReason } from "../../lib/server-reason";
import { dateText, moneyText, todayUtc, useReloadMoney } from "./words";

const input = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";
const pill = "rounded-full bg-soft px-2 text-small font-medium";
const monthWords = new Intl.DateTimeFormat("en-GB", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const monthText = (month: string) => monthWords.format(new Date(`${month}-01T00:00:00Z`));

function statusText(invoice: InvoiceOut): string {
  switch (invoice.status) {
    case "draft":
      return "Draft";
    case "open":
      return "Open";
    case "overdue":
      return `Overdue: ${invoice.days_late} days`;
    case "paid":
      return "Paid";
    case "short_paid":
      return "Short paid";
  }
}

function problem(error: unknown): string {
  if (error instanceof ApiError && error.code === "conflict") {
    return "This contract already has an invoice with that number.";
  }
  return serverReason(error, "That did not work. Try again.");
}

function Reminder({ invoiceId }: { invoiceId: string }) {
  const id = useId();
  const draft = useDraftInvoiceReminder(invoiceId);
  if (draft.isPending) return <output>Writing the draft…</output>;
  if (draft.isError) return <p role="alert">{problem(draft.error)}</p>;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="font-medium">
        Reminder email to copy
      </label>
      <textarea
        id={id}
        readOnly
        rows={7}
        value={`Subject: ${draft.data.subject}\n\n${draft.data.body}`}
        className={`${input} py-2`}
      />
      <p className="text-small text-muted">{draft.data.note}</p>
    </div>
  );
}

function InvoiceCard({ invoice }: { invoice: InvoiceOut }) {
  const id = useId();
  const reload = useReloadMoney();
  const [reminding, setReminding] = useState(false);
  const [paying, setPaying] = useState(false);
  const [received, setReceived] = useState(invoice.amount);
  const update = useUpdateInvoice({ mutation: { onSettled: reload } });
  const facts = [
    `${dateText(invoice.period_start)} – ${dateText(invoice.period_end)}`,
    invoice.hours && `${Number(invoice.hours)} hours`,
    invoice.due_on && `due ${dateText(invoice.due_on)}`,
  ].filter(Boolean);
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-2 rounded-2xl border border-line p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={id} className="font-semibold">
          <bdi>{invoice.number}</bdi> · <bdi>{invoice.client ?? "Client unknown"}</bdi>
        </h3>
        <span className={pill}>{moneyText(invoice.amount)}</span>
        <span className={pill}>{statusText(invoice)}</span>
      </div>
      <p className="text-small text-muted">{facts.join(" · ")}</p>
      <div className="flex flex-wrap gap-2">
        {invoice.status === "draft" && (
          <SecondaryButton
            busy={update.isPending}
            onClick={() => update.mutate({ invoiceId: invoice.id, data: { sent_on: todayUtc() } })}
          >
            Mark sent
          </SecondaryButton>
        )}
        {(invoice.status === "open" || invoice.status === "overdue") && !paying && (
          <SecondaryButton onClick={() => setPaying(true)}>Mark paid</SecondaryButton>
        )}
        {(invoice.status === "open" || invoice.status === "overdue") && (
          <SecondaryButton
            busy={update.isPending}
            onClick={() => update.mutate({ invoiceId: invoice.id, data: { sent_on: null } })}
          >
            Undo sent
          </SecondaryButton>
        )}
        {(invoice.status === "paid" || invoice.status === "short_paid") && (
          <SecondaryButton
            busy={update.isPending}
            onClick={() => update.mutate({ invoiceId: invoice.id, data: { paid_on: null } })}
          >
            Undo payment
          </SecondaryButton>
        )}
        {(invoice.status === "overdue" || invoice.status === "short_paid") && !reminding && (
          <SecondaryButton onClick={() => setReminding(true)}>Reminder email</SecondaryButton>
        )}
      </div>
      {paying && (
        <form
          aria-label="Record the payment"
          onSubmit={(e) => {
            e.preventDefault();
            update.mutate(
              {
                invoiceId: invoice.id,
                data: { paid_on: todayUtc(), paid_amount: received.trim() },
              },
              { onSuccess: () => setPaying(false) },
            );
          }}
          className="flex flex-wrap items-end gap-2"
        >
          <label className="flex flex-col gap-1">
            <span className="font-medium">Amount received ($)</span>
            <input
              required
              inputMode="decimal"
              value={received}
              onChange={(e) => setReceived(e.target.value)}
              className={input}
            />
          </label>
          <PrimaryButton type="submit" busy={update.isPending}>
            Save payment
          </PrimaryButton>
          <SecondaryButton onClick={() => setPaying(false)}>Cancel</SecondaryButton>
        </form>
      )}
      {reminding && <Reminder invoiceId={invoice.id} />}
      {update.isError && (
        <p role="alert" className="text-small text-danger">
          {problem(update.error)}
        </p>
      )}
    </article>
  );
}

function InvoiceForm({ onDone, contractId }: { onDone: () => void; contractId?: string }) {
  const titleId = useId();
  const reload = useReloadMoney();
  const contracts = useListContracts();
  const [f, setF] = useState({
    contract: contractId ?? "",
    number: "",
    from: "",
    to: "",
    hours: "",
    amount: "",
    sent: "",
    net: "",
  });
  const set = (key: keyof typeof f) => (e: { target: { value: string } }) =>
    setF((old) => ({ ...old, [key]: e.target.value }));
  const create = useCreateInvoice({ mutation: { onSuccess: onDone, onSettled: reload } });
  function save(event: FormEvent) {
    event.preventDefault();
    create.mutate({
      data: {
        contract_id: f.contract,
        number: f.number.trim(),
        period_start: f.from,
        period_end: f.to,
        hours: f.hours.trim() || null,
        amount: f.amount.trim(),
        sent_on: f.sent || null,
        net_days: f.net.trim() ? Number(f.net) : null,
      },
    });
  }
  const field = (label: string, key: keyof typeof f, extra: Record<string, unknown> = {}) => (
    <label className="flex flex-col gap-1">
      <span className="font-medium">{label}</span>
      <input value={f[key]} onChange={set(key)} className={input} {...extra} />
    </label>
  );
  return (
    <form
      aria-labelledby={titleId}
      onSubmit={save}
      className="flex flex-col gap-3 rounded-2xl border border-line p-4"
    >
      <h3 id={titleId} className="font-semibold">
        Add an invoice
      </h3>
      {contracts.isError && <p role="alert">Contracts could not be loaded.</p>}
      <div className="grid gap-3 md:grid-cols-2">
        <label className="flex flex-col gap-1">
          <span className="font-medium">Contract</span>
          <select required value={f.contract} onChange={set("contract")} className={input}>
            <option value="">Choose a contract</option>
            {(contracts.data?.items ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.client ?? "Client unknown"}
              </option>
            ))}
          </select>
        </label>
        {field("Invoice number", "number", { required: true, maxLength: 50 })}
        {field("Work from", "from", { type: "date", required: true })}
        {field("Work to", "to", { type: "date", required: true })}
        {field("Hours (optional)", "hours", { type: "number", min: 0, step: 0.25 })}
        {field("Amount ($)", "amount", { inputMode: "decimal", required: true })}
        {field("Sent on (optional)", "sent", { type: "date" })}
        {field("Days until paid (optional)", "net", { type: "number", min: 0, max: 180, step: 1 })}
      </div>
      {create.isError && (
        <p role="alert" className="text-danger">
          {problem(create.error)}
        </p>
      )}
      <div className="flex gap-2">
        <PrimaryButton type="submit" busy={create.isPending}>
          Save invoice
        </PrimaryButton>
        <SecondaryButton onClick={onDone}>Cancel</SecondaryButton>
      </div>
    </form>
  );
}

/** Invoices for C2C and 1099 contracts: totals per month, each invoice, and reminders to copy.
 * With a contract, only that contract's invoices (the month totals stay for all contracts). */
export function InvoicesTab({ contractId }: { contractId?: string }) {
  const captionId = useId();
  const [adding, setAdding] = useState(false);
  // shortcut: the first page (25 newest invoices); add "Show more" when people keep more.
  const invoices = useListInvoices(contractId ? { contract_id: contractId } : undefined);
  const summary = useSummarizeInvoices({ query: { enabled: !contractId } });
  let list;
  if (invoices.isPending) {
    list = (
      <div aria-busy="true" className="h-40 rounded-card bg-soft">
        <span className="sr-only">Loading invoices</span>
      </div>
    );
  } else if (isForbidden(invoices.error)) list = <NoAccess />;
  else if (invoices.isError) {
    list = (
      <div role="alert" className="flex flex-col items-start gap-2 py-6">
        <p>Invoices could not be loaded.</p>
        <SecondaryButton onClick={() => void invoices.refetch()}>Try again</SecondaryButton>
      </div>
    );
  } else if (invoices.data.items.length === 0) {
    list = <p className="py-6">No invoices yet. Add one when you bill a contract.</p>;
  } else {
    list = (
      <div className="flex flex-col gap-3">
        {invoices.data.items.map((i) => (
          <InvoiceCard key={i.id} invoice={i} />
        ))}
      </div>
    );
  }
  const months = summary.data?.months ?? [];
  return (
    <section aria-labelledby="invoices-heading" className="flex flex-col gap-4">
      <h2 id="invoices-heading" className="sr-only">
        Invoices
      </h2>
      <div className="flex flex-wrap items-center gap-3">
        {!adding && <PrimaryButton onClick={() => setAdding(true)}>Add an invoice</PrimaryButton>}
        {/* A plain link: the browser saves the CSV file; the generated client would read it as JSON. */}
        <a href={getExportInvoicesUrl()} download className="font-medium text-primary underline">
          Download invoices (CSV)
        </a>
      </div>
      {adding && <InvoiceForm contractId={contractId} onDone={() => setAdding(false)} />}
      {summary.isError && <p role="alert">Monthly totals could not be loaded.</p>}
      {!contractId && months.length > 0 && (
        <table aria-labelledby={captionId} className="w-full text-left">
          <caption id={captionId} className="text-left font-semibold">
            Money by month
          </caption>
          <thead>
            <tr>
              <th scope="col">Month of work</th>
              <th scope="col">Invoiced</th>
              <th scope="col">Paid</th>
              <th scope="col">Still owed</th>
            </tr>
          </thead>
          <tbody>
            {months.map((m) => (
              <tr key={m.month}>
                <th scope="row">{monthText(m.month)}</th>
                <td>{moneyText(m.invoiced)}</td>
                <td>{moneyText(m.paid)}</td>
                <td>{moneyText(m.owed)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list}
    </section>
  );
}
