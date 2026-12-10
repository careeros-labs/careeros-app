import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";

import { Chip } from "./chip";

afterEach(cleanup);

function Filter() {
  const [on, setOn] = useState(true);
  return (
    <Chip selected={on} onClick={() => setOn(!on)}>
      Watched
    </Chip>
  );
}

describe("Chip", () => {
  it("a filter chip shows × when selected, and pressing it clears the filter", () => {
    render(<Filter />);
    const chip = screen.getByRole("button", { name: /Watched/ });
    expect(chip.textContent).toContain("×");
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    expect(chip.textContent).not.toContain("×");
  });

  it("a choice chip shows it is selected without a ×", () => {
    render(
      <Chip kind="choice" selected onClick={() => {}}>
        Weekly review
      </Chip>,
    );
    const chip = screen.getByRole("button", { name: "Weekly review" });
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    expect(chip.textContent).toBe("Weekly review");
  });
});
