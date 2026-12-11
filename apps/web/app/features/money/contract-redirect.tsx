import { useGetContract } from "@careeros/api-client";
import { Navigate, useParams } from "react-router";

/** An old contract address: opens the contract's application on its Contract tab. */
export function ContractRedirect() {
  const { contractId = "" } = useParams();
  const contract = useGetContract(contractId);
  if (contract.isPending) return <p className="text-muted">Opening the contract…</p>;
  const application = contract.data?.application_id;
  return (
    <Navigate
      replace
      to={
        application
          ? `/applications?open=${application}&section=Contract`
          : `/applications?unlinked=${contractId}`
      }
    />
  );
}
