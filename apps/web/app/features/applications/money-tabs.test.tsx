import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../../mocks/applications";
import { makeJob } from "../../mocks/jobs";
import { makeContract, makeOffer, moneyApi } from "../../mocks/money";
import { renderScreens, server } from "../../mocks/test-server";
import { ContractRedirect } from "../money/contract-redirect";
import { MoneyRedirect } from "../money/money-redirect";
import { ApplicationsPage } from "./applications-page";

// Fictional data only. Money tools live inside the application they belong to.
function serve(stage: Parameters<typeof makeApplication>[0]) {
  const application = makeApplication(stage);
  const offer = makeOffer({
    application_id: application.id,
    end_client: "Example Bank",
    id: "0193b0a0-0000-7000-8000-0000000000c1",
  });
  const other = makeOffer({
    application_id: "0193b0a0-0000-7000-8000-0000000000ff",
    end_client: "Elsewhere Ltd",
    id: "0193b0a0-0000-7000-8000-0000000000c2",
  });
  const contract = makeContract({ application_id: application.id });
  server.use(
    http.get("/api/v1/applications/views", () => HttpResponse.json([])),
    http.get("/api/v1/applications", () => HttpResponse.json(applicationPage([application]))),
    http.get("/api/v1/applications/:id", () => HttpResponse.json(application)),
    http.get("/api/v1/applications/:id/timeline", () => HttpResponse.json({ items: [] })),
    http.get("/api/v1/jobs/:id", ({ params }) =>
      HttpResponse.json(makeJob({ id: String(params.id) })),
    ),
    http.get("/api/v1/network/vendors", () => HttpResponse.json({ items: [] })),
  );
  const fake = moneyApi([offer, other], [contract]);
  server.use(...fake.handlers);
  return { application, contract };
}

const open = (id: string, extra = "") =>
  renderScreens({ "/applications": ApplicationsPage }, `/applications?open=${id}${extra}`);
const detail = () => screen.findByRole("region", { name: "Application details" });
const tabNames = (pane: HTMLElement) =>
  within(pane)
    .getAllByRole("tab")
    .map((t) => t.textContent);

describe("Offer and Contract tabs on an application", () => {
  it.each(["saved", "applied", "interview", "rejected", "withdrawn", "ghosted"] as const)(
    "no Offer tab at stage %s",
    async (stage) => {
      const { application } = serve({ stage });
      open(application.id);
      const pane = await detail();
      await within(pane).findByRole("tab", { name: "Job" });
      expect(tabNames(pane)).not.toContain("Offer");
    },
  );

  it.each(["offer", "negotiating", "accepted"] as const)(
    "the Offer tab shows only this application's offers at stage %s",
    async (stage) => {
      const { application } = serve({ stage });
      open(application.id);
      const pane = await detail();
      fireEvent.click(await within(pane).findByRole("tab", { name: "Offer" }));
      expect(await within(pane).findByRole("article", { name: "Example Bank" })).toBeTruthy();
      expect(within(pane).queryByText("Elsewhere Ltd")).toBeNull();
      expect(within(pane).getByRole("button", { name: "Add an offer" })).toBeTruthy();
    },
  );

  it("the Contract tab shows when the application has a contract, with its invoices", async () => {
    const { application } = serve({ stage: "accepted" });
    open(application.id);
    const pane = await detail();
    fireEvent.click(await within(pane).findByRole("tab", { name: "Contract" }));
    expect(await within(pane).findByRole("form", { name: "Extend the contract" })).toBeTruthy();
    expect(within(pane).getByRole("button", { name: "Add an invoice" })).toBeTruthy();
  });

  it("no Contract tab when the application has no contract", async () => {
    const { application } = serve({ stage: "offer" });
    server.use(...moneyApi([], []).handlers);
    open(application.id);
    const pane = await detail();
    await within(pane).findByRole("tab", { name: "Offer" });
    expect(tabNames(pane)).not.toContain("Contract");
  });

  it("?section=Contract opens that tab", async () => {
    const { application } = serve({ stage: "accepted" });
    open(application.id, "&section=Contract");
    const pane = await detail();
    expect(await within(pane).findByRole("form", { name: "End the contract" })).toBeTruthy();
  });
});

describe("The old Money addresses", () => {
  it("/money goes to Applications, with or without a query", async () => {
    renderScreens(
      { "/money": MoneyRedirect, "/applications": () => <p>Applications page</p> },
      "/money?tab=card",
    );
    expect(await screen.findByText("Applications page")).toBeTruthy();
  });

  it("/money/contracts/:id opens that contract's application on its Contract tab", async () => {
    const { contract } = serve({ stage: "accepted" });
    renderScreens(
      { "/money/contracts/:contractId": ContractRedirect, "/applications": ApplicationsPage },
      `/money/contracts/${contract.id}`,
    );
    const pane = await detail();
    expect(await within(pane).findByRole("form", { name: "Extend the contract" })).toBeTruthy();
  });

  it("a contract with no application opens in the unlinked section", async () => {
    const contract = makeContract({ application_id: null });
    serve({ stage: "applied" });
    server.use(...moneyApi([], [contract]).handlers);
    renderScreens(
      { "/money/contracts/:contractId": ContractRedirect, "/applications": ApplicationsPage },
      `/money/contracts/${contract.id}`,
    );
    expect(await screen.findByRole("form", { name: "Extend the contract" })).toBeTruthy();
  });
});

describe("Offers and contracts not linked to an application", () => {
  const heading = "Offers and contracts not linked to an application";

  it("shows nothing when every offer and contract has an application", async () => {
    const { application } = serve({ stage: "applied" });
    open(application.id);
    await detail();
    expect(screen.queryByText(heading)).toBeNull();
  });

  it("lists a contract with no application and opens it", async () => {
    serve({ stage: "applied" });
    server.use(...moneyApi([], [makeContract({ application_id: null })]).handlers);
    renderScreens({ "/applications": ApplicationsPage }, "/applications");
    expect(await screen.findByText(heading)).toBeTruthy();
    fireEvent.click(await screen.findByRole("link", { name: /Contract/ }));
    expect(await screen.findByRole("form", { name: "Extend the contract" })).toBeTruthy();
  });

  it("lists an offer with no application and opens it", async () => {
    serve({ stage: "applied" });
    const offer = makeOffer({ application_id: null, end_client: "Loose Ltd" });
    server.use(...moneyApi([offer], []).handlers);
    renderScreens({ "/applications": ApplicationsPage }, "/applications");
    expect(await screen.findByText(heading)).toBeTruthy();
    fireEvent.click(await screen.findByRole("link", { name: /Loose Ltd/ }));
    expect(await screen.findByRole("article", { name: "Loose Ltd" })).toBeTruthy();
  });
});
