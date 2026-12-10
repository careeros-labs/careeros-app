import { Link, useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { ComparePay } from "../../lib/compare-pay";
import { WaitOrTake } from "../../lib/wait-or-take";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { useWideScreen } from "../jobs/use-wide-screen";
import { RtrTab } from "./rtr-tab";
import { VendorsTab } from "./vendors-tab";

const network = placeById("network");

/** Network: vendors and the RTR ledger, one tab each, the tab in the URL. */
export function NetworkPage() {
  const [url, setUrl] = useSearchParams();
  const rtr = url.get("tab") === "rtr";
  const wide = useWideScreen();
  const tools = (
    <div className="flex flex-wrap items-center gap-2 lg:ml-auto">
      <Link to="/events" className="font-medium text-primary underline">
        Events radar
      </Link>
      <ComparePay />
      <WaitOrTake />
    </div>
  );
  return (
    <>
      {/* A phone already names the page in the bottom bar; the heading stays for screen readers. */}
      <div className={wide ? undefined : "sr-only"}>
        <PageHeader title={network.label} purpose={network.purpose} />
      </div>
      <p className="mb-2 lg:-mt-3 lg:mb-4">
        {wide && "Vendors you work with, and every RTR you signed. "}CareerOS never signs an RTR for
        you.
      </p>
      <div className="mb-2 flex flex-wrap items-center gap-4 lg:mb-4">
        <fieldset className="flex gap-1.5">
          <legend className="sr-only">Show</legend>
          {/* A tab change starts with no filters: they belong to the other tab. */}
          <Chip kind="choice" large selected={!rtr} onClick={() => setUrl({})}>
            Vendors
          </Chip>
          <Chip kind="choice" large selected={rtr} onClick={() => setUrl({ tab: "rtr" })}>
            RTR
          </Chip>
        </fieldset>
        {wide && tools}
      </div>
      {rtr ? <RtrTab /> : <VendorsTab />}
      {/* Research/10: on a phone the first vendor starts high up, so the tools come after it. */}
      {!wide && <div className="mt-6">{tools}</div>}
    </>
  );
}
