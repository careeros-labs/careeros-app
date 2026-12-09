import { Link } from "react-router";

import { PageHeader } from "../shell/page-header";

export default function NotFound() {
  return (
    <>
      <PageHeader title="Page not found" purpose="This address does not exist in CareerOS." />
      <Link to="/" className="text-primary underline">
        Go to Today
      </Link>
    </>
  );
}
