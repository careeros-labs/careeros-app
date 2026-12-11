import {
  type VendorOut,
  VendorInKind,
  useCreateVendor,
  useGetVendor,
  useGetVendorTrust,
  useListVendors,
  useUpdateVendor,
} from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Chip } from "../../components/chip";
import { LogoTile } from "../../components/logo-tile";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { PeopleSection, WarmContacts } from "./network-people";
import { RtrCard } from "./rtr-card";
import { KIND_LABELS, dateText, rateText, useReloadNetwork } from "./words";

const box = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";

/** Facts counted from the person's own RTRs, never a verdict on the vendor. */
function Scorecard({ card }: { card: VendorOut["scorecard"] }) {
  if (card.rtrs === 0) return <p className="text-small text-muted">No RTRs yet</p>;
  const rows: [string, string | null][] = [
    ["RTRs", `${card.rtrs} RTR${card.rtrs === 1 ? "" : "s"} · ${card.active_rtrs} active`],
    [
      "Rates",
      card.min_rate_per_hour &&
        rateText(card.min_rate_per_hour, card.max_rate_per_hour ?? undefined),
    ],
    ["End clients", card.end_clients.join(", ") || null],
    // The API decides when there are enough for a percent (30); below that only "x of n".
    [
      "Answers",
      card.submissions > 0
        ? `${card.replies} of ${card.submissions} submission${card.submissions === 1 ? "" : "s"} answered` +
          (card.reply_rate.enough_data ? ` · ${card.reply_rate.text}` : "")
        : null,
    ],
    [
      "First and last RTR",
      card.first_rtr_at &&
        card.last_rtr_at &&
        `${dateText(card.first_rtr_at)} – ${dateText(card.last_rtr_at)}`,
    ],
  ];
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 text-small">
      {rows.map(([label, value]) =>
        value ? (
          <div key={label} className="contents">
            <dt className="text-muted">{label}</dt>
            <dd>
              <bdi>{value}</bdi>
            </dd>
          </div>
        ) : null,
      )}
    </dl>
  );
}

/** One calm line each, from the person's own RTRs and applications only (never a rating). */
function RowFacts({ card }: { card: VendorOut["scorecard"] }) {
  if (card.rtrs === 0) return <p className="text-small text-muted">No RTRs yet</p>;
  const last = card.last_rtr_at ? ` · last RTR ${dateText(card.last_rtr_at)}` : "";
  const lines = [
    `Open RTRs: ${card.active_rtrs}${last}`,
    card.submissions > 0 &&
      `Your history: ${card.replies} of ${card.submissions} submission${card.submissions === 1 ? "" : "s"} answered` +
        (card.reply_rate.enough_data ? ` · ${card.reply_rate.text}` : ""),
    card.min_rate_per_hour &&
      `${rateText(card.min_rate_per_hour, card.max_rate_per_hour ?? undefined)} · from your RTRs` +
        (card.last_rtr_at ? `, last ${dateText(card.last_rtr_at)}` : ""),
  ].filter(Boolean);
  return (
    <div className="flex flex-col text-small">
      {lines.map((line) => (
        <p key={String(line)}>
          <bdi>{line}</bdi>
        </p>
      ))}
    </div>
  );
}

function AvoidLine({ vendor }: { vendor: Pick<VendorOut, "avoid" | "avoid_reason"> }) {
  if (!vendor.avoid) return null;
  return (
    <p className="text-small font-medium text-warn">
      {vendor.avoid_reason ? `You marked avoid: ${vendor.avoid_reason}` : "You marked avoid"}
    </p>
  );
}

