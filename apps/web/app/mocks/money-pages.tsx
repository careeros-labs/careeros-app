import { useParams } from "react-router";

import { ContractDetail } from "../features/money/contract-page";

/** Test stand-in for the route that holds a contract by its id in the address. */
export function ContractPage() {
  const { contractId = "" } = useParams();
  return <ContractDetail contractId={contractId} />;
}
