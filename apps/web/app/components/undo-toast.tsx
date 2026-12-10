import "./foundation.css";
import { useCountdown } from "./use-countdown";

/**
 * "Passed. Undo (29 s)". Sits above the phone tab bar and the safe area (see foundation.css), so it never covers
 * a control; it is announced politely and never takes focus.
 */
export function UndoToast({
  message,
  seconds = 10,
  onUndo,
  onExpire,
}: {
  message: string;
  seconds?: number;
  onUndo: () => void;
  onExpire?: () => void;
}) {
  const left = useCountdown(seconds, onExpire);
  return (
    <output
      aria-live="polite"
      className="undo-toast fixed left-4 z-30 flex items-center gap-3 rounded-2xl border border-line-strong bg-surface p-2 pl-4 text-body text-ink shadow-lg"
    >
      <span>{message}</span>
      <button
        type="button"
        onClick={onUndo}
        className="inline-flex min-h-11 items-center whitespace-nowrap rounded-full border border-line-strong px-4 font-semibold hover:bg-soft"
      >
        {`Undo (${left} s)`}
      </button>
    </output>
  );
}
