import { StrictMode, startTransition } from "react";
import { hydrateRoot } from "react-dom/client";
import { HydratedRouter } from "react-router/dom";

import { registerServiceWorker } from "./lib/service-worker";
import { applyStoredTheme } from "./lib/theme";

// Before the first paint, so a dark choice never flashes light.
applyStoredTheme();

// Production only: in dev the mock API's own worker owns the same scope.
if (import.meta.env.PROD) void registerServiceWorker();

// Mocks only in dev and only when asked; the DEV check removes this code from production builds.
async function startMocks() {
  if (import.meta.env.DEV && import.meta.env.VITE_API_MOCKS === "1") {
    const { worker } = await import("./mocks/browser");
    await worker.start();
  }
}

// If the mock worker cannot start (for example in a private window), the app still starts, without mocks.
void startMocks()
  .catch((error: unknown) => console.error("The mock API did not start", error))
  .then(() =>
    startTransition(() => {
      hydrateRoot(
        document,
        <StrictMode>
          <HydratedRouter />
        </StrictMode>,
      );
    }),
  );
