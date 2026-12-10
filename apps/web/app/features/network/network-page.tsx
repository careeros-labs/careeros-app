import { Link, useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { ComparePay } from "../../lib/compare-pay";
import { WaitOrTake } from "../../lib/wait-or-take";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { RtrTab } from "./rtr-tab";
import { VendorsTab } from "./vendors-tab";

const network = placeById("network");

/** Network: vendors and the RTR ledger, one tab each, the tab in the URL. */
export function NetworkPage() {
  const [url, setUrl] = useSearchParams();
  const rtr = url.get("tab") === "rtr";
  return (
    <>
      <PageHeader title={network.label} purpose={network.purpose} />
      <div className="mb-4 flex flex-wrap items-center gap-4">
        <fieldset className="flex gap-1.5">
          <legend className="sr-only">Show</legend>
          {/* A tab change starts with no filters: they belong to the other tab. */}
          <Chip kind="choice" selected={!rtr} onClick={() => setUrl({})}>
            Vendors
          </Chip>
          <Chip kind="choice" selected={rtr} onClick={() => setUrl({ tab: "rtr" })}>
            RTR
          </Chip>
        </fieldset>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Link to="/events" className="font-medium text-primary underline">
            Events radar
          </Link>
          <ComparePay />
          <WaitOrTake />
        </div>
      </div>
      {rtr ? <RtrTab /> : <VendorsTab />}
    </>
  );
}
