import { SecondaryButton } from "../../components/button";
import { useSignOutAndLeave } from "./use-sign-out-and-leave";

/** For a 403 reauth_required: some actions need a sign-in from the last 10 minutes. */
export function SignInAgain({ action }: { action: string }) {
  const { signOut, pending, failed } = useSignOutAndLeave();
  return (
    <div role="alert" className="flex flex-col items-start gap-2">
      <p>
        To keep your account safe, {action} needs a fresh sign-in. Sign in again, then come back to
        Settings within 10 minutes.
      </p>
      <SecondaryButton disabled={pending} onClick={signOut}>
        Sign in again
      </SecondaryButton>
      {failed && <p className="text-danger">Could not sign out. Try again.</p>}
    </div>
  );
}
