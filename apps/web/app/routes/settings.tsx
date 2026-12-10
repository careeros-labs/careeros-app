import { useGetMe } from "@careeros/api-client";
import { Link } from "react-router";

import { FollowUpSettings } from "../features/applications/follow-up-settings";
import { AccountSection } from "../features/auth/account-section";
import { YourDataSection } from "../features/auth/your-data";
import {
  ComingSoonSections,
  ExportSection,
  KeyboardSection,
  PayEstimatesSection,
} from "../features/settings/settings-sections";
import { AiAssistantsSection } from "../features/settings/ai-assistants-section";
import { AiUseSection } from "../features/settings/ai-use-section";
import { AvailabilitySection } from "../features/settings/availability-section";
import { JobSourcesSection } from "../features/settings/job-sources";
import { MailSection } from "../features/settings/mail-section";
import { SystemHealthSection } from "../features/settings/system-health";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const settings = placeById("settings");

export default function Settings() {
  const isAdmin = useGetMe().data?.role === "admin";
  return (
    <>
      <PageHeader title={settings.label} purpose={settings.purpose} />
      <p className="-mt-3 mb-4">
        <Link to="/autopilot" className="font-medium text-primary underline">
          Autopilot rules and runs
        </Link>
      </p>
      <div className="flex max-w-2xl flex-col gap-8">
        {/* light only by owner's choice (10 Dec): AppearanceSection is not shown */}
        <KeyboardSection />
        <PayEstimatesSection />
        <FollowUpSettings />
        <AvailabilitySection />
        <ExportSection />
        <JobSourcesSection />
        <MailSection />
        {isAdmin && <SystemHealthSection />}
        <AiUseSection />
        <AiAssistantsSection />
        <AccountSection />
        <YourDataSection />
        <ComingSoonSections />
      </div>
    </>
  );
}
