import {
  useConnectGmail,
  useDisconnectMail,
  useGetDataCounts,
  useGetMailStatus,
  useReadOlderMail,
  useSyncMailNow,
  useUpdateMail,
  type MailAccuracyOut,
  type MailCategoryAccuracy,
  type MailRunOut,
  type MailStatusOut,
} from "@careeros/api-client";
import { useState } from "react";
import { useSearchParams } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { focusOnOpen, useAskFirst, useFocusLater } from "../../lib/focus-later";
import { errorCode } from "../auth/query-client";
import { arrivedAgo, useNow } from "../jobs/from-mail";
import { AutoReplies } from "./auto-replies";
import { GmailDraftsSwitch } from "./gmail-drafts";

// Why Google sent the person back without a connection (?mail_error=<code>), in plain words.
const BACK_FROM_GOOGLE: Record<string, string> = {
  denied: "You did not allow access in Google, so nothing was connected.",
  scope_missing:
    "Google did not give CareerOS permission to read your mail. Try again and tick the box that allows it.",
  not_allowed: "That Gmail address is not on the list that may connect yet.",
  wrong_person: "This was started while someone else was signed in. Start again from here.",
  bad_state: "That took too long or was started in another tab. Try again.",
  google_unavailable: "Google did not answer. Try again in a minute.",
  not_configured: "Connecting Gmail is not set up on this server.",
  rate_limited: "Too many tries. Wait a minute and try again.",
  drafts_not_granted:
    "Google did not allow CareerOS to make drafts, so Save reply drafts to Gmail stays off. Reading your mail still works.",
  send_not_granted:
    "Google did not allow CareerOS to send mail, so no automatic reply can be turned on. Reading your mail still works.",
};
const TRY_AGAIN = "Gmail could not be connected. Try again.";

const since = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const count = new Intl.NumberFormat();

const KEEP_CHOICES: Record<MailStatusOut["keep_mail"], string> = {
  until_deleted: "Until I delete it",
  "90_days": "90 days after it is read",
  "1_year": "1 year after it is read",
};

function isKeepChoice(value: string): value is MailStatusOut["keep_mail"] {
  return Object.hasOwn(KEEP_CHOICES, value);
}

// How the last read went, in plain words; never any mail content.
function lastRunText(run: MailRunOut): string {
  if (run.result === "skipped") {
    return `Last run: ${run.skipped} mail${run.skipped === 1 ? "" : "s"} could not be read and ${run.skipped === 1 ? "was" : "were"} left out.`;
  }
  if (run.result === "busy")
    return "Last run: Gmail asked CareerOS to slow down; the rest is read soon.";
  if (run.result === "error")
    return `Last run stopped (${run.error ?? "error"}); it tries again soon.`;
  if (run.result === "reconnect") return "Last run: Google refused the connection.";
  return "Last run: all read.";
}

const TESTED_NAMES: Partial<Record<string, string>> = {
  confirmation: "receipts",
  interview: "interviews",
  offer: "offers",
  rejection: "rejections",
};
const and = new Intl.ListFormat("en", { type: "conjunction" });

// How the mail rules did on made-up test mail written without seeing them (CO-MAIL-15), in plain
// words: counts only for the categories with enough proof to move a stage on their own.
function accuracyText({ mails, categories }: MailAccuracyOut): string[] {
  const none = "Not enough proof yet, so every stage change asks you first.";
  if (!mails) return [none]; // the blind test mail is not written yet
  const name = (c: MailCategoryAccuracy) => TESTED_NAMES[c.category] ?? c.category;
  const tested = `Tested on ${mails} made-up mails written without seeing the rules`;
  const proven = categories.filter((c) => c.moves_on_its_own);
  if (!proven.length) {
    return [`${tested}. ${none}`];
  }
  const caught = proven.map((c) => `${c.caught} of ${c.mails} ${name(c)}`);
  const wrong = proven.filter((c) => c.wrong > 0).map((c) => `${c.wrong} for ${name(c)}`);
  const lines = [
    `${tested}: caught ${and.format(caught)}. ` +
      (wrong.length
        ? `Other test mails taken for one of these: ${wrong.join(", ")}.`
        : "No other test mail was taken for one of these."),
  ];
  const held = categories.filter((c) => !c.moves_on_its_own).map(name);
  if (held.length) {
    const words = and.format(held);
    lines.push(
      `${words[0]!.toUpperCase()}${words.slice(1)} always ask you first: not enough proof yet.`,
    );
  }
  return lines;
}

