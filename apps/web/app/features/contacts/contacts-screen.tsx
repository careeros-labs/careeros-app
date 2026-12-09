import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { ContactsTab } from "./contacts-tab";

const network = placeById("network");

/** Network → Contacts. */
export function ContactsScreen() {
  return (
    <>
      <PageHeader title={network.label} purpose={network.purpose} />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <ContactsTab />
      </div>
    </>
  );
}