/** Add a vendor (no `vendor`) or edit one; the name is fixed once the vendor exists. */
function VendorForm({ vendor, onDone }: { vendor?: VendorOut; onDone: () => void }) {
  const id = useId();
  const [name, setName] = useState("");
  const [kind, setKind] = useState<string>(vendor?.kind ?? "");
  const [notes, setNotes] = useState(vendor?.notes ?? "");
  const [avoid, setAvoid] = useState(vendor?.avoid ?? false);
  const [reason, setReason] = useState(vendor?.avoid_reason ?? "");
  const [noName, setNoName] = useState(false);
  const reload = useReloadNetwork();
  const done = { onSuccess: onDone, onSettled: reload };
  const create = useCreateVendor({ mutation: done });
  const update = useUpdateVendor({ mutation: done });
  const saving = create.isPending || update.isPending;

  function submit(event: FormEvent) {
    event.preventDefault();
    const data = {
      kind: Object.values(VendorInKind).find((k) => k === kind) ?? null,
      notes: notes.trim() || null,
      avoid,
      avoid_reason: avoid ? reason.trim() || null : null,
    };
    if (vendor) return update.mutate({ vendorId: vendor.id, data });
    setNoName(!name.trim());
    if (name.trim()) create.mutate({ data: { ...data, name: name.trim() } });
  }

  const label = vendor ? `Edit ${vendor.name}` : "Add a vendor";
  return (
    <form
      aria-label={label}
      noValidate
      onSubmit={submit}
      className="grid gap-3 rounded-2xl border border-line bg-surface p-4 sm:grid-cols-2"
    >
      {!vendor && (
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-name`} className="text-small font-medium">
            Name
          </label>
          <input
            id={`${id}-name`}
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
            aria-invalid={noName ? true : undefined}
            aria-describedby={noName ? `${id}-name-error` : undefined}
            className={box}
          />
          {noName && (
            <p id={`${id}-name-error`} className="text-small text-danger">
              Write the vendor's name.
            </p>
          )}
        </div>
      )}
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-kind`} className="text-small font-medium">
          Kind
        </label>
        <select
          id={`${id}-kind`}
          value={kind}
          onChange={(e) => setKind(e.target.value)}
          className={box}
        >
          <option value="">Not sure</option>
          {Object.values(VendorInKind).map((k) => (
            <option key={k} value={k}>
              {KIND_LABELS[k]}
            </option>
          ))}
        </select>
      </div>
      <div className="flex flex-col gap-1 sm:col-span-2">
        <label htmlFor={`${id}-notes`} className="text-small font-medium">
          Notes
        </label>
        <textarea
          id={`${id}-notes`}
          maxLength={4000}
          rows={2}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          className={`${box} py-2`}
        />
      </div>
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={avoid}
          onChange={(e) => setAvoid(e.target.checked)}
          className="size-5"
        />
        Avoid this vendor
      </label>
      {avoid && (
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-reason`} className="text-small font-medium">
            Why avoid?
          </label>
          <input
            id={`${id}-reason`}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            className={box}
          />
        </div>
      )}
      {(create.isError || update.isError) && (
        <p role="alert" className="text-danger sm:col-span-2">
          Could not save the vendor. Try again.
        </p>
      )}
      <div className="flex gap-2 sm:col-span-2">
        <PrimaryButton type="submit" busy={saving}>
          Save vendor
        </PrimaryButton>
        <SecondaryButton onClick={onDone}>Cancel</SecondaryButton>
      </div>
    </form>
  );
}

function VendorCard({ vendor }: { vendor: VendorOut }) {
  const id = useId();
  const [editing, setEditing] = useState(false);
  if (editing) return <VendorForm vendor={vendor} onDone={() => setEditing(false)} />;
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-2 rounded-card border border-line p-3"
    >
      <h2 id={id} className="flex items-center gap-2 font-semibold">
        <LogoTile name={vendor.name} small />
        <Link to={{ search: `?vendor=${vendor.id}` }} className="text-primary underline">
          <bdi>{vendor.name}</bdi>
        </Link>
      </h2>
      {vendor.kind && <p className="text-small text-muted">{KIND_LABELS[vendor.kind]}</p>}
      <AvoidLine vendor={vendor} />
      <RowFacts card={vendor.scorecard} />
      <div>
        <SecondaryButton aria-label={`Edit ${vendor.name}`} onClick={() => setEditing(true)}>
          Edit
        </SecondaryButton>
      </div>
    </article>
  );
}

function Failed({ what, retry }: { what: string; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2 py-6">
      <p>{what} could not be loaded.</p>
      <SecondaryButton onClick={retry}>Try again</SecondaryButton>
    </div>
  );
}

const skeleton = (
  <div
    aria-hidden="true"
    className="h-40 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
  />
);

/** Signs for and against the vendor, from the person's own mail, jobs and RTRs: a warning only. */
function TrustLine({ vendorId }: { vendorId: string }) {
  const trust = useGetVendorTrust(vendorId);
  if (trust.isError) return <p className="text-small text-muted">Trust could not be checked.</p>;
  if (!trust.data) return null;
  const risky = trust.data.level === "risky";
  return (
    <p className={risky ? "text-small font-medium text-warn" : "text-small text-muted"}>
      {trust.data.summary}
    </p>
  );
}

function VendorPanel({ vendorId }: { vendorId: string }) {
  const vendor = useGetVendor(vendorId);
  const [editing, setEditing] = useState(false);
  const back = (
    <Link to={{ search: "" }} className="font-medium text-primary underline">
      All vendors
    </Link>
  );
  if (vendor.isPending) return skeleton;
  if (isForbidden(vendor.error)) return <NoAccess />;
  if (vendor.isError) return <Failed what="This vendor" retry={() => void vendor.refetch()} />;
  const v = vendor.data;
  return (
    <section aria-labelledby="vendor-name" className="flex flex-col gap-3">
      <div>{back}</div>
      <h2 id="vendor-name" className="flex items-center gap-3 text-h2 font-semibold">
        <LogoTile name={v.name} />
        <bdi>{v.name}</bdi>
      </h2>
      {v.kind && <p className="text-small text-muted">{KIND_LABELS[v.kind]}</p>}
      <AvoidLine vendor={v} />
      <TrustLine vendorId={v.id} />
      {v.notes && <p className="whitespace-pre-wrap">{v.notes}</p>}
      <Scorecard card={v.scorecard} />
      {editing ? (
        <VendorForm vendor={v} onDone={() => setEditing(false)} />
      ) : (
        <div>
          <SecondaryButton onClick={() => setEditing(true)}>Edit</SecondaryButton>
        </div>
      )}
      <h3 className="pt-2 font-semibold">RTRs with this vendor</h3>
      {v.rtrs.length === 0 ? (
        <p className="text-muted">No RTRs with this vendor yet.</p>
      ) : (
        v.rtrs.map((rtr) => <RtrCard key={rtr.id} rtr={rtr} />)
      )}
    </section>
  );
}

function VendorList() {
  const [url, setUrl] = useSearchParams();
  const [adding, setAdding] = useState(false);
  const avoidOnly = url.get("avoid") === "1";
  const vendors = useListVendors(avoidOnly ? { avoid: true } : undefined);

  let list;
  if (vendors.isPending) list = skeleton;
  else if (isForbidden(vendors.error)) list = <NoAccess />;
  else if (vendors.isError) list = <Failed what="Vendors" retry={() => void vendors.refetch()} />;
  else if (vendors.data.items.length === 0) {
    list = (
      <p className="py-6">
        {avoidOnly
          ? "No vendor is marked avoid."
          : "No vendors yet. Add one, or log an RTR and its vendor is added for you."}
      </p>
    );
  } else {
    list = (
      <div className="grid gap-3 md:grid-cols-2">
        {vendors.data.items.map((v) => (
          <VendorCard key={v.id} vendor={v} />
        ))}
      </div>
    );
  }

  return (
    <section aria-label="Vendors" className="flex flex-col gap-2 lg:gap-4">
      <div className="flex flex-wrap items-center gap-3">
        {!adding && <PrimaryButton onClick={() => setAdding(true)}>Add a vendor</PrimaryButton>}
        <Chip selected={avoidOnly} onClick={() => setUrl(avoidOnly ? {} : { avoid: "1" })}>
          Avoided only
        </Chip>
      </div>
      {adding && <VendorForm onDone={() => setAdding(false)} />}
      <WarmContacts />
      {list}
      <PeopleSection />
    </section>
  );
}

/** Vendors with their scorecards; `?vendor=<id>` opens one with its RTRs. */
export function VendorsTab() {
  const [url] = useSearchParams();
  const open = url.get("vendor");
  return open ? <VendorPanel vendorId={open} /> : <VendorList />;
}
