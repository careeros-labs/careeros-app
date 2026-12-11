import { Navigate } from "react-router";

/** The old Money page is gone: its tools now live in each application, and on Me. */
export function MoneyRedirect() {
  return <Navigate to="/applications" replace />;
}
