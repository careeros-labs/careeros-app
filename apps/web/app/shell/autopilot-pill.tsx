import {
  getGetAutopilotSettingsQueryKey,
  useGetAutopilotSettings,
  useGetMailStatus,
  usePauseAutopilot,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../components/button";
import { UndoToast } from "../components/undo-toast";
import { useLegalClockWords } from "./shell-clock";

const link = "font-medium text-primary underline";

// The API counts the "until" day itself, so 7 days from today is today + 6.
function sevenDaysFromToday(): string {
  const day = new Date();
  day.setDate(day.getDate() + 6);
  return day.toLocaleDateString("en-CA");
}

/**
 * "Autopilot: Ask each time" or "Paused". Tapping explains first; Pause asks to confirm, then offers Undo.
 * A pause stops preparing new jobs only: Gmail reading continues.
 */
export function AutopilotPill() {
  const queryClient = useQueryClient();
  const settings = useGetAutopilotSettings();
  const mail = useGetMailStatus();
  const clockWords = useLegalClockWords();
  const panel = useId();
  const pill = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [undo, setUndo] = useState(false);
  const [undoFailed, setUndoFailed] = useState(false);
  const pause = usePauseAutopilot({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetAutopilotSettingsQueryKey(), saved),
    },
  });
  const close = () => {
    setOpen(false);
    setConfirming(false);
    // The panel (and the button inside it) is gone after this, so focus goes back to the pill.
    pill.current?.focus();
  };
  // Escape closes the explanation; listening to the whole page is an outside system, so an effect.
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      setConfirming(false);
      pill.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  if (!settings.data) return null;

  const { paused, mode, still_looking_due: waiting } = settings.data;
  const label = paused
    ? "Paused"
    : waiting
      ? "Autopilot: Waiting for you"
      : mode === "careful"
        ? "Autopilot: Ask each time"
        : "Autopilot: Off";
  const running = !paused && !waiting && mode === "careful";

  function pauseForAWeek() {
    pause.mutate(
      { data: { until: sevenDaysFromToday() } },
      {
        onSuccess: () => {
          setUndoFailed(false);
          setUndo(true);
          close();
        },
      },
    );
  }

  function undoPause() {
    setUndo(false);
    pause.mutate({ data: { until: null } }, { onError: () => setUndoFailed(true) });
  }

  return (
    <>
      <button
        ref={pill}
        type="button"
        aria-expanded={open}
        aria-controls={panel}
        onClick={() => (open ? close() : setOpen(true))}
        className="inline-flex min-h-11 max-w-full items-center gap-2 truncate rounded-full border border-line-strong px-3 text-small font-medium hover:bg-soft md:min-h-9"
      >
        <span
          aria-hidden="true"
          className={`size-2 shrink-0 rounded-full ${running ? "bg-primary" : "bg-line-strong"}`}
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
            Autopilot prepares a short list of jobs for you. You open each job and submit it
            yourself. Nothing is sent without your click.
          </p>
          {waiting && !paused && (
            <p>
              It is waiting for you. Answer &ldquo;still looking?&rdquo; on{" "}
              <Link to="/money?tab=card" onClick={close} className={link}>
                Your submit card
              </Link>{" "}
              and it carries on.
            </p>
          )}
          {mode === "off" && !paused && (
            <p>
              Autopilot is off, so nothing new is prepared. Turn it on in{" "}
              <Link to="/autopilot?tab=runs" onClick={close} className={link}>
                Autopilot rules
              </Link>
              .
            </p>
          )}
          {(running || paused) && (
            <p>
              Pause stops new jobs from being prepared for 7 days.
              {mail.data?.connected && " Gmail reading continues, so your job mail still arrives."}
            </p>
          )}
          {confirming && clockWords && (
            <p>{clockWords} Pausing stops prepared applications for 7 days. It is your choice.</p>
          )}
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
            mode === "careful" && (
              <div>
                <SecondaryButton onClick={() => setConfirming(true)}>Pause</SecondaryButton>
              </div>
            )
          )}
          {pause.isError && !undoFailed && (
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
          onUndo={undoPause}
        />
      )}
      {undoFailed && (
        <div
          role="alert"
          className="undo-toast fixed left-4 z-30 flex items-center gap-3 rounded-2xl border border-line-strong bg-surface p-2 pl-4 text-body text-ink shadow-lg"
        >
          <span>Could not undo. Autopilot is still paused.</span>
          <button
            type="button"
            onClick={() => setUndoFailed(false)}
            className="inline-flex min-h-11 items-center rounded-full border border-line-strong px-4 font-semibold hover:bg-soft"
          >
            Close
          </button>
        </div>
      )}
    </>
  );
}
