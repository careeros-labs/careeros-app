import { defineConfig } from "wxt";
import { apiBase } from "./lib/api-base";
import { ATS_HOSTS } from "./lib/ats-hosts";

const API_BASE = apiBase(process.env.WXT_API_BASE);

export default defineConfig({
  imports: false,
  vite: () => ({
    // Chrome preloads modules itself; Vite's fallback would add a fetch() to the popup.
    build: { modulePreload: { polyfill: false } },
    define: { "import.meta.env.WXT_API_BASE": JSON.stringify(API_BASE) },
  }),
  manifest: {
    name: "CareerOS",
    description:
      "Fill job application forms with your CareerOS profile and preview job pages to save. You check every answer and click Submit yourself.",
    permissions: ["activeTab", "identity", "scripting", "storage"],
    host_permissions: [...ATS_HOSTS, `${API_BASE}/*`],
  },
});
