import { AccountSection } from "../features/auth/account-section";
import {
  AppearanceSection,
  ComingSoonSections,
  ExportSection,
  PayEstimatesSection,
} from "../features/settings/settings-sections";
import { useGetMe } from "@careeros/api-client";

import { JobSourcesSection } from "../features/settings/job-sources";
import { SystemHealthSection } from "../features/settings/system-health";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const settings = placeById("settings");

export default function Settings() {
  const isAdmin = useGetMe().data?.role === "admin";
  return (
    <>
      <PageHeader title={settings.label} purpose={settings.purpose} />
      <div className="flex max-w-2xl flex-col gap-8">
        <AppearanceSection />
        <PayEstimatesSection />
        <ExportSection />
        <JobSourcesSection />
        {isAdmin && <SystemHealthSection />}
        <AccountSection />
        <ComingSoonSections />
      </div>
    </>
  );
}
