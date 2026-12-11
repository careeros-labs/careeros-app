/** CO-UX-14: before anything runs by itself, one line the person reads: what will happen and when it stops. */
export function PlanLine({ steps, stopsWhen }: { steps: string[]; stopsWhen?: string }) {
  if (steps.length === 0) return null;
  return (
    <p aria-label="What will happen" className="rounded-card bg-soft px-3 py-2">
      <span className="font-semibold">I will: </span>
      {steps.join(", then ")}.
      {stopsWhen && <span className="text-muted"> I stop and ask you if {stopsWhen}.</span>}
    </p>
  );
}
