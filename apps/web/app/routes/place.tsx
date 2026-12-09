import { useMatches } from "react-router";

import { PageHeader } from "../shell/page-header";
import { placeById } from "../shell/places";

export default function Place() {
  const place = placeById(useMatches().at(-1)?.id);
  return <PageHeader title={place.label} purpose={place.purpose} />;
}
