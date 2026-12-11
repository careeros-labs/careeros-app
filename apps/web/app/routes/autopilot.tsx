import { useSearchParams } from "react-router";

import { Chip } from "../components/chip";
import { ActivityFeed } from "../features/activity/activity-feed";
import { AutopilotRuns } from "../features/autopilot/autopilot-runs";
import { WeeklyReview } from "../features/insights/weekly-review";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const autopilot = placeById("autopilot");

export default function Autopilot() {
  const [url, setUrl] = useSearchParams();
  const tab = url.get("tab");

  // The weekly review is the default tab, so it leaves the URL.
  function choose(chosen: "review" | "runs" | "activity") {
    setUrl((current) => {
      const next = new URLSearchParams(current);
      if (chosen !== "review") next.set("tab", chosen);
      else next.delete("tab");
      return next;
    });
  }

  return (
    <>
      <PageHeader title={autopilot.label} purpose={autopilot.purpose} />
      <fieldset className="mb-6 flex gap-1.5">
        <legend className="sr-only">Show</legend>
        <Chip kind="choice" selected={!tab} onClick={() => choose("review")}>
          Weekly review
        </Chip>
        <Chip kind="choice" selected={tab === "runs"} onClick={() => choose("runs")}>
          Autopilot runs
        </Chip>
        <Chip kind="choice" selected={tab === "activity"} onClick={() => choose("activity")}>
          What CareerOS did
        </Chip>
      </fieldset>
      {tab === "runs" ? (
        <AutopilotRuns />
      ) : tab === "activity" ? (
        <ActivityFeed />
      ) : (
        <WeeklyReview />
      )}
    </>
  );
}
