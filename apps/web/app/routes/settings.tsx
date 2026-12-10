import { FollowUpSettings } from "../features/applications/follow-up-settings";
import { AccountSection } from "../features/auth/account-section";
import { YourDataSection } from "../features/auth/your-data";
import {
  AppearanceSection,
  ComingSoonSections,
  ExportSection,
  PayEstimatesSection,
} from "../features/settings/settings-sections";
import { AiUseSection } from "../features/settings/ai-use-section";
import { AvailabilitySection } from "../features/settings/availability-section";
import { JobSourcesSection } from "../features/settings/job-sources";
import { MailSection } from "../features/settings/mail-section";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const settings = placeById("settings");

export default function Settings() {
  return (
    <>
      <PageHeader title={settings.label} purpose={settings.purpose} />
      <div className="flex max-w-2xl flex-col gap-8">
        <AppearanceSection />
        <PayEstimatesSection />
        <FollowUpSettings />
        <AvailabilitySection />
        <ExportSection />
        <JobSourcesSection />
        <MailSection />
        <AiUseSection />
        <AccountSection />
        <YourDataSection />
        <ComingSoonSections />
      </div>
    </>
  );
}
