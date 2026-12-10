import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { ContactsTab } from "./contacts-tab";
import { OpenReferrals } from "./open-referrals";

const network = placeById("network");

/** Network → Contacts, with the referral asks still open. */
export function ContactsScreen() {
  return (
    <>
      <PageHeader title={network.label} purpose={network.purpose} />
      <div className="flex flex-col gap-8">
        <ContactsTab />
        <OpenReferrals />
      </div>
    </>
  );
}
