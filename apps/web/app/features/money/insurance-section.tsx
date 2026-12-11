import {
  type InsurancePolicyOut,
  type InsuranceRequirementOut,
  useAddContractInsurance,
  useCreatePolicy,
  useDeletePolicy,
  useGetContractInsurance,
  useListPolicies,
  useRemoveContractInsurance,
} from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { dateText, moneyText, serverReason, useReloadMoney } from "./words";

type Kind = InsurancePolicyOut["kind"];
const input = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";
// Record<...> makes the compiler fail when the API adds a kind we have no words for.
const KIND_LABELS: Record<Kind, string> = {
  general_liability: "General liability",
  professional_liability: "Professional liability (E&O)",
  workers_comp: "Workers' comp",
  cyber: "Cyber",
  other: "Other",
};
const KINDS = Object.keys(KIND_LABELS) as Kind[];
const NEED_STATUS: Record<InsuranceRequirementOut["status"], string> = {
  ok: "Covered",
  missing: "Missing",
  too_low: "Too low",
  expiring: "Expiring",
  expired: "Expired",
};
const POLICY_STATUS: Record<InsurancePolicyOut["status"], string> = {
  ok: "In force",
  expiring: "Expiring",
  expired: "Expired",
};

function KindSelect({
  label,
  value,
  onChange,
}: {
  label: string;
  value: Kind;
  onChange: (k: Kind) => void;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="font-medium">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value as Kind)} className={input}>
        {KINDS.map((k) => (
          <option key={k} value={k}>
            {KIND_LABELS[k]}
          </option>
        ))}
      </select>
    </label>
  );
}

function Requirement({ contractId, need }: { contractId: string; need: InsuranceRequirementOut }) {
  const id = useId();
  const reload = useReloadMoney();
  const remove = useRemoveContractInsurance({ mutation: { onSettled: reload } });
  return (
    <li aria-labelledby={id} className="flex flex-wrap items-center gap-2">
      <span id={id} className="font-medium">
        {KIND_LABELS[need.kind]}: at least {moneyText(need.minimum_amount)}
      </span>
      <span className="rounded-full bg-soft px-2 text-small font-medium">
        {NEED_STATUS[need.status]}
      </span>
      <span className="w-full text-small text-muted">{need.message}</span>
      <SecondaryButton
        disabled={remove.isPending}
        onClick={() => remove.mutate({ contractId, requirementId: need.id })}
      >
        <span aria-hidden="true">Remove</span>
        <span className="sr-only">Remove the {KIND_LABELS[need.kind]} requirement</span>
      </SecondaryButton>
      {remove.isError && (
        <span role="alert" className="text-small text-danger">
          {serverReason(remove.error, "Not removed. Try again.")}
        </span>
      )}
    </li>
  );
}

function RequirementForm({ contractId }: { contractId: string }) {
  const titleId = useId();
  const reload = useReloadMoney();
  const [kind, setKind] = useState<Kind>("general_liability");
  const [minimum, setMinimum] = useState("");
  const add = useAddContractInsurance({
    mutation: { onSuccess: () => setMinimum(""), onSettled: reload },
  });
  function save(event: FormEvent) {
    event.preventDefault();
    add.mutate({ contractId, data: { kind, minimum_amount: minimum.trim() } });
  }
  return (
    <form aria-labelledby={titleId} onSubmit={save} className="flex flex-wrap items-end gap-3">
      <h4 id={titleId} className="w-full font-semibold">
        Add required cover
      </h4>
      <KindSelect label="Kind of insurance" value={kind} onChange={setKind} />
      <label className="flex flex-col gap-1">
        <span className="font-medium">Minimum cover ($)</span>
        <input
          required
          inputMode="decimal"
          value={minimum}
          onChange={(e) => setMinimum(e.target.value)}
          className={input}
        />
      </label>
      <PrimaryButton type="submit" disabled={add.isPending}>
        Add requirement
      </PrimaryButton>
      {add.isError && (
        <p role="alert" className="w-full text-danger">
          {serverReason(add.error, "Not added. This contract may already require that kind.")}
        </p>
      )}
    </form>
  );
}

