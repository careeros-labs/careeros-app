import { NoAccess, isForbidden } from "./no-access";

/** "<what> could not be loaded" with a retry, or the no-access line when a retry cannot help. */
export function LoadError({
  what,
  error,
  onRetry,
}: {
  what: string;
  error: unknown;
  onRetry: () => void;
}) {
  if (isForbidden(error)) return <NoAccess />;
  return (
    <p role="alert">
      {what} could not be loaded.{" "}
      <button type="button" onClick={onRetry} className="font-medium underline">
        Try again
      </button>
    </p>
  );
}
