import {
  type MailAutoRepliesOut,
  MailAutoRepliesOutTypesItem,
  useConnectGmail,
  useUpdateMail,
} from "@careeros/api-client";

import { Checkbox } from "../../components/checkbox";
import { errorCode } from "../auth/query-client";
import { SignInAgain } from "../auth/sign-in-again";

type ReplyType = MailAutoRepliesOutTypesItem;

const TYPES: { value: ReplyType; label: string; note: string }[] = [
  {
    value: MailAutoRepliesOutTypesItem.will_review,
    label: "“Thank you, I will review it and get back to you soon.”",
    note: "For recruiter and vendor mail.",
  },
  {
    value: MailAutoRepliesOutTypesItem.ask_details,
    label: "“Could you please send the full job description and the rate?”",
    note: "Only when the mail does not give the description or the rate.",
  },
  {
    value: MailAutoRepliesOutTypesItem.not_interested,
    label: "“Thank you, I am not interested in this role at this time.”",
    note: "Goes to every recruiter and vendor mail, so it turns the other two off.",
  },
];
const WAITS = [5, 10, 15, 30, 60];

// Not interested answers every mail, so it is never on together with another type.
function nextTypes(on: ReplyType[], value: ReplyType, checked: boolean): ReplyType[] {
  if (!checked) return on.filter((t) => t !== value);
  if (value === MailAutoRepliesOutTypesItem.not_interested) return [value];
  return [...on.filter((t) => t !== MailAutoRepliesOutTypesItem.not_interested), value];
}

/** "Automatic simple replies (founders only)": one switch per reply type and the Undo wait. Turning
 * a type on asks Google for the send permission first when CareerOS does not have it yet. */
export function AutoReplies({
  settings,
  onChange,
}: {
  settings: MailAutoRepliesOut;
  onChange: () => void;
}) {
  // A full-page visit: Google's page cannot be shown inside the app.
  const connect = useConnectGmail({
    mutation: { onSuccess: (answer) => window.location.assign(answer.authorization_url) },
  });
  const update = useUpdateMail({
    mutation: {
      onSuccess: onChange,
      onError: (error) => {
        if (errorCode(error) === "mail_scope_missing") {
          connect.mutate({ params: { auto_replies: true } });
        }
      },
    },
  });
  const code = update.isError ? errorCode(update.error) : null;
  const failed =
    connect.isError ||
    (update.isError && code !== "mail_scope_missing" && code !== "reauth_required");
  return (
    <fieldset className="flex flex-col gap-2 rounded-lg border border-line p-3">
      <legend className="font-medium">Automatic simple replies (founders only)</legend>
      <p className="text-small">
        When a reply is on, CareerOS sends it from your Gmail by itself, only to the person who
        wrote, in the same thread. Each reply waits {settings.hold_minutes} minutes first: you can
        undo it in the Inbox, under Outbox. At most 30 a day. These replies never state your rate,
        work status or when you can start.
      </p>
      <p className="text-small">
        It never answers mail that names ID, tax or bank papers, rejections, offers, interviews or
        tests, a first mail from someone you never wrote to, mail older than 3 days, or mail you are
        answering yourself.
      </p>
      {!settings.send_granted && (
        <p className="text-small text-muted">
          Turning one on first asks Google for permission to send mail.
        </p>
      )}
      {TYPES.map(({ value, label, note }) => (
        <div key={value} className="flex flex-col">
          <Checkbox
            label={label}
            checked={settings.types.includes(value)}
            onChange={(checked) =>
              update.mutate({
                data: { auto_reply_types: nextTypes(settings.types, value, checked) },
              })
            }
          />
          <span className="pl-6 text-small text-muted">{note}</span>
        </div>
      ))}
      <label className="flex flex-col gap-1">
        <span className="font-medium">Wait before sending (you can undo meanwhile)</span>
        <select
          value={settings.hold_minutes}
          onChange={(event) =>
            update.mutate({ data: { auto_reply_hold_minutes: Number(event.target.value) } })
          }
          className="min-h-9 w-64 rounded-full border border-line-strong bg-surface px-3"
        >
          {WAITS.map((minutes) => (
            <option key={minutes} value={minutes}>
              {minutes} minutes
            </option>
          ))}
        </select>
      </label>
      {code === "reauth_required" && <SignInAgain action="turning on an automatic reply" />}
      {failed && (
        <p role="alert" className="text-danger">
          Could not change this. Try again.
        </p>
      )}
    </fieldset>
  );
}
