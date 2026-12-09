import type { ComponentProps } from "react";

const pill = "inline-flex min-h-9 items-center justify-center gap-1 rounded-full px-4 font-medium";

export function PrimaryButton(props: ComponentProps<"button">) {
  return (
    <button
      type="button"
      {...props}
      className={`${pill} bg-primary text-primary-ink hover:opacity-90`}
    />
  );
}

export function SecondaryButton(props: ComponentProps<"button">) {
  return (
    <button
      type="button"
      {...props}
      className={`${pill} border border-line-strong text-ink hover:bg-soft`}
    />
  );
}
