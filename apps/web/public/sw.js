// CareerOS service worker: a fast start from stored app files, and a plain page when offline.
// It stores only the built app files (/assets/, the same for every person) and the offline page.
// It never answers or stores /api/ or /auth/ requests or pages: they hold resumes, mail and legal data.
// Push alerts carry no text: the notice is always the same plain words, so a lock screen never shows a job,
// a company or pay, and a push cannot put its own words or links on screen.
// shortcut: old /assets/ files from earlier deploys stay until CACHE changes; trim them if the cache grows.
const CACHE = "careeros-shell-v1";
const OFFLINE = "/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(OFFLINE)));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))),
      ),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(storedOrNetwork(request));
  } else if (
    request.mode === "navigate" &&
    !url.pathname.startsWith("/api/") &&
    !url.pathname.startsWith("/auth/")
  ) {
    // Pages always come from the network and are never stored.
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE)));
  }
  // Everything else goes to the network as if this worker were not here.
});

self.addEventListener("push", (event) => {
  event.waitUntil(
    self.registration.showNotification("CareerOS", {
      body: "Something new needs you. Open CareerOS to see it.",
      icon: "/icon-192.png",
      tag: "careeros",
      data: { url: "/" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const asked = new URL(event.notification.data?.url ?? "/", self.location.origin);
  const page = asked.origin === self.location.origin ? asked : new URL("/", self.location.origin);
  event.waitUntil(self.clients.openWindow(page.href));
});

async function storedOrNetwork(request) {
  const stored = await caches.match(request);
  if (stored) return stored;
  const response = await fetch(request);
  if (response.ok) await (await caches.open(CACHE)).put(request, response.clone());
  return response;
}
