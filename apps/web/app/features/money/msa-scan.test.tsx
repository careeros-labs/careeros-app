import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { MsaScan } from "./msa-scan";

describe("Contract text scan", () => {
  it("sends the pasted text only on Scan and shows each word with its text", async () => {
    const sent: unknown[] = [];
    server.use(
      http.post("/api/v1/contracts/scan", async ({ request }) => {
        sent.push(await request.json());
        return HttpResponse.json({
          hits: [
            {
              key: "net_60",
              label: "Net 60 payment",
              count: 1,
              excerpts: ["Payment is net 60 days"],
            },
          ],
          note: "Not legal advice.",
          ai_used: false,
        });
      }),
    );
    renderScreens({ "/": MsaScan }, "/");
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Payment is net 60 days" } });
    expect(sent).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Scan" }));
    expect(await screen.findByText("Net 60 payment (1)")).toBeTruthy();
    expect(sent).toEqual([{ text: "Payment is net 60 days" }]);
    expect(screen.getByText("Not legal advice.")).toBeTruthy();
  });
});
