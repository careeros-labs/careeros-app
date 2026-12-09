import { describe, expect, it } from "vitest";

import apiRules from "../../../../api/src/careeros_api/profile/answers.py?raw";
import contractText from "../../../../../packages/schema/openapi.json?raw";
import { ANSWER_KEYS, YEARS_PREFIX } from "./answers";

type Contract = {
  paths: Record<string, Record<string, { description?: string }>>;
};

/** key -> kind, read from putAnswer's description: "Keys: a (in …), b (yes_no); c, d (text). Any other key is 422." */
function contractKinds(): Record<string, string> {
  const contract = JSON.parse(contractText) as Contract;
  const text =
    contract.paths["/api/v1/profiles/{profile_id}/answers/{key}"]?.put?.description ?? "";
  const list = /Keys:(.*?)\.\s+Any other\s+key/s.exec(text)?.[1] ?? "";
  const kinds: Record<string, string> = {};
  for (const group of list.replace(/\s+/g, " ").split(";")) {
    const kind = /\((yes_no|number|text)\b[^)]*\)\s*$/.exec(group)?.[1] ?? "missing";
    for (const key of group.replace(/\([^)]*\)/g, "").split(",")) kinds[key.trim()] = kind;
  }
  return kinds;
}

describe("Answer keys", () => {
  it("h7_web keys and kinds match the API contract", () => {
    const { [`${YEARS_PREFIX}<skill>`]: years, ...fixed } = contractKinds();
    expect(years).toBe("number");
    const web = Object.fromEntries(Object.entries(ANSWER_KEYS).map(([key, i]) => [key, i.kind]));
    expect(web).toEqual(fixed);
  });

  it("h7_web legal flags match the API's key table", () => {
    // The contract does not carry the legal flag, so it is read from the API's own table.
    const api = Object.fromEntries(
      [...apiRules.matchAll(/"(\w+)": \("(\w+)", (True|False)\)/g)].map(([, key, kind, legal]) => [
        key,
        { kind, legal: legal === "True" },
      ]),
    );
    const web = Object.fromEntries(
      Object.entries(ANSWER_KEYS).map(([key, { kind, legal }]) => [key, { kind, legal }]),
    );
    expect(Object.keys(api).length).toBeGreaterThan(10);
    expect(web).toEqual(api);
  });
});
