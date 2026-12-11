import { useGetMe } from "@careeros/api-client";
import { Bot, type LucideIcon, Mail, ShieldCheck, UserRound } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { FollowUpSettings } from "../features/applications/follow-up-settings";
import { DigestSection } from "../features/settings/digest-section";
import { AccountSection } from "../features/auth/account-section";
import { YourDataSection } from "../features/auth/your-data";
import {
  AppearanceSection,
  ComingSoonSections,
  ExportSection,
  KeyboardSection,
  PayEstimatesSection,
} from "../features/settings/settings-sections";
import { AiUseSection } from "../features/settings/ai-use-section";
import { UsageLeftSection } from "../features/settings/usage-left-section";
import { FillSharingSection } from "../features/settings/fill-sharing-section";
import { AvailabilitySection } from "../features/settings/availability-section";
import { JobSourcesSection } from "../features/settings/job-sources";
import { MailSection } from "../features/settings/mail-section";
import { SystemHealthSection } from "../features/settings/system-health";
import { TimeZoneSection } from "../features/settings/time-zone";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const settings = placeById("settings");

// One box per group (lab settings.html): a coloured top edge and icon tile tell the groups apart;
// the colour itself means nothing, so it needs no legend. A div, not a region: the sections inside
// carry the landmarks.
function Group({
  id,
  title,
  leaves,
  icon: Icon,
  hue,
  children,
}: {
  id: string;
  title: string;
  leaves: string;
  icon: LucideIcon;
  hue: "blue" | "honey" | "lav" | "plum";
  children: ReactNode;
}) {
  return (
    <div
      className="flex min-w-0 flex-col gap-6 rounded-card border border-line border-t-[3px] bg-surface p-4 shadow-sm md:p-5"
      style={{ borderTopColor: `var(--h-${hue})` }}
    >
      <div>
        <div className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="grid size-8 shrink-0 place-items-center rounded-lg"
            style={{ background: `var(--h-${hue}-bg)`, color: `var(--h-${hue})` }}
          >
            <Icon className="size-4" />
          </span>
          <h2 id={`group-${id}`} className="text-h2 font-semibold">
            {title}
          </h2>
        </div>
        <p className="mt-1 text-small text-muted">{leaves}</p>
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
      <div className="grid items-start gap-6 xl:grid-cols-2">
        <Group
          id="account"
          title="You and this device"
          icon={UserRound}
          hue="blue"
          leaves="Nothing here leaves your account unless you export it or put it in a reply you send."
        >
          <AccountSection />
          <AppearanceSection />
          <KeyboardSection />
          <TimeZoneSection />
          <AvailabilitySection />
        </Group>
        <Group
          id="mail"
          title="Mail and alerts"
          icon={Mail}
          hue="honey"
          // Update when #117 (Gmail drafts) or #120 (auto-replies) lands.
          leaves="Mail is only read, never changed or deleted. Nothing is sent without your tap."
        >
          <MailSection />
          <p>
            <Link
              to="/settings/boards"
              className="inline-flex min-h-11 items-center font-medium text-primary underline"
            >
              Job boards: what CareerOS reads from each
            </Link>
          </p>
          <FollowUpSettings />
          <DigestSection />
        </Group>
        <Group
          id="autopilot"
          title="Autopilot"
          icon={Bot}
          hue="lav"
          leaves="Autopilot asks before anything is sent. Job sources are fetched; your data is not sent to them. When CareerOS AI writes a draft, the text it needs is sent to our AI provider."
        >
          <p>
            <Link
              to="/autopilot"
              className="inline-flex min-h-11 items-center font-medium text-primary underline"
            >
              Autopilot rules and runs
            </Link>
          </p>
          <JobSourcesSection />
          <PayEstimatesSection />
          <AiUseSection />
          <p>
            <Link
              to="/settings/memory"
              className="inline-flex min-h-11 items-center font-medium text-primary underline"
            >
              What CareerOS remembers
            </Link>
          </p>
          <UsageLeftSection />
          <FillSharingSection />
        </Group>
        <Group
          id="privacy"
          title="Privacy and data"
          icon={ShieldCheck}
          hue="plum"
          leaves="Export gives you a file on this device. Deleting your account removes your data 30 days after you confirm; until then you can cancel."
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
