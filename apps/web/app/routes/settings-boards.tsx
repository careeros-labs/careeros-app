import { JobBoards } from "../features/settings/job-boards";
import { PageHeader } from "../shell/page-header";

export default function SettingsBoards() {
  return (
    <>
      <PageHeader
        title="Job boards"
        purpose="What CareerOS reads from each job board, and what is not built yet."
      />
      <JobBoards />
    </>
  );
}
