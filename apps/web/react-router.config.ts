import type { Config } from "@react-router/dev/config";

// SPA mode (D15): static files only, served by FastAPI on the same origin as /api/v1.
export default { ssr: false } satisfies Config;
