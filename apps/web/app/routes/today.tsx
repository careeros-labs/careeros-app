import { useGetHealth } from "@careeros/api-client";

function ApiStatus() {
  const { data, isPending, isError } = useGetHealth();
  if (isPending) return <p className="text-gray-500">Checking the API…</p>;
  if (isError) return <p className="text-amber-700">The API is not reachable right now.</p>;
  return (
    <p className="text-green-700">
      API is {data.status} (version {data.version}).
    </p>
  );
}

export default function Today() {
  return (
    <main className="mx-auto max-w-3xl p-6">
      <h1 className="text-2xl font-semibold">Today</h1>
      <p className="mt-2">CareerOS is starting. Your job search will show here.</p>
      <div className="mt-4">
        <ApiStatus />
      </div>
    </main>
  );
}
