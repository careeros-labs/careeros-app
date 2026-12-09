import { type RouteConfig, index, route } from "@react-router/dev/routes";

export default [
  route("sign-in", "routes/sign-in.tsx"),
  route("sign-in/link", "routes/sign-in-link.tsx"),
  index("routes/today.tsx"),
] satisfies RouteConfig;
