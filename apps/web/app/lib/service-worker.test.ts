import { describe, expect, it, vi } from "vitest";

import source from "../../public/sw.js?raw";
import { registerServiceWorker } from "./service-worker";

type Register = (url: unknown) => Promise<unknown>;

describe("registerServiceWorker", () => {
  function fakePolicies() {
    const made: { name: string; createScriptURL: (url: string) => string }[] = [];
    return {
      made,
      createPolicy(name: string, rules: { createScriptURL: (url: string) => string }) {
        made.push({ name, createScriptURL: rules.createScriptURL });
        return { createScriptURL: (url: string) => ({ trusted: rules.createScriptURL(url) }) };
      },
    };
  }

  it("registers /sw.js through one named Trusted Types policy", async () => {
    const register = vi.fn<Register>().mockResolvedValue({});
    const policies = fakePolicies();
    await registerServiceWorker({ register } as unknown as ServiceWorkerContainer, policies);
    expect(register).toHaveBeenCalledWith({ trusted: "/sw.js" });
    expect(policies.made.map((policy) => policy.name)).toEqual(["service-worker"]);
  });

  it("the policy refuses any other script URL", async () => {
    const policies = fakePolicies();
    await registerServiceWorker(
      { register: vi.fn<Register>().mockResolvedValue({}) } as never,
      policies,
    );
    const refuse = policies.made[0]?.createScriptURL;
    expect(() => refuse?.("https://evil.example/x.js")).toThrow(TypeError);
    expect(() => refuse?.("/assets/app.js")).toThrow(TypeError);
  });

  it("uses the plain URL where the browser has no Trusted Types", async () => {
    const register = vi.fn<Register>().mockResolvedValue({});
    await registerServiceWorker({ register } as never, undefined);
    expect(register).toHaveBeenCalledWith("/sw.js");
  });

  it("does nothing where service workers are missing (an http page, an old browser)", async () => {
    await expect(registerServiceWorker(undefined, fakePolicies())).resolves.toBeUndefined();
  });

  it("still claims the policy name where service workers are missing", async () => {
    const policies = fakePolicies();
    await registerServiceWorker(undefined, policies);
    expect(policies.made.map((policy) => policy.name)).toEqual(["service-worker"]);
  });

  it("a failed registration does not break the app", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const register = vi.fn<Register>().mockRejectedValue(new Error("blocked"));
    await expect(registerServiceWorker({ register } as never, undefined)).resolves.toBeUndefined();
    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });
});

// The real public/sw.js, run against a fake worker scope: fake caches, fake network.
type Handler = (event: unknown) => void;
type FakeRequest = { url: string; method: string; mode: string };

function startWorker({ online = true } = {}) {
  const handlers = new Map<string, Handler>();
  const stored = new Map<string, Map<string, Response>>();
  const key = (asked: string | FakeRequest) =>
    new URL(typeof asked === "string" ? asked : asked.url, "https://app.example").pathname;
  const network = vi.fn<(asked: string | FakeRequest) => Promise<Response>>(async (asked) => {
    if (!online) throw new TypeError("Failed to fetch");
    return new Response(`body of ${key(asked)}`, { status: 200 });
  });
  const caches = {
    async open(name: string) {
      const cache = stored.get(name) ?? new Map<string, Response>();
      stored.set(name, cache);
      return {
        async add(path: string) {
          cache.set(key(path), await network(path));
        },
        async put(asked: FakeRequest, response: Response) {
          cache.set(key(asked), response);
        },
      };
    },
    async match(asked: string | FakeRequest) {
      for (const cache of stored.values()) {
        const hit = cache.get(key(asked));
        if (hit) return hit.clone();
      }
      return undefined;
    },
    keys: async () => [...stored.keys()],
    delete: async (name: string) => stored.delete(name),
  };
  const shown: { title: string; options: NotificationOptions }[] = [];
  const opened: string[] = [];
  const scope = {
    location: { origin: "https://app.example" },
    addEventListener: (type: string, handler: Handler) => handlers.set(type, handler),
    registration: {
      showNotification: async (title: string, options: NotificationOptions) => {
        shown.push({ title, options });
      },
    },
    clients: { openWindow: async (url: string) => opened.push(url) },
  };
  // oxlint-disable-next-line no-new-func -- runs the shipped worker file as the browser would
  new Function("self", "caches", "fetch", source)(scope, caches, network);

  async function lifecycle(type: "install" | "activate") {
    const waits: Promise<unknown>[] = [];
    handlers.get(type)?.({ waitUntil: (work: Promise<unknown>) => waits.push(work) });
    await Promise.all(waits);
  }

  /** Sends one request through the worker; undefined = the worker left it to the browser. */
  async function send(path: string, init: { method?: string; mode?: string } = {}) {
    let answer: Promise<Response> | undefined;
    const url = path.startsWith("http") ? path : `https://app.example${path}`;
    handlers.get("fetch")?.({
      request: { url, method: init.method ?? "GET", mode: init.mode ?? "cors" },
      respondWith: (response: Promise<Response>) => (answer = response),
    });
    return answer && (await answer);
  }

  /** Fires a worker event that the worker answers with waitUntil, and waits for that work. */
  async function fire(type: string, event: object) {
    const waits: Promise<unknown>[] = [];
    handlers.get(type)?.({ ...event, waitUntil: (work: Promise<unknown>) => waits.push(work) });
    await Promise.all(waits);
  }

  const cachedPaths = () => [...stored.values()].flatMap((cache) => [...cache.keys()]);
  return {
    lifecycle,
    send,
    fire,
    shown,
    opened,
    cachedPaths,
    stored,
    network,
    goOffline: () => (online = false),
  };
}

