import {
  ApiError,
  type JobDetail as Job,
  useGetJob,
  usePassJob,
  useUnpassJob,
} from "@careeros/api-client";
import { type RefObject, useState } from "react";
import { Link, useNavigate } from "react-router";

import { SecondaryButton } from "../../components/button";
import { DetailPane, Tabs } from "../../components/detail-pane";
import { UndoToast } from "../../components/undo-toast";
import { DidYouSubmit } from "./did-you-submit";
import { SafeLink, safeHref } from "../../lib/safe-link";
import { STAGE_LABELS } from "../../lib/stages";
import { type RateFloor, DealFacts } from "./deal-sheet";
import { isProfileGap, seenText, shownFit } from "./format";
import { ApplyAtSource } from "./apply-at-source";
import { ContractFacts } from "./job-detail";
import {
  CompanyKindProof,
  CompanyLine,
  EligibilityRule,
  PreferencesHint,
  StatusPills,
  WhyThisJob,
  placeLine,
} from "./job-facts";
import { Glance, Honesty, StillUnknown } from "./job-glance";
import { JobRubric } from "./job-rubric";
import { WarningList } from "./job-warnings";
import { SameOpening } from "./same-opening";
import { SaveButton } from "./save-button";
import { Skeleton } from "./skeleton";
import { SkillCoverage } from "./skill-coverage";
import { SponsorHistory } from "./sponsor-history";
import { TailorSection } from "./tailor-section";
import { WorkAuthorization } from "./work-authorization";

type Props = {
  id: string;
  ids: string[];
  hrefFor: (id: string | null) => string;
  wide: boolean;
  floors: RateFloor[];
  /** Set when the person picked a job in the list, so focus moves to its title. */
  focusRef?: RefObject<boolean>;
};

type Moved = { id: string; message: string; undo: () => void };

/** One job beside the narrow list: actions, a verdict, then Overview | Requirements | Vendor | Description. */
export function JobPane({ id, ids, hrefFor, wide, floors, focusRef }: Props) {
  const navigate = useNavigate();
  const [moved, setMoved] = useState<Moved | null>(null);
  // After Apply, the job whose "Did you submit it?" is waiting for an answer.
  const [asking, setAsking] = useState<Job | null>(null);
  const pass = usePassJob();
  const unpass = useUnpassJob();
  // Pass moves on to the next job; Undo comes back and takes the Pass back.
  function moveOn(job: Job, message: string, undo?: () => void) {
    const next = ids[ids.indexOf(job.id) + 1] ?? null;
    void navigate(hrefFor(next));
    setMoved({
      id: job.id,
      message,
      undo: () => {
        undo?.();
        setMoved(null);
        void navigate(hrefFor(job.id));
      },
    });
  }
  return (
    <>
      <DetailPane
        label="Job details"
        id={id}
        ids={ids}
        hrefFor={hrefFor}
        wide={wide}
        plural="jobs"
        singular="job"
      >
        <Body
          key={id}
          jobId={id}
          floors={floors}
          focusRef={focusRef}
          onApply={(job) => {
            // The site opens in a new tab; this pane goes on, and asks when the person is back.
            void navigate(hrefFor(ids[ids.indexOf(job.id) + 1] ?? null));
            setMoved(null);
            setAsking(job);
          }}
          onPass={(job) =>
            pass.mutate(
              { jobId: job.id, data: {} },
              {
                onSuccess: () =>
                  moveOn(job, `Passed ${job.title}.`, () => unpass.mutate({ jobId: job.id })),
              },
            )
          }
        />
      </DetailPane>
      {asking && <DidYouSubmit key={asking.id} job={asking} onDone={() => setAsking(null)} />}
      {moved && !asking && (
        <UndoToast
          key={moved.id}
          message={moved.message}
          onUndo={moved.undo}
          onExpire={() => setMoved(null)}
        />
      )}
    </>
  );
}

