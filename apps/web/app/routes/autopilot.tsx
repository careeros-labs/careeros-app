import { useSearchParams } from "react-router";

import { Chip } from "../components/chip";
import { WeeklyReview } from "../features/insights/weekly-review";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const autopilot = placeById("autopilot");

export default function Autopilot() {
  const [url, setUrl] = useSearchParams();
  const runs = url.get("tab") === "runs";

  // The weekly review is the default tab, so it leaves the URL.
  function choose(tab: "review" | "runs") {
    setUrl((current) => {
      const next = new URLSearchParams(current);
      if (tab === "runs") next.set("tab", "runs");
      else next.delete("tab");
      return next;
    });
  }

  return (
    <>
      <PageHeader title={autopilot.label} purpose={autopilot.purpose} />
      <fieldset className="mb-6 flex gap-1.5">
        <legend className="sr-only">Show</legend>
        <Chip selected={!runs} onClick={() => choose("review")}>
          Weekly review
        </Chip>
        <Chip selected={runs} onClick={() => choose("runs")}>
          Autopilot runs
        </Chip>
      </fieldset>
      {runs ? <p className="text-muted">Autopilot runs: coming soon.</p> : <WeeklyReview />}
    </>
  );
}
