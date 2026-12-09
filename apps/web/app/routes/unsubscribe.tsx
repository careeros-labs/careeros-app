import { useLoaderData } from "react-router";

import { AuthPage } from "../features/auth/auth-page";
import { StopAlerts, readUnsubscribeToken } from "../features/notifications/stop-alerts";

export { readUnsubscribeToken as clientLoader };

// Public: the link in an alert email must work without signing in.
export default function Unsubscribe() {
  const { token } = useLoaderData<typeof readUnsubscribeToken>();
  return (
    <AuthPage title="Alert emails">
      <StopAlerts token={token} />
    </AuthPage>
  );
}
