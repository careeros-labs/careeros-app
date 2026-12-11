import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LogoTile, hueOf, initialsOf } from "./logo-tile";

describe("LogoTile", () => {
  it("shows the first letters of up to two words", () => {
    expect(initialsOf("Capital One")).toBe("CO");
    expect(initialsOf("infosys")).toBe("I");
    expect(initialsOf("  Wells  Fargo Advisors ")).toBe("WF");
    expect(initialsOf("😀 Labs")).toBe("😀L");
  });

  it("gives the same company the same colour everywhere, whatever the case", () => {
    expect(hueOf("Capital One")).toBe(hueOf("capital one"));
    expect(hueOf("Capital One")).not.toBe(hueOf("Wells Fargo"));
  });

  it("is decoration only and uses the hue tokens", () => {
    const { container } = render(<LogoTile name="Capital One" />);
    const tile = container.firstElementChild as HTMLElement;
    expect(tile.getAttribute("aria-hidden")).toBe("true");
    expect(tile.textContent).toBe("CO");
    expect(tile.style.background).toBe(`var(--h-${hueOf("Capital One")}-bg)`);
  });
});
