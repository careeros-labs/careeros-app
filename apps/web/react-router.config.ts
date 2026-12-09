import type { Config } from "@react-router/dev/config";

// Static files only; FastAPI serves them on the same origin as /api/v1.
export default { ssr: false } satisfies Config;
