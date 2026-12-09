import { MoreLinks } from "../shell/nav";
import { PageHeader } from "../shell/page-header";

export default function More() {
  return (
    <>
      <PageHeader title="More" purpose="The rest of CareerOS." />
      <nav aria-label="More">
        <MoreLinks />
      </nav>
    </>
  );
}
