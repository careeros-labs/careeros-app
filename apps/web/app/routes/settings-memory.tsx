import { MemoryPage } from "../features/memories/memory-page";
import { PageHeader } from "../shell/page-header";

export default function SettingsMemory() {
  return (
    <>
      <PageHeader
        title="What CareerOS remembers"
        purpose="Rules learned from your edits: see where each came from, change it or delete it."
      />
      <MemoryPage />
    </>
  );
}
