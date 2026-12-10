// The DOM types do not include Trusted Types yet; this is the one part used here.
type ScriptUrlPolicies = {
  createPolicy(
    name: string,
    rules: { createScriptURL: (url: string) => string },
  ): { createScriptURL: (url: string) => unknown };
};

const WORKER = "/sw.js";

/** Starts public/sw.js: app files for a fast start and a plain page when offline. The CSP demands
 * Trusted Types for script URLs, so the URL goes through one named policy that allows only that file. */
export function registerServiceWorker(
  container: ServiceWorkerContainer | undefined = navigator.serviceWorker,
  policies = (globalThis as { trustedTypes?: ScriptUrlPolicies }).trustedTypes,
): Promise<void> {
  // Made even without service workers, so no later script can claim this allowed policy name.
  const policy = policies?.createPolicy("service-worker", {
    createScriptURL: (url) => {
      if (url !== WORKER) throw new TypeError(`Only ${WORKER} may be a service worker`);
      return url;
    },
  });
  if (!container) return Promise.resolve();
  const url = policy ? policy.createScriptURL(WORKER) : WORKER;
  // Browsers take a TrustedScriptURL here; the DOM types only list strings.
  return container.register(url as string).then(
    () => undefined,
    (error: unknown) => console.error("The offline helper did not start", error),
  );
}
