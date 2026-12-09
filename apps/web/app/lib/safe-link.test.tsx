import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SafeLink, safeHref } from "./safe-link";

afterEach(cleanup);

describe("SafeLink", () => {
  it("allows only http and https addresses", () => {
    expect(safeHref("https://jobs.example.com/apply/1")).toBe("https://jobs.example.com/apply/1");
    expect(safeHref("http://example.com")).toBe("http://example.com/");
    for (const bad of ["javascript:alert(1)", "data:text/html,hi", "/relative", "", null]) {
      expect(safeHref(bad)).toBeNull();
    }
  });

  it("opens a safe link in a new tab without giving the other site access", () => {
    render(<SafeLink href="https://example.com/job">Open</SafeLink>);
    const link = screen.getByRole("link", { name: "Open" });
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer nofollow");
  });

  it("shows only the words, never a link, for an unsafe address", () => {
    render(<SafeLink href="javascript:alert(1)">Open</SafeLink>);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("Open")).toBeTruthy();
  });
});
