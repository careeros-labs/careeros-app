import { DeleteAccount } from "./delete-account";
import { ExportData } from "./export-data";

/** Settings → Your data: take everything with you, or delete it all. */
export function YourDataSection() {
  return (
    <section aria-labelledby="your-data-heading" className="flex flex-col gap-6">
      <h2 id="your-data-heading" className="text-h2 font-semibold">
        Your data
      </h2>
      <ExportData />
      <DeleteAccount />
    </section>
  );
}
