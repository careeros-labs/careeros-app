import { useGetMe } from "@careeros/api-client";

import { SecondaryButton } from "../../components/button";
import { useSignOutAndLeave } from "./use-sign-out-and-leave";

export function AccountSection() {
  const me = useGetMe();
  const { signOut, pending, failed } = useSignOutAndLeave();
  return (
    <section aria-labelledby="account-heading" className="flex flex-col items-start gap-2">
      <h2 id="account-heading" className="text-h2 font-semibold">
        Account
      </h2>
      <p>
        Signed in as <bdi className="font-medium">{me.data?.email ?? "…"}</bdi>
      </p>
      <SecondaryButton disabled={pending} onClick={signOut}>
        {pending ? "Signing out…" : "Sign out"}
      </SecondaryButton>
      {failed && (
        <p role="alert" className="text-danger">
          Could not sign out. Try again.
        </p>
      )}
    </section>
  );
}