describe("the service worker", () => {
  it("keeps the offline page when it is installed", async () => {
    const worker = startWorker();
    await worker.lifecycle("install");
    expect(worker.cachedPaths()).toEqual(["/offline.html"]);
  });

  it("never answers or stores /api/ or /auth/ requests, even page loads", async () => {
    const worker = startWorker();
    await worker.lifecycle("install");
    for (const path of ["/api/v1/me", "/api/v1/jobs?page=2", "/auth/google/callback"]) {
      expect(await worker.send(path)).toBeUndefined();
      expect(await worker.send(path, { mode: "navigate" })).toBeUndefined();
      expect(await worker.send(path, { method: "POST" })).toBeUndefined();
    }
    expect(worker.cachedPaths()).toEqual(["/offline.html"]);
  });

  it("leaves other sites and non-GET requests alone", async () => {
    const worker = startWorker();
    expect(await worker.send("https://other.example/assets/x.js")).toBeUndefined();
    expect(await worker.send("/assets/app-1.js", { method: "POST" })).toBeUndefined();
  });

  it("keeps built app files and answers them from the cache next time", async () => {
    const worker = startWorker();
    await worker.lifecycle("install");
    expect(await (await worker.send("/assets/app-1.js"))?.text()).toBe("body of /assets/app-1.js");
    worker.goOffline();
    expect(await (await worker.send("/assets/app-1.js"))?.text()).toBe("body of /assets/app-1.js");
    expect(worker.cachedPaths()).toEqual(["/offline.html", "/assets/app-1.js"]);
  });

  it("loads pages from the network and never stores them", async () => {
    const worker = startWorker();
    await worker.lifecycle("install");
    expect(await (await worker.send("/jobs/12", { mode: "navigate" }))?.text()).toBe(
      "body of /jobs/12",
    );
    expect(worker.cachedPaths()).toEqual(["/offline.html"]);
  });

  it("shows the offline page when a page cannot load", async () => {
    const worker = startWorker();
    await worker.lifecycle("install");
    worker.goOffline();
    expect(await (await worker.send("/jobs/12", { mode: "navigate" }))?.text()).toBe(
      "body of /offline.html",
    );
  });

  it("drops caches from older versions of the worker", async () => {
    const worker = startWorker();
    worker.stored.set("careeros-shell-old", new Map([["/assets/old.js", new Response("x")]]));
    await worker.lifecycle("install");
    await worker.lifecycle("activate");
    expect(worker.cachedPaths()).toEqual(["/offline.html"]);
  });
});

describe("the service worker's push alerts", () => {
  it("shows one plain notice and never the push's own text", async () => {
    const worker = startWorker();
    await worker.fire("push", { data: { text: () => "Offer from Example Bank: $90/hr" } });
    expect(worker.shown).toEqual([
      {
        title: "CareerOS",
        options: expect.objectContaining({
          body: "Something new needs you. Open CareerOS to see it.",
          data: { url: "/" },
        }),
      },
    ]);
  });

  it("opens the app on a tap, and only this site's pages", async () => {
    const worker = startWorker();
    const close = vi.fn<() => void>();
    for (const url of ["/jobs", "https://evil.example/x", "//evil.example/y", undefined]) {
      await worker.fire("notificationclick", { notification: { close, data: { url } } });
    }
    expect(worker.opened).toEqual([
      "https://app.example/jobs",
      "https://app.example/",
      "https://app.example/",
      "https://app.example/",
    ]);
    expect(close).toHaveBeenCalledTimes(4);
  });

  it("keeps nothing new in the cache", async () => {
    const worker = startWorker();
    await worker.lifecycle("install");
    await worker.fire("push", {});
    await worker.fire("notificationclick", {
      notification: { close: vi.fn<() => void>(), data: {} },
    });
    expect(worker.cachedPaths()).toEqual(["/offline.html"]);
  });
});
