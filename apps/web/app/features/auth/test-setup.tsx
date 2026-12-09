import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render } from "@testing-library/react";
import { setupServer } from "msw/node";
import { createRoutesStub } from "react-router";
import { afterAll, afterEach, beforeAll } from "vitest";

import { queryClient } from "./query-client";

// Fake API for the auth tests; each test adds its own handlers. Fictional data only.
export const server = setupServer();
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
  queryClient.clear();
});
afterAll(() => server.close());

export const ravi = {
  id: "0193b0a0-0000-7000-8000-000000000001",
  email: "ravi@example.com",
  name: "Ravi",
  role: "member",
  workspace_id: "0193b0a0-0000-7000-8000-000000000002",
  flags: {},
};

type Routes = Parameters<typeof createRoutesStub>[0];

export function renderRoutes(routes: Routes, path: string) {
  const Stub = createRoutesStub(routes);
  return render(
    <QueryClientProvider client={queryClient}>
      <Stub initialEntries={[path]} />
    </QueryClientProvider>,
  );
}
