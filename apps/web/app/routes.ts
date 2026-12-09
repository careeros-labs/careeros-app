import { type RouteConfig, index, layout, route } from "@react-router/dev/routes";

import { MORE, PLACES } from "./shell/places";

const placesWithAScreen = new Set(["today", "jobs"]);

export default [
  layout("routes/shell.tsx", [
    index("routes/today.tsx"),
    route("jobs", "routes/jobs.tsx"),
    // The other places share one placeholder page; the route id tells it which place to show.
    ...PLACES.filter((place) => !placesWithAScreen.has(place.id)).map((place) =>
      route(place.path, "routes/place.tsx", { id: place.id }),
    ),
    route(MORE.path, "routes/more.tsx"),
    route("*", "routes/not-found.tsx"),
  ]),
] satisfies RouteConfig;
