import { describe, expect, it } from "vitest";
import { apiBase } from "./api-base";

describe("the API base chosen at build time", () => {
  it("keeps only the origin of an https address in any mode", () => {
    expect(apiBase("https://api.careeros.example/some/path", "production")).toBe(
      "https://api.careeros.example",
    );
    expect(apiBase("https://api.careeros.example", "e2e")).toBe("https://api.careeros.example");
  });

  it("allows http://localhost only in development and e2e builds", () => {
    expect(apiBase(undefined, "development")).toBe("http://localhost:8000");
    expect(apiBase("http://localhost:9000", "e2e")).toBe("http://localhost:9000");
  });

  it("refuses a production build that would talk to the API without https", () => {
    expect(() => apiBase(undefined, "production")).toThrow(/https/);
    expect(() => apiBase("http://localhost:8000", "production")).toThrow(/https/);
    expect(() => apiBase("http://api.careeros.example", "production")).toThrow(/https/);
  });

  it("refuses plain http to any host other than localhost, even in development", () => {
    expect(() => apiBase("http://192.168.1.5:8000", "development")).toThrow(/https/);
    expect(() => apiBase("http://localhost.evil.example", "e2e")).toThrow(/https/);
  });
});