function Body({
  jobId,
  floors,
  focusRef,
  onApply,
  onPass,
}: {
  jobId: string;
  floors: RateFloor[];
  focusRef?: RefObject<boolean>;
  onApply: (job: Job) => void;
  onPass: (job: Job) => void;
}) {
  const { data: job, error, isPending, refetch } = useGetJob(jobId);
  const [now] = useState(() => new Date());
  if (isPending) return <Skeleton />;
  if (error instanceof ApiError && error.status === 404) {
    return <p className="font-medium">This job was removed.</p>;
  }
  if (!job) {
    return (
      <p role="alert">
        This job could not be loaded.{" "}
        <button type="button" onClick={() => void refetch()} className="font-medium underline">
          Try again
        </button>
      </p>
    );
  }
  const apply = !job.closed && safeHref(job.apply_url);
  const tracked = job.my_application && job.my_application.stage !== "saved";
  const fit = shownFit(job);
  return (
    <>
      <header className="flex flex-col gap-1">
        <h2
          tabIndex={-1}
          ref={(heading) => {
            if (heading && focusRef?.current) {
              heading.focus();
              focusRef.current = false;
            }
          }}
          className="text-h1 font-semibold"
        >
          <bdi>{job.title}</bdi>
        </h2>
        <p>
          <CompanyLine job={job} />
        </p>
        <p className="flex flex-wrap items-center gap-2 text-small text-muted">
          {placeLine(job)} · {seenText(job, now)}
          <StatusPills job={job} />
        </p>
        {/* The actions stay at the top, whatever tab is open. */}
        <div className="flex flex-wrap items-center gap-3 pt-2">
          {job.closed && <span className="font-medium">This job is closed.</span>}
          {apply && (
            <span className="inline-flex min-h-11 items-center">
              <SafeLink href={apply} onClick={() => onApply(job)}>
                Apply<span className="sr-only"> on the employer's site</span>
              </SafeLink>
            </span>
          )}
          {!job.closed && (
            <Link
              to={`/jobs/${job.id}#tailor-heading`}
              className="inline-flex min-h-11 items-center font-medium text-primary underline"
            >
              Tailor resume
            </Link>
          )}
          {tracked ? (
            <Link
              to="/applications"
              className="inline-flex min-h-11 items-center font-medium text-primary underline"
            >
              Open in Applications
            </Link>
          ) : (
            <>
              <SaveButton job={job} />
              <SecondaryButton aria-label={`Pass ${job.title}`} onClick={() => onPass(job)}>
                Pass
              </SecondaryButton>
            </>
          )}
        </div>
      </header>
      <Verdict job={job} next={verdictStep(job, Boolean(apply))} />
      <Tabs
        label="Job sections"
        tabs={[
          {
            name: "Overview",
            panel: (
              <div className="flex flex-col gap-4">
                <Glance job={job} />
                <Honesty job={job} now={now} />
                <ApplyAtSource source={job.apply_at_source} />
                <WarningList flags={job.quality_flags} />
                {fit ? (
                  <WhyThisJob fit={fit} />
                ) : (
                  job.open_to_you?.state === "not_open" && <PreferencesHint job={job} />
                )}
                <EligibilityRule job={job} />
                <ContractFacts job={job} />
                <SameOpening job={job} now={now} />
                <StillUnknown job={job} />
              </div>
            ),
          },
          {
            name: "Requirements",
            panel: (
              <div className="flex flex-col gap-4">
                <SkillCoverage job={job} />
                <JobRubric jobId={job.id} />
                <WorkAuthorization facts={job.work_authorization} />
                <SponsorHistory history={job.sponsor_history} />
                {!job.closed && <TailorSection jobId={job.id} />}
              </div>
            ),
          },
          {
            name: "Vendor",
            panel: (
              <div className="flex flex-col gap-3">
                <CompanyKindProof company={job.company} />
                <DealFacts job={job} floors={floors} />
              </div>
            ),
          },
          {
            name: "Description",
            panel: (
              <div className="flex flex-col gap-2">
                {/* Plain text only: React escapes it, so a posting can never add HTML or scripts. */}
                <p className="whitespace-pre-line">{job.description}</p>
                <p className="text-small text-muted">
                  Source: <SafeLink href={job.source.url}>{job.source.name}</SafeLink>
                </p>
              </div>
            ),
          },
        ]}
      />
    </>
  );
}

function verdictStep(job: Job, canApply: boolean): string {
  if (job.closed) return "Closed: nothing to do";
  if (job.my_application && job.my_application.stage !== "saved") {
    return `In Applications: ${STAGE_LABELS[job.my_application.stage]}`;
  }
  return canApply ? "Apply on the employer's site" : "Save it to decide later";
}

/** ✓ a strength, ! a risk, → the next step; each line only when the API knows it. */
function Verdict({ job, next }: { job: Job; next: string }) {
  // A "fill in your profile" prompt is not a fact about this job.
  const reasons = shownFit(job)?.reasons.filter((r) => !isProfileGap(r));
  const strength = reasons?.find((r) => r.status === "match")?.text;
  const notOpen = job.open_to_you?.state === "not_open" ? job.open_to_you.reason : null;
  const risk =
    notOpen ??
    reasons?.find((r) => r.status === "miss")?.text ??
    job.quality_flags.find((f) => f.level === "high")?.reason;
  return (
    <ul aria-label="Verdict" className="flex flex-col gap-1 rounded-xl bg-soft p-3">
      {strength && (
        <li className="flex gap-2">
          <span aria-hidden="true">✓</span>
          <span className="sr-only">Strength: </span>
          <span>{strength}</span>
        </li>
      )}
      {risk && (
        <li className="flex gap-2">
          <span aria-hidden="true">!</span>
          <span className="sr-only">Watch: </span>
          <span>{risk}</span>
        </li>
      )}
      <li className="flex gap-2">
        <span aria-hidden="true">→</span>
        <span className="sr-only">Next: </span>
        <span className="font-medium">{next}</span>
      </li>
    </ul>
  );
}