function PolicyForm() {
  const titleId = useId();
  const reload = useReloadMoney();
  const empty = { insurer: "", number: "", limit: "", expires: "" };
  const [kind, setKind] = useState<Kind>("general_liability");
  const [f, setF] = useState(empty);
  const set = (key: keyof typeof empty) => (e: { target: { value: string } }) =>
    setF((old) => ({ ...old, [key]: e.target.value }));
  const create = useCreatePolicy({ mutation: { onSuccess: () => setF(empty), onSettled: reload } });
  function save(event: FormEvent) {
    event.preventDefault();
    create.mutate({
      data: {
        kind,
        insurer: f.insurer.trim(),
        policy_number: f.number.trim() || null,
        limit_amount: f.limit.trim(),
        expires_on: f.expires,
      },
    });
  }
  const field = (label: string, key: keyof typeof empty, extra: Record<string, unknown> = {}) => (
    <label className="flex flex-col gap-1">
      <span className="font-medium">{label}</span>
      <input value={f[key]} onChange={set(key)} className={input} {...extra} />
    </label>
  );
  return (
    <form aria-labelledby={titleId} onSubmit={save} className="grid gap-3 md:grid-cols-2">
      <h4 id={titleId} className="font-semibold md:col-span-2">
        Add a policy
      </h4>
      <KindSelect label="Kind" value={kind} onChange={setKind} />
      {field("Insurer", "insurer", { required: true, maxLength: 200 })}
      {field("Policy number (optional)", "number", { maxLength: 60, autoComplete: "off" })}
      {field("Cover per claim ($)", "limit", { required: true, inputMode: "decimal" })}
      {field("Expires on", "expires", { required: true, type: "date" })}
      <div className="flex items-end">
        <PrimaryButton type="submit" disabled={create.isPending}>
          Save policy
        </PrimaryButton>
      </div>
      {create.isError && (
        <p role="alert" className="text-danger md:col-span-2">
          {serverReason(create.error, "The policy could not be saved. Try again.")}
        </p>
      )}
    </form>
  );
}

function PolicyRow({ policy }: { policy: InsurancePolicyOut }) {
  const reload = useReloadMoney();
  // One policy covers every contract, and its sealed number is gone for good, so it is asked twice.
  const [asking, setAsking] = useState(false);
  const remove = useDeletePolicy({ mutation: { onSettled: reload } });
  return (
    <li className="flex flex-wrap items-center gap-2">
      <span>
        <bdi>{policy.insurer}</bdi> · {KIND_LABELS[policy.kind]} · {moneyText(policy.limit_amount)}{" "}
        · until {dateText(policy.expires_on)}
      </span>
      <span className="rounded-full bg-soft px-2 text-small font-medium">
        {POLICY_STATUS[policy.status]}
      </span>
      {asking ? (
        <fieldset className="flex flex-wrap items-center gap-2 rounded-xl bg-soft p-2">
          <legend className="text-small font-medium">
            Delete the <bdi>{policy.insurer}</bdi> policy? Every contract uses it.
          </legend>
          <SecondaryButton
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate({ policyId: policy.id }, { onSuccess: () => setAsking(false) })
            }
          >
            Yes, delete
          </SecondaryButton>
          <SecondaryButton onClick={() => setAsking(false)}>Keep it</SecondaryButton>
        </fieldset>
      ) : (
        <SecondaryButton onClick={() => setAsking(true)}>
          <span aria-hidden="true">Delete</span>
          <span className="sr-only">Delete the {policy.insurer} policy</span>
        </SecondaryButton>
      )}
      {remove.isError && (
        <span role="alert" className="w-full text-small text-danger">
          {serverReason(remove.error, "The policy was not deleted. Try again.")}
        </span>
      )}
    </li>
  );
}

/** What insurance the contract requires, checked against the policies you hold. */
export function InsuranceSection({ contractId }: { contractId: string }) {
  const needs = useGetContractInsurance(contractId);
  const policies = useListPolicies();
  const items = needs.data?.requirements ?? [];
  return (
    <section
      aria-labelledby="insurance-heading"
      className="flex flex-col gap-3 rounded-2xl border border-line p-4"
    >
      <h2 id="insurance-heading" className="text-h2 font-semibold">
        Insurance
      </h2>
      <p className="text-muted">
        Clients and vendors often ask a C2C consultant for a certificate of insurance. Add what this
        contract asks for, and the policies you hold.
      </p>
      {(needs.isPending || policies.isPending) && (
        <p aria-busy="true" className="text-muted">
          Loading insurance
        </p>
      )}
      {needs.isError && <p role="alert">The required cover could not be loaded.</p>}
      {needs.isSuccess && items.length === 0 && <p>No required cover written down yet.</p>}
      {items.length > 0 && (
        <ul aria-label="Required cover" className="flex flex-col gap-3">
          {items.map((need) => (
            <Requirement key={need.id} contractId={contractId} need={need} />
          ))}
        </ul>
      )}
      <RequirementForm contractId={contractId} />
      <h3 className="font-semibold">Your policies</h3>
      {policies.isError && <p role="alert">Your policies could not be loaded.</p>}
      {policies.isSuccess && policies.data.items.length === 0 && <p>No policies yet.</p>}
      {(policies.data?.items.length ?? 0) > 0 && (
        <ul aria-label="Your policies" className="flex flex-col gap-2">
          {policies.data?.items.map((p) => (
            <PolicyRow key={p.id} policy={p} />
          ))}
        </ul>
      )}
      <PolicyForm />
    </section>
  );
}
