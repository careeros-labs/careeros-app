import type { ComponentProps } from "react";

// No className prop: the look is fixed, so screens stay consistent.
type ButtonProps = Omit<ComponentProps<"button">, "className">;

const pill =
  "inline-flex min-h-11 items-center justify-center gap-1 rounded-full px-4 font-medium disabled:cursor-not-allowed disabled:opacity-50 md:min-h-9";

export function PrimaryButton(props: ButtonProps) {
  return (
    <button
      type="button"
      {...props}
      className={`${pill} bg-primary text-primary-ink enabled:hover:opacity-90`}
    />
  );
}

export function SecondaryButton(props: ButtonProps) {
  return (
    <button
      type="button"
      {...props}
      className={`${pill} border border-line-strong text-ink enabled:hover:bg-soft`}
    />
  );
}
