import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { BenchCard } from "./bench-card";
import { ContactsTab } from "./contacts-tab";
import { OpenReferrals } from "./open-referrals";

const network = placeById("network");

/** Network → Contacts, with the bench card to copy to vendors beside the list. */
export function ContactsScreen() {
  return (
    <>
      <PageHeader title={network.label} purpose={network.purpose} />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex flex-col gap-8">
          <ContactsTab />
          <OpenReferrals />
        </div>
        <BenchCard />
      </div>
    </>
  );
}
