import { subscribeToPush, unsubscribeFromPush, useGetPushConfig } from "@careeros/api-client";
import { useEffect, useState } from "react";

import { SecondaryButton } from "../../components/button";

type State = "checking" | "off" | "on" | "blocked";

// Safari on iPhone and iPad has web push only in an app added to the Home Screen.
const canPush = () =>
  "Notification" in globalThis && "PushManager" in globalThis && "serviceWorker" in navigator;

const registration = () => navigator.serviceWorker.getRegistration();

async function currentState(): Promise<State> {
  if (Notification.permission === "denied") return "blocked";
  const subscription = await (await registration())?.pushManager.getSubscription();
  return Notification.permission === "granted" && subscription ? "on" : "off";
}

/** base64url (the server's public key) to the bytes pushManager.subscribe wants. */
function keyBytes(key: string): Uint8Array<ArrayBuffer> {
  const plain = atob(key.replaceAll("-", "+").replaceAll("_", "/"));
  return Uint8Array.from(plain, (char) => char.charCodeAt(0));
}

async function turnOn(key: string): Promise<State> {
  // Asked only here, after a tap: iPhone refuses any other ask, and others should too.
  const answer = await Notification.requestPermission();
  if (answer !== "granted") return answer === "denied" ? "blocked" : "off";
  const worker = await registration();
  if (!worker) throw new Error("The app's service worker is not running.");
  const made = await worker.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(key),
  });
  const { endpoint, keys } = made.toJSON();
  if (!endpoint || !keys?.p256dh || !keys.auth) throw new Error("The browser gave no push keys.");
  await subscribeToPush({ endpoint, keys: { p256dh: keys.p256dh, auth: keys.auth } });
  return "on";
}

async function turnOff(): Promise<State> {
  const subscription = await (await registration())?.pushManager.getSubscription();
  if (subscription) {
    await unsubscribeFromPush({ endpoint: subscription.endpoint });
    await subscription.unsubscribe();
  }
  return "off";
}

/** Phone alerts for this browser. Hidden when the server has no push keys. */
function PushOptIn() {
  const key = useGetPushConfig().data?.vapid_public_key ?? "";
  const [state, setState] = useState<State>("checking");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (key && canPush()) void currentState().then(setState, () => setState("off"));
  }, [key]);

  if (!key) return null;
  if (!canPush()) {
    return (
      <p>
        Phone alerts need an installed app. On iPhone or iPad: tap Share, then Add to Home Screen,
        open CareerOS from there and come back here.
      </p>
    );
  }

  function change(step: () => Promise<State>) {
    setBusy(true);
    setFailed(false);
    step()
      .then(setState, () => setFailed(true))
      .finally(() => setBusy(false));
  }

  return (
    <>
      <p>
        At most one alert a day, for new jobs in your Fast lane search. It only says “Open
        CareerOS”: no job, company or pay on your lock screen. Email stays the main way we reach
        you.
      </p>
      {state === "on" && (
        <>
          <p>Phone alerts are on in this browser.</p>
          <SecondaryButton busy={busy} onClick={() => change(turnOff)}>
            Turn off phone alerts
          </SecondaryButton>
        </>
      )}
      {state === "off" && (
        <SecondaryButton busy={busy} onClick={() => change(() => turnOn(key))}>
          Turn on phone alerts
        </SecondaryButton>
      )}
      {state === "blocked" && (
        <p>
          Alerts are blocked for CareerOS in this browser. Allow them in the browser&apos;s site
          settings to turn them on.
        </p>
      )}
      {failed && (
        <p role="alert" className="text-danger">
          Could not change phone alerts. Try again.
        </p>
      )}
    </>
  );
}

// Lives here until the notifications branch's Settings → Notifications section lands; then
// <PushOptIn /> moves into that section and this wrapper goes.
export function NotificationsSection() {
  return (
    <section aria-labelledby="notifications-heading" className="flex flex-col items-start gap-2">
      <h2 id="notifications-heading" className="text-h2 font-semibold">
        Notifications
      </h2>
      <p className="text-muted">Coming soon: choose which updates reach you by email, and when.</p>
      <PushOptIn />
    </section>
  );
}
