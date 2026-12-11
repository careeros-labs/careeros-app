import { SecondaryButton } from "./button";

/** CO-UX-12: after a "No", a few likely reasons in one tap. The reason is optional: "Just no" sends none. */
export function ReasonChips<R extends string>({
  label,
  reasons,
  onPick,
}: {
  label: string;
  reasons: Record<R, string>;
  /** The reason the person tapped, or null for "Just no". */
  onPick: (reason: R | null) => void;
}) {
  return (
    <fieldset className="flex flex-wrap items-center gap-1.5">
      <legend className="float-left mr-1 text-small text-muted">{label}</legend>
      {(Object.entries(reasons) as [R, string][]).map(([reason, text]) => (
        <SecondaryButton key={reason} onClick={() => onPick(reason)}>
          {text}
        </SecondaryButton>
      ))}
      <SecondaryButton onClick={() => onPick(null)}>Just no</SecondaryButton>
    </fieldset>
  );
}
