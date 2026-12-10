import {
  getGetAutopilotSettingsQueryKey,
  useGetAutopilotSettings,
  usePauseAutopilot,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../components/button";
import { UndoToast } from "../components/undo-toast";

const WEEK = 7 * 86_400_000;
const link = "font-medium text-primary underline";

/**
 * "Autopilot: Ask each time" or "Paused". Tapping explains first; Pause asks to confirm, then offers Undo.
 * A pause stops preparing new jobs only: Gmail reading continues.
 */
export function AutopilotPill() {
  const queryClient = useQueryClient();
  const settings = useGetAutopilotSettings();
  const panel = useId();
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [undo, setUndo] = useState(false);
  const pause = usePauseAutopilot({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetAutopilotSettingsQueryKey(), saved),
    },
  });
  // Escape closes the explanation; listening to the whole page is an outside system, so an effect.
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        setConfirming(false);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  if (!settings.data) return null;

  const { paused, mode } = settings.data;
  const label = paused
    ? "Paused"
    : mode === "careful"
      ? "Autopilot: Ask each time"
      : "Autopilot: Off";
  const close = () => {
    setOpen(false);
    setConfirming(false);
  };

  function pauseForAWeek() {
    const until = new Date(Date.now() + WEEK).toISOString().slice(0, 10);
    pause.mutate(
      { data: { until } },
      {
        onSuccess: () => {
          close();
          setUndo(true);
        },
      },
    );
  }

  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panel}
        onClick={() => (open ? close() : setOpen(true))}
        className="inline-flex min-h-11 max-w-full items-center gap-2 truncate rounded-full border border-line-strong px-3 text-small font-medium hover:bg-soft md:min-h-9"
      >
        <span
          aria-hidden="true"
          className={`size-2 shrink-0 rounded-full ${paused ? "bg-line-strong" : "bg-primary"}`}
        />
        <span className="truncate">{label}</span>
      </button>
      {open && (
        <fieldset
          id={panel}
          className="absolute inset-x-3 top-full z-20 mt-2 flex flex-col gap-3 rounded-2xl border border-line-strong bg-surface p-4 text-body text-ink shadow-lg md:left-auto md:w-96"
        >
          <legend className="sr-only">About Autopilot</legend>
          <p>
            Autopilot prepares a short list of jobs for you.{" "}
            {mode === "careful"
              ? "You open each job and submit it yourself."
              : "It is off now, so nothing new is prepared."}{" "}
            Nothing leaves your Mac without your click.
          </p>
          <p>
            Pause stops new jobs from being prepared for 7 days. Gmail reading continues, so your
            job mail still arrives.
          </p>
          {confirming ? (
            <div className="flex flex-wrap items-center gap-2">
              <PrimaryButton busy={pause.isPending} onClick={pauseForAWeek}>
                Pause for 7 days
              </PrimaryButton>
              <SecondaryButton onClick={() => setConfirming(false)}>Keep running</SecondaryButton>
            </div>
          ) : paused ? (
            <div>
              <SecondaryButton
                busy={pause.isPending}
                onClick={() => pause.mutate({ data: { until: null } }, { onSuccess: close })}
              >
                Resume
              </SecondaryButton>
            </div>
          ) : (
            <div>
              <SecondaryButton onClick={() => setConfirming(true)}>Pause</SecondaryButton>
            </div>
          )}
          {pause.isError && (
            <p role="alert" className="text-danger">
              That did not work. Autopilot is unchanged. Try again.
            </p>
          )}
          <p className="flex flex-wrap gap-x-4">
            <Link to="/settings" onClick={close} className={link}>
              Settings
            </Link>
            <Link to="/autopilot" onClick={close} className={link}>
              Autopilot rules and runs
            </Link>
          </p>
        </fieldset>
      )}
      {undo && (
        <UndoToast
          message="Autopilot is paused for 7 days."
          onExpire={() => setUndo(false)}
          onUndo={() => {
            setUndo(false);
            pause.mutate({ data: { until: null } });
          }}
        />
      )}
    </>
  );
}
