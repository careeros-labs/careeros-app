import { useGetDataCounts, useGetMailStatus } from "@careeros/api-client";
import { Link } from "react-router";

import { EffortLine } from "../features/autopilot/effort";
import { ComingUp, useComingUpStatus } from "../features/applications/coming-up";
import { useWaitingStatus } from "../features/applications/waiting-applications";
import { TodayJobs, useTodayJobsStatus } from "../features/jobs/today-jobs";
import { PlanSection } from "../features/plan/plan-section";
import { LegalReconfirm, useLegalReconfirmStatus } from "../features/profile/legal-reconfirm";
import { RunwayLine, useRunwayLine } from "../features/money/runway";
import { SetupBlock, useSetupStatus } from "../features/profile/setup-block";
import { MoneyClockLine } from "../features/money-clock/money-clock";
import { H1bGraceLine, useH1bGraceStatus } from "../features/status/h1b-grace-line";
import { DigestCard } from "../features/today/digest-card";
import { TodayHero } from "../features/today/hero";
import { WeekRhythm } from "../features/today/week-rhythm";
import { NextInterview, TodayBoard } from "../features/today/today-board";
import { placeById } from "../shell/places";

const today = placeById("today");

// Each block loads and fails on its own; the page only puts them in order.
export default function Today() {
  const done = [
    useSetupStatus().status,
    useLegalReconfirmStatus(),
    useH1bGraceStatus(),
    useWaitingStatus(),
    useTodayJobsStatus(),
    useComingUpStatus(),
    useRunwayLine().status,
  ].every((status) => status === "empty");
  // "Done" is only true when there was something to do. No applications and no kept mail means
  // CareerOS has seen nothing yet.
  const counts = useGetDataCounts();
  // undefined until the status has loaded: then nothing is said about mail.
  const mailConnected = useGetMailStatus().data?.connected;
  const seenNothing =
    counts.isSuccess &&
    !counts.data.items.some((c) => c.key === "applications" || c.key === "mail_messages");
  return (
    <>
      {/* A short header: the one-line answer below is what Today is for, and it must start high on a phone. */}
      <title>{`${today.label} · CareerOS`}</title>
      <div className="flex flex-col">
        <h1 className="mb-3 text-h1 font-semibold">{today.label}</h1>
        {/* On a phone the hero goes last: the brief must stay within 250 px of the top. */}
        <div className="order-last mt-6 md:order-none md:mt-0 md:mb-6">
          <TodayHero />
        </div>
        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <div className="flex min-w-0 flex-col gap-6">
            <TodayBoard quiet={done} />
            <DigestCard />
            <WeekRhythm />
            <RunwayLine />
            <SetupBlock />
            <LegalReconfirm />
            <H1bGraceLine />
            <MoneyClockLine />
          </div>
          <div className="flex min-w-0 flex-col gap-6">
            <TodayJobs />
            <NextInterview />
            <ComingUp />
          </div>
          <details className="rounded-card border border-line p-4 xl:col-span-2">
            <summary className="min-h-11 cursor-pointer font-semibold">
              Plan your week
              <span className="block font-normal text-muted">
                Weekly targets, today&apos;s tasks, profile reminders and a summary to share.
              </span>
            </summary>
            <div className="pt-3">
              <PlanSection showIdeas={false} />
            </div>
          </details>
          {done && seenNothing && (
            <p className="text-h1 font-semibold xl:col-span-2">
              Nothing to show yet.
              <span className="mt-1 block text-body font-normal text-muted">
                {mailConnected === true && "Gmail is connected; no job mail has been kept yet. "}
                {mailConnected === false && (
                  <>
                    No mail, applications or saved jobs are here yet.{" "}
                    <Link to="/settings" className="underline">
                      Connect Gmail
                    </Link>{" "}
                    or{" "}
                  </>
                )}
                <Link to="/applications/import" className="underline">
                  {mailConnected === false ? "import" : "Import"} your applications
                </Link>{" "}
                to start.
              </span>
            </p>
          )}
          {done && counts.isSuccess && !seenNothing && (
            <p className="text-h1 font-semibold xl:col-span-2">
              You're done for today.
              <span className="mt-1 block text-body font-normal text-muted">
                New jobs collect here until tomorrow.
              </span>
            </p>
          )}
          <EffortLine />
        </div>
      </div>
    </>
  );
}