// "Last checked: 5 min ago · next check in 10 min" (the next check is the last one plus the wait).
function checkedText(lastSyncAt: string, every: number, now: Date): string {
  const left = Math.max(
    0,
    Math.ceil((Date.parse(lastSyncAt) + every * 60_000 - now.getTime()) / 60_000),
  );
  return `Last checked: ${arrivedAgo(lastSyncAt, now)} · ${left > 0 ? `next check in ${left} min` : "next check any moment"}.`;
}

function syncProblem(error: unknown): string {
  if (errorCode(error) === "rate_limited") {
    return "A sync was asked for less than a minute ago. Try again in a minute.";
  }
  if (errorCode(error) === "mail_not_connected") return "Connect Gmail again first.";
  if (errorCode(error) === "mail_paused") return "Mail reading is paused. Turn it back on first.";
  return "Could not start a sync. Try again.";
}

function connectProblem(error: unknown): string {
  if (errorCode(error) === "not_allowed") return BACK_FROM_GOOGLE.not_allowed!;
  if (errorCode(error) === "not_configured") return BACK_FROM_GOOGLE.not_configured!;
  return "Could not open Google. Try again.";
}

/** Connect Gmail read-only, see which mailbox is connected, and disconnect it. */
/** CO-UX-11: how much kept mail "delete the mail data" removes. */
function KeptMail() {
  const counts = useGetDataCounts();
  const kept = counts.data?.items.find((c) => c.key === "mail_messages");
  if (!kept) return null;
  return (
    <p className="text-small">
      This deletes {kept.count} {kept.label} and the jobs that came only from them.
    </p>
  );
}

