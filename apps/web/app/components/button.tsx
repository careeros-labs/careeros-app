import type { ComponentProps } from "react";

// No className prop: the look is fixed, so screens stay consistent.
type ButtonProps = Omit<ComponentProps<"button">, "className"> & {
  /** Waiting for the server: looks and acts disabled, but keeps the focus (a disabled button drops it). */
  busy?: boolean;
};

const pill =
  "inline-flex min-h-11 items-center justify-center gap-1 rounded-full px-4 font-medium disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50 md:min-h-8 md:px-3.5";

// While busy, a click (and so a second submit of its form) does nothing.
function waiting({ busy, ...props }: ButtonProps): ComponentProps<"button"> {
  if (!busy) return { type: "button", ...props };
  return {
    type: "button",
    ...props,
    "aria-disabled": true,
    "aria-busy": true,
    onClick: (event) => event.preventDefault(),
  };
}

export function PrimaryButton(props: ButtonProps) {
  return (
    <button
      {...waiting(props)}
      className={`${pill} btn-main enabled:hover:not-aria-disabled:opacity-90`}
    />
  );
}

export function SecondaryButton(props: ButtonProps) {
  return (
    <button
      {...waiting(props)}
      className={`${pill} border border-secondary-border bg-secondary-bg font-semibold text-secondary-fg enabled:hover:not-aria-disabled:bg-soft`}
    />
  );
}
