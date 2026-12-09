import { AccountSection } from "../features/auth/account-section";
import {
  AppearanceSection,
  ComingSoonSections,
  PayEstimatesSection,
} from "../features/settings/settings-sections";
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
        <AccountSection />
        <ComingSoonSections />
      </div>
    </>
  );
}
