import { type RouteConfig, index, layout, route } from "@react-router/dev/routes";

import { MORE, PLACES } from "./shell/places";

export default [
  layout("routes/shell.tsx", [
    index("routes/today.tsx"),
    // The other places share one placeholder page; the route id tells it which place to show.
    ...PLACES.filter((place) => place.id !== "today").map((place) =>
      route(place.path, "routes/place.tsx", { id: place.id }),
    ),
    route(MORE.path, "routes/more.tsx"),
    route("*", "routes/not-found.tsx"),
  ]),
] satisfies RouteConfig;
