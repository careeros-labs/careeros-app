import { StrictMode, startTransition } from "react";
import { hydrateRoot } from "react-dom/client";
import { HydratedRouter } from "react-router/dom";

// Mocks only in dev and only when asked; the DEV check removes this code from production builds.
async function startMocks() {
  if (import.meta.env.DEV && import.meta.env.VITE_API_MOCKS === "1") {
    const { worker } = await import("./mocks/browser");
    await worker.start();
  }
}

void startMocks().then(() =>
  startTransition(() => {
    hydrateRoot(
      document,
      <StrictMode>
        <HydratedRouter />
      </StrictMode>,
    );
  }),
);
