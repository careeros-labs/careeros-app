import {
  type AutopilotSettingsOut,
  type RunOut,
  getGetAutopilotSettingsQueryKey,
  getListAutopilotRunsQueryKey,
  useGetAutopilotSettings,
  useListAutopilotRuns,
  usePauseAutopilot,
  usePrepareAutopilotRuns,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Chip } from "../../components/chip";
import { LoadError } from "../../lib/load-error";
import { pauseUntilForSevenDays } from "../../lib/pause-until";
import { RunRow } from "./run-row";
import { AutonomyLevels } from "./autonomy-levels";
import { SettingsForm } from "./settings-form";

type State = RunOut["state"];
// Tab order and the words for each state, with what an empty tab says.
const TABS: [State, string, string][] = [
  ["queued", "Queued", "Nothing is waiting to be checked."],
  ["needs_you", "Needs you", "Nothing needs you right now."],
  ["ready_for_you", "Ready for you", "Nothing is ready yet. Prepare today's list."],
  ["submitted", "Submitted", "You have not marked any run submitted yet."],
  ["failed", "Failed", "No failed runs."],
  ["skipped", "Skipped", "No skipped runs."],
];
const DEFAULT_TAB: State = "needs_you";
const day = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });
const placeholder = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;

function PauseControl({ settings }: { settings: AutopilotSettingsOut }) {
  const queryClient = useQueryClient();
  const pause = usePauseAutopilot({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetAutopilotSettingsQueryKey(), saved),
    },
  });
  if (!settings.paused || !settings.pause_until) {
    const pauseAWeek = () => {
      const until = pauseUntilForSevenDays();
      pause.mutate({ data: { until } });
    };
    return (
      <SecondaryButton busy={pause.isPending} onClick={pauseAWeek}>
        Pause for 7 days
      </SecondaryButton>
    );
  }
  return (
    <output
      aria-label="Autopilot is paused"
      className="flex flex-wrap items-center gap-3 rounded-card bg-warn-bg px-4 py-3"
    >
      <span>
        Paused until {day.format(new Date(settings.pause_until))}. Nothing new is prepared; your
        list stays as it is.
      </span>
      <SecondaryButton
        busy={pause.isPending}
        onClick={() => pause.mutate({ data: { until: null } })}
      >
        Resume now
      </SecondaryButton>
    </output>
  );
}

/** CO-PROF-09: 14 quiet days pause the list too, until the person answers on their card. */
function StillLooking() {
  return (
    <output
      aria-label="Autopilot waits for your answer"
      className="flex flex-wrap items-center gap-3 rounded-card bg-warn-bg px-4 py-3"
    >
      <span>
        Still looking? You have not shared your card or checked in for 14 days, so nothing new is
        prepared.
      </span>
      <Link to="/money?tab=card" className="font-medium text-primary underline">
        Answer &quot;Still looking?&quot; to restart
      </Link>
    </output>
  );
}

function PrepareButton() {
  const queryClient = useQueryClient();
  // One key per list asked for: a double click or a retry after an error makes nothing twice.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const prepare = usePrepareAutopilotRuns({
    request: { headers: { "Idempotency-Key": key } },
    mutation: {
      onSuccess: () => {
        setKey(crypto.randomUUID());
        void queryClient.invalidateQueries({ queryKey: getListAutopilotRunsQueryKey() });
      },
    },
  });
  return (
    <div className="flex flex-wrap items-center gap-3">
      <PrimaryButton busy={prepare.isPending} onClick={() => prepare.mutate()}>
        {prepare.isPending ? "Preparing…" : "Prepare today's list"}
      </PrimaryButton>
      <output>
        {prepare.data?.message}
        {prepare.data?.stopped === "off" && (
          <>
            {" "}
            <a href="#autopilot-settings-heading" className="font-medium text-primary underline">
              Go to the autopilot settings
            </a>
          </>
        )}
        {prepare.isError && "Could not prepare the list. Try again."}
      </output>
    </div>
  );
}

function RunTabs() {
  const [url, setUrl] = useSearchParams();
  const wanted = url.get("state") ?? DEFAULT_TAB;
  const tab = TABS.find(([state]) => state === wanted) ?? TABS.find(([s]) => s === DEFAULT_TAB);
  if (!tab) throw new Error("the default tab is missing");
  // shortcut: shows the newest 100 runs of a tab; add "Show more" with next_cursor when lists grow.
  const runs = useListAutopilotRuns({ state: tab[0], limit: 100 });

  function choose(state: State) {
    setUrl((current) => {
      const next = new URLSearchParams(current);
      if (state === DEFAULT_TAB) next.delete("state");
      else next.set("state", state);
      return next;
    });
  }

  let body;
  if (runs.isPending) body = placeholder;
  else if (runs.isError)
    body = <LoadError what="Your runs" error={runs.error} onRetry={() => void runs.refetch()} />;
  else if (runs.data.items.length === 0) body = <p className="text-muted">{tab[2]}</p>;
  else
    body = (
      <ul aria-label={tab[1]} className="flex flex-col gap-3">
        {runs.data.items.map((run) => (
          <RunRow key={`${run.id}-${run.version}`} run={run} />
        ))}
      </ul>
    );
  return (
    <>
      <fieldset className="flex flex-wrap gap-1.5">
        <legend className="sr-only">Runs to show</legend>
        {TABS.map(([state, label]) => (
          <Chip kind="choice" key={state} selected={state === tab[0]} onClick={() => choose(state)}>
            {label} {runs.data?.counts[state] ?? ""}
          </Chip>
        ))}
      </fieldset>
      {body}
    </>
  );
}

export function AutopilotRuns() {
  const settings = useGetAutopilotSettings();
  let form;
  if (settings.isPending) form = placeholder;
  else if (settings.isError)
    form = (
      <LoadError
        what="Your settings"
        error={settings.error}
        onRetry={() => void settings.refetch()}
      />
    );
  else form = <SettingsForm initial={settings.data} />;
  return (
    <div className="flex flex-col gap-8">
      {settings.data?.still_looking_due && <StillLooking />}
      {settings.data && <PauseControl settings={settings.data} />}
      <section aria-labelledby="autopilot-runs-heading" className="flex flex-col gap-3">
        <h2 id="autopilot-runs-heading" className="text-h2 font-semibold">
          Today's list
        </h2>
        <PrepareButton />
        <p className="font-medium">Only Submitted means the employer got it.</p>
        <RunTabs />
      </section>
      <section aria-labelledby="autopilot-settings-heading" className="flex flex-col gap-3">
        <h2 id="autopilot-settings-heading" className="text-h2 font-semibold">
          Settings
        </h2>
        {form}
      </section>
      <AutonomyLevels />
    </div>
  );
}
