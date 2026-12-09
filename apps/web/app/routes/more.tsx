import { UserMenu } from "../features/auth/user-menu";
import { MoreLinks } from "../shell/nav";
import { PageHeader } from "../shell/page-header";
import { MORE } from "../shell/places";

export default function More() {
  return (
    <>
      <PageHeader title={MORE.label} purpose="The rest of CareerOS." />
      <nav aria-label="More">
        <MoreLinks />
      </nav>
      <div className="mt-6">
        <UserMenu />
      </div>
    </>
  );
}
