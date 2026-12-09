import { FirstMatches } from "../features/jobs/first-matches";
import { Onboarding } from "../features/profile/onboarding";

// The welcome steps sit outside the app shell: one question per screen, nothing else to click.
export default function Welcome() {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-3xl flex-col gap-6 px-4 py-8 md:px-8">
      <title>Welcome · CareerOS</title>
      <p className="text-h2 font-semibold">CareerOS</p>
      <Onboarding matches={<FirstMatches />} />
    </main>
  );
}
