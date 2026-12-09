import { useGetHealth } from "@careeros/api-client";

import { Card, CardFooter } from "../components/card";
import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

const today = placeById("today");

function ApiStatus() {
  const { data, isPending, isError, refetch } = useGetHealth();
  if (isPending) return <p className="text-muted">Checking the API…</p>;
  if (isError)
    return (
      <p className="text-warn">
        The API is not reachable right now.{" "}
        <button type="button" onClick={() => void refetch()} className="font-medium underline">
          Try again
        </button>
      </p>
    );
  return (
    <p className="text-ok">
      API is {data.status} (version {data.version}).
    </p>
  );
}

export default function Today() {
  return (
    <>
      <PageHeader title={today.label} purpose={today.purpose} />
      <div className="max-w-xl">
        <Card tone="mint">
          <div className="p-5">
            <h2 className="text-h2 font-semibold">Welcome back</h2>
            <p className="mt-1">
              Nothing needs you yet. New jobs and things to decide will show here.
            </p>
          </div>
          <CardFooter>
            <ApiStatus />
          </CardFooter>
        </Card>
      </div>
    </>
  );
}
