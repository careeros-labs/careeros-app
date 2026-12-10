import { ComingUp, useComingUpStatus } from "../features/applications/coming-up";
import {
  WaitingApplications,
  useWaitingStatus,
} from "../features/applications/waiting-applications";
import { TodayJobs, useTodayJobsStatus } from "../features/jobs/today-jobs";
import { PlanSection } from "../features/plan/plan-section";
import { LegalReconfirm, useLegalReconfirmStatus } from "../features/profile/legal-reconfirm";
import { SetupBlock, useSetupStatus } from "../features/profile/setup-block";
import { H1bGraceLine, useH1bGraceStatus } from "../features/status/h1b-grace-line";
import { PageHeader } from "../shell/page-header";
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
  ].every((status) => status === "empty");
  return (
    <>
      <PageHeader title={today.label} purpose={today.purpose} />
      <div className="flex max-w-3xl flex-col gap-8">
        <SetupBlock />
        <LegalReconfirm />
        <H1bGraceLine />
        <WaitingApplications />
        <TodayJobs />
        <ComingUp />
        <PlanSection />
        {done && (
          <p className="text-h1 font-semibold">
            You're done for today.
            <span className="mt-1 block text-body font-normal text-muted">
              New jobs collect here until tomorrow.
            </span>
          </p>
        )}
      </div>
    </>
  );
}
