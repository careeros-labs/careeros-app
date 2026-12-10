import { useGetMe } from "@careeros/api-client";
import type { ReactNode } from "react";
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
import { AiUseSection } from "../features/settings/ai-use-section";
import { AvailabilitySection } from "../features/settings/availability-section";
import { JobSourcesSection } from "../features/settings/job-sources";
import { MailSection } from "../features/settings/mail-section";
import { SystemHealthSection } from "../features/settings/system-health";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const settings = placeById("settings");

function Group({
  id,
  title,
  leaves,
  children,
}: {
  id: string;
  title: string;
  leaves: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 id={`group-${id}`} className="text-h1 font-semibold">
          {title}
        </h2>
        <p className="text-muted">{leaves}</p>
      </div>
      {children}
    </div>
  );
}

export default function Settings() {
  const isAdmin = useGetMe().data?.role === "admin";
  return (
    <>
      <PageHeader title={settings.label} purpose={settings.purpose} />
      <div className="flex max-w-2xl flex-col gap-10">
        {/* light only by owner's choice (10 Dec): AppearanceSection is not shown */}
        <Group
          id="account"
          title="You and this device"
          leaves="Nothing here leaves your account unless you export it."
        >
          <AccountSection />
          <KeyboardSection />
          <AvailabilitySection />
        </Group>
        <Group
          id="mail"
          title="Mail and alerts"
          leaves="Mail is only read, never changed or deleted. Nothing is sent without your tap."
        >
          <MailSection />
          <FollowUpSettings />
        </Group>
        <Group
          id="autopilot"
          title="Autopilot"
          leaves="Autopilot asks before anything is sent. Job sources are fetched; your data is not sent to them."
        >
          <p>
            <Link to="/autopilot" className="font-medium text-primary underline">
              Autopilot rules and runs
            </Link>
          </p>
          <JobSourcesSection />
          <PayEstimatesSection />
          <AiUseSection />
        </Group>
        <Group
          id="privacy"
          title="Privacy and data"
          leaves="Export gives you a file on this Mac. Deleting your account removes your data after you confirm."
        >
          <ExportSection />
          <YourDataSection />
          {isAdmin && <SystemHealthSection />}
          <ComingSoonSections />
        </Group>
      </div>
    </>
  );
}
