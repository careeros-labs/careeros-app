import { useConnectGmail, useUpdateMail } from "@careeros/api-client";

import { Checkbox } from "../../components/checkbox";
import { errorCode } from "../auth/query-client";

/** "Save reply drafts to Gmail". On asks Google for the drafts permission when CareerOS does not
 * have it yet; off only stops CareerOS using it (Google cannot take back part of a permission). */
export function GmailDraftsSwitch({ on, onChange }: { on: boolean; onChange: () => void }) {
  // A full-page visit: Google's page cannot be shown inside the app.
  const connect = useConnectGmail({
    mutation: { onSuccess: (answer) => window.location.assign(answer.authorization_url) },
  });
  const update = useUpdateMail({
    mutation: {
      onSuccess: onChange,
      onError: (error) => {
        if (errorCode(error) === "mail_scope_missing") connect.mutate({ params: { drafts: true } });
      },
    },
  });
  const failed =
    connect.isError || (update.isError && errorCode(update.error) !== "mail_scope_missing");
  return (
    <div className="flex flex-col gap-1">
      <Checkbox
        label="Save reply drafts to Gmail"
        checked={on}
        onChange={(value) => update.mutate({ data: { drafts_enabled: value } })}
      />
      <p className="text-small text-muted">
        CareerOS can put the reply in your Gmail Drafts. It never sends; you do. Turning this on
        asks Google for permission to make drafts. Turning it off stops CareerOS making drafts; to
        remove the permission itself, remove CareerOS in your Google account.
      </p>
      {failed && (
        <p role="alert" className="text-danger">
          Could not change this. Try again.
        </p>
      )}
    </div>
  );
}
