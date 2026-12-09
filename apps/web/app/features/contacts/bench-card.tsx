import { useGetContact, useGetMe } from "@careeros/api-client";
import { useId, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { useDefaultProfile } from "../../lib/default-profile";
import { LoadError } from "../../lib/load-error";
import { benchCardText } from "./bench-card-text";

const box = "rounded-xl border border-line-strong bg-surface px-3";

/** The card the user copies to vendors: saved facts only, nothing is sent. */
export function BenchCard() {
  const { profiles, profile, preferences } = useDefaultProfile();
  const details = useGetContact(profile?.id ?? "", { query: { enabled: !!profile } });
  const me = useGetMe();
  const [showWorkStatus, setShowWorkStatus] = useState(false);
  const [available, setAvailable] = useState("");
  const [earlierRoles, setEarlierRoles] = useState("");
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);
  const id = useId();

  let body;
  if (profiles.isError || preferences.isError || details.isError) {
    const error = profiles.error ?? preferences.error ?? details.error;
    const retry = () =>
      void Promise.all([profiles.refetch(), preferences.refetch(), details.refetch()]);
    body = <LoadError what="Your profile" error={error} onRetry={retry} />;
  } else if (profiles.isPending || (profile && (preferences.isPending || details.isPending))) {
    body = <p className="text-muted">Loading your card…</p>;
  } else if (!profile) {
    body = (
      <p className="text-muted">
        The card is made from your profile.{" "}
        <Link to="/me" className="font-medium text-primary underline">
          Set up your profile
        </Link>{" "}
        first.
      </p>
    );
  } else {
    const text = benchCardText({
      details: details.data ?? null,
      preferences: preferences.data ?? null,
      accountName: me.data?.name ?? null,
      showWorkStatus,
      available,
      earlierRoles,
    });
    const copy = () =>
      navigator.clipboard.writeText(text).then(
        () => setCopied("yes"),
        () => setCopied("no"),
      );
    body = (
      <>
        <Checkbox
          label="Show my work status"
          checked={showWorkStatus}
          onChange={(checked) => {
            setShowWorkStatus(checked);
            setCopied(null);
          }}
        />
        <label htmlFor={`${id}-available`} className="text-small font-medium">
          Available from
        </label>
        <input
          id={`${id}-available`}
          maxLength={60}
          placeholder="2 weeks notice"
          value={available}
          onChange={(event) => setAvailable(event.target.value)}
          className={`${box} min-h-9`}
        />
        <label htmlFor={`${id}-roles`} className="text-small font-medium">
          Earlier roles, one per line
        </label>
        <textarea
          id={`${id}-roles`}
          rows={2}
          maxLength={300}
          placeholder="ETL Developer at Example Bank (2021–2023)"
          value={earlierRoles}
          onChange={(event) => setEarlierRoles(event.target.value)}
          className={`${box} py-2`}
        />
        <p className="text-small text-muted">
          Available from and earlier roles are not saved yet. The rest comes from your profile.
        </p>
        <label htmlFor={`${id}-text`} className="text-small font-medium">
          Card to copy
        </label>
        <textarea id={`${id}-text`} readOnly rows={10} value={text} className={`${box} py-2`} />
        <div className="flex flex-wrap items-center gap-2">
          <SecondaryButton onClick={() => void copy()}>Copy</SecondaryButton>
          <output className="text-small">
            {copied === "yes" && "Copied. CareerOS never sends it."}
            {copied === "no" && "Could not copy. Select the card text and copy it yourself."}
          </output>
        </div>
      </>
    );
  }

  return (
    <section aria-labelledby={`${id}-title`} className="flex flex-col gap-2">
      <h2 id={`${id}-title`} className="text-h2 font-semibold">
        Your bench card
      </h2>
      {body}
    </section>
  );
}
