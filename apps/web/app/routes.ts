import { type RouteConfig, index, layout, route } from "@react-router/dev/routes";

export default [
  route("sign-in", "routes/sign-in.tsx"),
  route("sign-in/link", "routes/sign-in-link.tsx"),
  // Every app page sits inside this layout, which only lets signed-in users through.
  layout("routes/app-layout.tsx", [index("routes/today.tsx")]),
] satisfies RouteConfig;
