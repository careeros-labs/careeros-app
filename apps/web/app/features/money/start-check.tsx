import {
  type StartCheckStepOut,
  useGetContractStartCheck,
  usePutStartCheckSwitch,
  useTickContractStartStep,
  useUntickContractStartStep,
} from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";
import { serverReason } from "../../lib/server-reason";
import { useReloadMoney } from "./words";

const box = "flex flex-col gap-3 rounded-2xl border border-line p-4";
const linkButton = "self-start text-small text-primary underline";

function Step({
  step,
  saving,
  onTick,
}: {
  step: StartCheckStepOut;
  saving: boolean;
  onTick: () => void;
}) {
  const id = `start-${step.key}`;
  return (
    <li className="flex gap-2">
      <input
        id={id}
        type="checkbox"
        checked={step.done_at !== null}
        disabled={saving}
        onChange={onTick}
        className="mt-1"
      />
      <div className="flex flex-col items-start">
        <label htmlFor={id} className="font-medium">
          {step.title}
        </label>
        {step.quiet && (
          <span className="rounded-full bg-warn-bg px-2 py-0.5 text-small font-medium text-warn">
            Quiet for 5 days
          </span>
        )}
        <span className="text-small text-muted">{step.why}</span>
        <Link to={step.path} className="text-small text-primary underline">
          Open
          <span className="sr-only"> for {step.title}</span>
        </Link>
      </div>
    </li>
  );
}

/** From the accept until the first approved timesheet: the start steps and a few vendors to keep
 * warm. It goes away by itself after the first approved timesheet. Nothing is ever sent. */
export function StartCheck({ contractId }: { contractId: string }) {
  const check = useGetContractStartCheck(contractId);
  const reload = useReloadMoney();
  const done = { mutation: { onSettled: reload } };
  const tick = useTickContractStartStep(done);
  const untick = useUntickContractStartStep(done);
  const turn = usePutStartCheckSwitch(done);
  // Set at once (isPending turns true a moment later), and cleared only after the reload that
  // onSettled returns: a second click before then would send the opposite change.
  const [saving, setSaving] = useState<string[]>([]);
  if (check.isPending) return <div aria-hidden="true" className="h-16 rounded-card bg-soft" />;
  if (check.isError) {
    return (
      <LoadError what="The start check" error={check.error} onRetry={() => void check.refetch()} />
    );
  }
  const { on, active, steps, vendors } = check.data;
  if (!on) {
    return (
      <p className="text-small text-muted">
        The start check is off.{" "}
        <button
          type="button"
          onClick={() => turn.mutate({ data: { on: true } })}
          className={linkButton}
        >
          Turn it back on
        </button>
      </p>
    );
  }
  if (!active) return null;
  const failed = tick.error ?? untick.error ?? turn.error;
  return (
    <section aria-labelledby="start-check-heading" className={box}>
      <h2 id="start-check-heading" className="text-h2 font-semibold">
        Between offer and start
      </h2>
      <p>An offer is not a start date yet. Keeping a few vendors warm costs little.</p>
      <ul aria-label="Start steps" className="flex flex-col gap-3">
        {steps.map((step) => (
          <Step
            key={step.key}
            step={step}
            saving={saving.includes(step.key)}
            onTick={() => {
              setSaving((now) => [...now, step.key]);
              (step.done_at === null ? tick : untick).mutate(
                { contractId, step: step.key },
                { onSettled: () => setSaving((now) => now.filter((k) => k !== step.key)) },
              );
            }}
          />
        ))}
      </ul>
      {vendors.length > 0 ? (
        <>
          <p className="font-medium">
            Keep warm until your first timesheet:{" "}
            {vendors.length === 1 ? "this vendor" : `these ${vendors.length} vendors`} answered you
            most recently.
          </p>
          <ul className="list-disc pl-5 *:py-1">
            {vendors.map((v) => (
              <li key={v.firm}>
                <Link
                  to={`/network?${new URLSearchParams({ tab: "rtr", vendor: v.firm })}`}
                  className="text-primary underline"
                >
                  <bdi>{v.firm}</bdi>
                </Link>
                {v.name && (
                  <>
                    {" "}
                    (<bdi>{v.name}</bdi>)
                  </>
                )}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-muted">No other vendors written down yet.</p>
      )}
      <p className="text-small text-muted">CareerOS sends nothing. You write to them yourself.</p>
      {failed && (
        <p role="alert" className="text-danger">
          {serverReason(failed, "Not saved. Try again.")}
        </p>
      )}
      <button
        type="button"
        onClick={() => turn.mutate({ data: { on: false } })}
        className={linkButton}
      >
        Turn this off
      </button>
    </section>
  );
}