export function MailSection() {
  const status = useGetMailStatus();
  const [params] = useSearchParams();
  const ask = useAskFirst();
  const [deleteData, setDeleteData] = useState(false);
  // A full-page visit: Google's page cannot be shown inside the app.
  const connect = useConnectGmail({
    mutation: { onSuccess: (answer) => window.location.assign(answer.authorization_url) },
  });
  const now = useNow();
  const sync = useSyncMailNow();
  const older = useReadOlderMail();
  const pause = useUpdateMail({ mutation: { onSuccess: () => void status.refetch() } });
  // The confirm buttons go with the mailbox: Connect Gmail takes the focus when it shows.
  const connected = useFocusLater();
  const disconnect = useDisconnectMail({
    mutation: {
      onSuccess: () => {
        connected.soon();
        void status.refetch();
      },
    },
  });

  const backError = params.get("mail_error");
  let body;
  if (status.isPending) body = <p className="text-muted">Loading…</p>;
  else if (status.isError) {
    body = (
      <p role="alert">
        Mail could not be loaded.{" "}
        <button type="button" onClick={() => void status.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (status.data.connected) {
    const {
      address,
      connected_at,
      last_sync_at,
      last_checked_at,
      needs_reconnect,
      counts,
      paused,
      auto_move,
      rejections_to_confirm,
      rejections_warmup_total,
      last_run,
      accuracy,
      reading_broken,
      skip_streak,
    } = status.data;
    const { older_mail, keep_mail, drafts_enabled, auto_replies, window_months, check_every_minutes } =
      status.data;
    body = (
      <>
        <p>
          Connected: <bdi className="font-medium">{address}</bdi>,{" "}
          {drafts_enabled ? "read and reply drafts" : "read only"}
          {connected_at && `, since ${since.format(new Date(connected_at))}`}.
        </p>
        {needs_reconnect ? (
          <>
            <p role="alert" className="text-danger">
              Google stopped CareerOS from reading this mailbox (the access was removed or has
              expired). Connect Gmail again to keep getting jobs from your mail.
            </p>
            <PrimaryButton busy={connect.isPending} onClick={() => connect.mutate({})}>
              {connect.isPending ? "Opening Google…" : "Connect Gmail again"}
            </PrimaryButton>
          </>
        ) : (
          <>
            <p>
              {last_sync_at
                ? `${checkedText(last_sync_at, check_every_minutes, now)} `
                : "Not read yet: the first read takes a few minutes. "}
              {last_checked_at && `Checked for new mail ${arrivedAgo(last_checked_at, now)}. `}
              {`${counts.jobs} job${counts.jobs === 1 ? "" : "s"} from ${counts.messages} job mail${counts.messages === 1 ? "" : "s"} so far.`}
            </p>
            {status.data.unknown_share !== null && (
              <p className="text-small text-muted">
                {`${Math.round(status.data.unknown_share * 100)}% of kept mail could not be sorted.`}
              </p>
            )}
            {reading_broken && (
              <p role="alert" className="text-danger">
                Some job mails could not be read in the last {skip_streak} checks. We are looking
                into it; your other mail is fine.
              </p>
            )}
            {older_mail && (
              <p>
                {`Reading older mail (the last ${window_months} months): ${count.format(older_mail.read)} of ${count.format(older_mail.total)} mails looked at.`}
              </p>
            )}
            {last_run && <p className="text-muted">{lastRunText(last_run)}</p>}
            <label className="flex flex-col gap-1">
              <span className="font-medium">Keep job mail</span>
              <select
                value={keep_mail}
                onChange={(event) => {
                  const value = event.target.value;
                  if (isKeepChoice(value)) pause.mutate({ data: { keep_mail: value } });
                }}
                className="min-h-11 w-64 rounded-full border border-line-strong bg-surface px-3"
              >
                {Object.entries(KEEP_CHOICES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <Checkbox
              label="Pause mail reading"
              checked={paused}
              onChange={(value) => pause.mutate({ data: { paused: value } })}
            />
            <GmailDraftsSwitch on={drafts_enabled} onChange={() => void status.refetch()} />
            <Checkbox
              label="Move stages automatically when sure"
              checked={auto_move}
              onChange={(value) => pause.mutate({ data: { auto_move: value } })}
            />
            <p className="text-small text-muted">
              Moves only sure, forward steps; you can Undo for 30 days. Off by default. When on,
              CareerOS moves an application by itself only when the mail is in a conversation
              already linked to it, its sender has no warnings, nothing else is waiting for you on
              it, and it says “thank you for applying”, invites you to an interview, makes an offer,
              or says no before any interview. Everything else stays a suggestion in your Inbox.
            </p>
            {accuracy.categories.length > 0 &&
              accuracyText(accuracy).map((line) => (
                <p key={line} className="text-small text-muted">
                  {line}
                </p>
              ))}
            {rejections_to_confirm > 0 && (
              <p className="text-small text-muted">
                {`Rejections still ask you until you have confirmed ${rejections_warmup_total} (${rejections_to_confirm} to go).`}
              </p>
            )}
            {auto_replies.allowed && (
              <AutoReplies settings={auto_replies} onChange={() => void status.refetch()} />
            )}
            {pause.isError && (
              <p role="alert" className="text-danger">
                Could not change this. Try again.
              </p>
            )}
            {paused ? (
              <p>Mail reading is paused. CareerOS reads nothing until you turn it back on.</p>
            ) : sync.isSuccess ? (
              <output>Reading your mail now. New jobs show up on the Jobs page.</output>
            ) : (
              <SecondaryButton busy={sync.isPending} onClick={() => sync.mutate()}>
                {sync.isPending ? "Asking…" : "Sync now"}
              </SecondaryButton>
            )}
            {sync.isError && (
              <p role="alert" className="text-danger">
                {syncProblem(sync.error)}
              </p>
            )}
            {!paused &&
              (older.isSuccess ? (
                <output>
                  {`Reading the last ${window_months} months again, a few hundred mails at a time. Mail already kept is not added twice.`}
                </output>
              ) : (
                <>
                  <SecondaryButton busy={older.isPending} onClick={() => older.mutate()}>
                    {older.isPending ? "Asking…" : "Read older mail again"}
                  </SecondaryButton>
                  <p className="text-small text-muted">
                    Reads the last {window_months} months again. Mail you removed here comes back.
                  </p>
                </>
              ))}
            {older.isError && (
              <p role="alert" className="text-danger">
                {syncProblem(older.error)}
              </p>
            )}
          </>
        )}
        {ask.asking ? (
          <div className="flex flex-col items-start gap-2 rounded-lg border border-line p-3">
            <p>
              Disconnect Gmail? CareerOS stops reading this mailbox and asks Google to remove its
              access.
            </p>
            <Checkbox
              label="Also delete the mail data CareerOS kept"
              checked={deleteData}
              onChange={setDeleteData}
            />
            {deleteData && <KeptMail />}
            <div className="flex flex-wrap gap-3">
              <PrimaryButton
                busy={disconnect.isPending}
                onClick={() => disconnect.mutate({ params: { delete_data: deleteData } })}
                onKeyDown={ask.keepOnEscape}
              >
                {disconnect.isPending ? "Disconnecting…" : "Yes, disconnect"}
              </PrimaryButton>
              <SecondaryButton ref={focusOnOpen} onClick={ask.keep} onKeyDown={ask.keepOnEscape}>
                Cancel
              </SecondaryButton>
            </div>
          </div>
        ) : (
          <SecondaryButton ref={ask.askRef} onClick={ask.ask}>
            Disconnect Gmail
          </SecondaryButton>
        )}
        {disconnect.isError && (
          <p role="alert" className="text-danger">
            Could not disconnect. Try again.
          </p>
        )}
      </>
    );
  } else if (status.data.can_connect) {
    body = (
      <>
        <PrimaryButton
          ref={connected.ref}
          busy={connect.isPending}
          onClick={() => connect.mutate({})}
        >
          {connect.isPending ? "Opening Google…" : "Connect Gmail"}
        </PrimaryButton>
        {connect.isError && (
          <p role="alert" className="text-danger">
            {connectProblem(connect.error)}
          </p>
        )}
      </>
    );
  } else {
    body = <p className="text-muted">Connecting Gmail is open only to the founders for now.</p>;
  }

  return (
    <section aria-labelledby="mail-heading" className="flex flex-col items-start gap-2">
      <h2 id="mail-heading" className="text-h2 font-semibold">
        Mail
      </h2>
      <p className="text-muted">
        Connect Gmail so vendor requirements and job alerts from your mail show up as jobs. CareerOS
        asks to read your mail, and to make drafts only if you turn that on below. It never changes
        or deletes anything. It sends nothing unless you turn on automatic replies below (open only
        to the founders for now). Only job mail is kept, locked with your own key, until you delete
        it or for the time you choose below. What it reads from Google is used as the Google API
        Services User Data Policy says, including its Limited Use rules.
      </p>
      {params.get("mail") === "connected" && <output>Gmail is connected.</output>}
      {params.get("mail") === "drafts_on" && (
        <output>CareerOS can now put replies in your Gmail Drafts. It never sends; you do.</output>
      )}
      {params.get("mail") === "auto_replies_ready" && (
        <output>Google allowed CareerOS to send. Now turn on the replies you want below.</output>
      )}
      {backError && (
        <p role="alert" className="text-danger">
          {BACK_FROM_GOOGLE[backError] ?? TRY_AGAIN}
        </p>
      )}
      {body}
    </section>
  );
}
