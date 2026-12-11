import type { MailStatusOut, UsageOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { letterKeysOn } from "../lib/letter-keys";
import { resetGap, storedGap } from "../lib/rate-gap";
import { SOURCES } from "../mocks/sources";
import { NO_MAILBOX, NO_AI_USE, renderScreens, server } from "../mocks/test-server";
import Settings from "./settings";

function open(path = "/settings") {
  return renderScreens({ "/settings": Settings, "/sign-in": () => <h1>Sign in</h1> }, path);
}

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

describe("Settings", () => {
  it("offers System, Light and Dark under Appearance (dark theme added 10 Dec)", async () => {
    open();
    await screen.findByRole("heading", { name: "Settings" });
    const group = screen.getByRole("group", { name: "Appearance" });
    expect(
      within(group)
        .getAllByRole("radio")
        .map((r) => r.closest("label")?.textContent),
    ).toEqual(["System", "Light", "Dark"]);
  });

  it("turns single-letter keyboard shortcuts off and on with a labelled switch", async () => {
    open();
    const toggle = await screen.findByRole<HTMLInputElement>("switch", {
      name: "Single-letter keyboard shortcuts",
    });
    expect(toggle.checked).toBe(true);
    // A real form control, so Tab reaches it and Space flips it.
    toggle.focus();
    expect(document.activeElement).toBe(toggle);

    fireEvent.click(toggle);
    expect(toggle.checked).toBe(false);
    expect(letterKeysOn()).toBe(false);
    expect(screen.getByText("Off")).toBeTruthy();

    fireEvent.click(toggle);
    expect(letterKeysOn()).toBe(true);
  });

  it("shows the signed-in email and signs out", async () => {
    let loggedOut = false;
    server.use(
      http.post("/auth/logout", () => {
        loggedOut = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();

    const account = await screen.findByRole("region", { name: "Account" });
    expect(await within(account).findByText("ravi@example.com")).toBeTruthy();
    fireEvent.click(within(account).getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    expect(loggedOut).toBe(true);
  });

  it("says in plain words what is coming", async () => {
    open();
    const section = await screen.findByRole("region", { name: "Notifications" });
    expect(section.textContent).toMatch(/Coming soon/);
    // Autopilot is real now: it has its own page, linked from here.
    expect(screen.queryByRole("region", { name: "Autopilot" })).toBeNull();
  });

  it("test_co_brd_01 links to the job boards page from Mail and alerts", async () => {
    open();
    const link = await screen.findByRole("link", {
      name: "Job boards: what CareerOS reads from each",
    });
    expect(link.getAttribute("href")).toBe("/settings/boards");
  });
});

describe("Export", () => {
  it("is a plain download link to the CSV file, which opens in Excel", async () => {
    open();
    const section = await screen.findByRole("region", { name: "Export" });
    const link = within(section).getByRole("link", { name: "Download my applications (CSV)" });
    expect(link.getAttribute("href")).toBe("/api/v1/applications/export.csv");
    expect(link.hasAttribute("download")).toBe(true);
    expect(section.textContent).toMatch(/open in Excel/);
  });

  it("has a plain download link to one Excel workbook with everything", async () => {
    open();
    const section = await screen.findByRole("region", { name: "Export" });
    const link = within(section).getByRole("link", { name: "Download everything (Excel)" });
    expect(link.getAttribute("href")).toBe("/api/v1/export/workbook.xlsx");
    expect(link.hasAttribute("download")).toBe(true);
  });
});

describe("Job sources", () => {
  it("shows each board's status with an icon and a word, its last read, jobs and problem", async () => {
    server.use(http.get("/api/v1/sources/health", () => HttpResponse.json(SOURCES)));
    open();
    const section = await screen.findByRole("region", { name: "Job sources" });
    expect(await within(section).findByText("3 boards: 1 OK, 1 failing, 1 paused.")).toBeTruthy();

    const rows = within(section).getAllByRole("row").slice(1);
    const cells = rows.map((row) =>
      within(row)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    );
    expect(cells.map((c) => [c[0], c[1], c[2], c[4], c[5]])).toEqual([
      ["Acme Analytics", "greenhouse", "OK", "42", ""],
      ["Example Bank", "workday", "Failing", "7", "The board did not answer in time."],
      ["Lakeside Talent Partners", "lever", "Paused", "0", "The board's address no longer exists."],
    ]);
    expect(cells[2]?.[3]).toBe("Never");
    expect(rows[0]!.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("says so when the boards cannot be loaded, with Try again", async () => {
    server.use(
      http.get("/api/v1/sources/health", () =>
        HttpResponse.json({ error: { code: "internal_error", message: "" } }, { status: 500 }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Job sources" });
    expect(await within(section).findByText(/Job sources could not be loaded/)).toBeTruthy();
    expect(within(section).getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});

describe("Pay estimates", () => {
  it("saves a new range, refuses a bad one, and Reset goes back to 15–25", async () => {
    resetGap();
    open();
    const section = await screen.findByRole("region", { name: "Pay estimates" });
    const lowest = within(section).getByRole<HTMLInputElement>("textbox", { name: "Lowest %" });
    const highest = within(section).getByRole<HTMLInputElement>("textbox", { name: "Highest %" });
    expect([lowest.value, highest.value]).toEqual(["15", "25"]);

    fireEvent.change(lowest, { target: { value: "30" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save range" }));
    expect(
      within(section).getByText("The first number must not be bigger than the second."),
    ).toBeTruthy();
    expect(storedGap()).toEqual({ min: 15, max: 25 });

    fireEvent.change(lowest, { target: { value: "10" } });
    fireEvent.change(highest, { target: { value: "20" } });
    fireEvent.click(within(section).getByRole("button", { name: "Save range" }));
    expect(storedGap()).toEqual({ min: 10, max: 20 });
    expect(
      within(section).getByText(
        "Saved. Example: $70 ÷ 1.20 = $58.33 and $70 ÷ 1.10 = $63.64, so $70/hr C2C ≈ $58–64/hr W2.",
      ),
    ).toBeTruthy();

    fireEvent.click(within(section).getByRole("button", { name: "Reset" }));
    expect(storedGap()).toEqual({ min: 15, max: 25 });
    expect(lowest.value).toBe("15");
  });
});

describe("Mail", () => {
  const READONLY = "https://www.googleapis.com/auth/gmail.readonly";
  const CONNECTED: MailStatusOut = {
    ...NO_MAILBOX,
    connected: true,
    can_connect: true,
    provider: "google",
    address: "ravi@example.com",
    scopes: ["openid", READONLY],
    connected_at: "2026-12-09T14:05:00Z",
  };

  it("opens Google's page as a full-page visit when Connect Gmail is pressed", async () => {
    const google = "https://accounts.google.com/o/oauth2/v2/auth?scope=gmail.readonly";
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...NO_MAILBOX, can_connect: true }),
      ),
      http.post("/api/v1/mail/connect/google", () =>
        HttpResponse.json({ authorization_url: google }),
      ),
    );
    const assign = vi.spyOn(window.location, "assign").mockImplementation(() => {});
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(section.textContent).toMatch(/Limited Use/);
    fireEvent.click(await within(section).findByRole("button", { name: "Connect Gmail" }));

    await vi.waitFor(() => expect(assign).toHaveBeenCalledWith(google));
    assign.mockRestore();
  });

  it("says why Connect Gmail did not work", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...NO_MAILBOX, can_connect: true }),
      ),
      http.post("/api/v1/mail/connect/google", () =>
        HttpResponse.json({ error: { code: "not_configured", message: "" } }, { status: 503 }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    fireEvent.click(await within(section).findByRole("button", { name: "Connect Gmail" }));
    expect(await within(section).findByRole("alert")).toHaveProperty(
      "textContent",
      "Connecting Gmail is not set up on this server.",
    );
  });

  it("tells a person who may not connect yet, with no button", async () => {
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(await within(section).findByText(/open only to the founders/)).toBeTruthy();
    expect(within(section).queryByRole("button", { name: "Connect Gmail" })).toBeNull();
  });

  it("shows the connected mailbox, then disconnects after a confirm, deleting data when ticked", async () => {
    let status = CONNECTED;
    const deletes: string[] = [];
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
      http.get("/api/v1/me/data-counts", () =>
        HttpResponse.json({
          items: [{ key: "mail_messages", label: "kept job emails", count: 312 }],
        }),
      ),
      http.delete("/api/v1/mail", ({ request }) => {
        deletes.push(new URL(request.url).search);
        status = { ...NO_MAILBOX, can_connect: true };
        return new HttpResponse(null, { status: 204 });
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(await within(section).findByText("ravi@example.com")).toBeTruthy();
    expect(section.textContent).toMatch(/read only/);

    fireEvent.click(within(section).getByRole("button", { name: "Disconnect Gmail" }));
    fireEvent.click(within(section).getByRole("button", { name: "Cancel" }));
    expect(deletes).toEqual([]);

    fireEvent.click(within(section).getByRole("button", { name: "Disconnect Gmail" }));
    fireEvent.click(
      within(section).getByRole("checkbox", { name: "Also delete the mail data CareerOS kept" }),
    );
    expect(
      await within(section).findByText(
        "This deletes 312 kept job emails and the jobs that came only from them.",
      ),
    ).toBeTruthy();
    fireEvent.click(within(section).getByRole("button", { name: "Yes, disconnect" }));

    const connect = await within(section).findByRole("button", { name: "Connect Gmail" });
    // The buttons just used are gone: the focus moves to the new main button, not the page.
    expect(document.activeElement).toBe(connect);
    expect(deletes).toEqual(["?delete_data=true"]);
  });

  it("shows the last sync and asks for a sync now", async () => {
    let syncs = 0;
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({
          ...CONNECTED,
          last_sync_at: new Date(Date.now() - 5.5 * 60_000).toISOString(),
          counts: { messages: 4, jobs: 3, by_category: [] },
          unknown_share: 0.25,
        }),
      ),
      http.post("/api/v1/mail/sync", () => {
        syncs += 1;
        return new HttpResponse(null, { status: 202 });
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(
      await within(section).findByText(/Last checked: 5 min ago · next check in 10 min/),
    ).toBeTruthy();
    expect(section.textContent).toMatch(/3 jobs from 4 job mails/);
    expect(within(section).getByText("25% of kept mail could not be sorted.")).toBeTruthy();

    fireEvent.click(within(section).getByRole("button", { name: "Sync now" }));

    expect(await within(section).findByText(/Reading your mail now/)).toBeTruthy();
    expect(syncs).toBe(1);
  });

  it("says when it last checked for new mail", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({
          ...CONNECTED,
          last_sync_at: new Date(Date.now() - 12.5 * 60_000).toISOString(),
          last_checked_at: new Date(Date.now() - 2.5 * 60_000).toISOString(),
        }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(await within(section).findByText(/Checked for new mail 2 min ago/)).toBeTruthy();
    expect(section.textContent).toMatch(/Last checked: 12 min ago/);
  });

  it("asks to read older mail again, once, and says it is safe", async () => {
    let asked = 0;
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
      http.post("/api/v1/mail/backfill", () => {
        asked += 1;
        return new HttpResponse(null, { status: 202 });
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(await within(section).findByText(/Mail you removed here comes back\./)).toBeTruthy();
    fireEvent.click(await within(section).findByRole("button", { name: "Read older mail again" }));
    expect(await within(section).findByText(/last 24 months again.*not added twice/)).toBeTruthy();
    expect(asked).toBe(1);
    expect(within(section).queryByRole("button", { name: "Read older mail again" })).toBeNull();
  });

  it("says when Sync now must wait", async () => {
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
      http.post("/api/v1/mail/sync", () =>
        HttpResponse.json({ error: { code: "rate_limited", message: "" } }, { status: 429 }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(await within(section).findByText(/Not read yet/)).toBeTruthy();
    fireEvent.click(within(section).getByRole("button", { name: "Sync now" }));
    expect(await within(section).findByRole("alert")).toHaveProperty(
      "textContent",
      "A sync was asked for less than a minute ago. Try again in a minute.",
    );
  });

  it("asks the person to connect again when Google no longer accepts the connection", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...CONNECTED, needs_reconnect: true }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect((await within(section).findByRole("alert")).textContent).toMatch(
      /Google stopped CareerOS from reading this mailbox/,
    );
    expect(within(section).getByRole("button", { name: "Connect Gmail again" })).toBeTruthy();
    expect(within(section).queryByRole("button", { name: "Sync now" })).toBeNull();
  });

  it("warns that some job mail is not being read only when reading is broken", async () => {
    const warning =
      /Some job mails could not be read in the last 4 checks\. We are looking into it; your other mail is fine\./;
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...CONNECTED, skip_streak: 2, reading_broken: false }),
      ),
    );
    const { unmount } = open();
    let section = await screen.findByRole("region", { name: "Mail" });
    await within(section).findByRole("button", { name: "Sync now" });
    expect(section.textContent).not.toMatch(/could not be read in the last/);
    unmount();

    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...CONNECTED, skip_streak: 4, reading_broken: true }),
      ),
    );
    open();
    section = await screen.findByRole("region", { name: "Mail" });
    expect((await within(section).findByRole("alert")).textContent).toMatch(warning);
  });

  it("says how the last run went, without any mail content", async () => {
    const runs: [MailStatusOut["last_run"], RegExp][] = [
      [{ result: "ok", at: null, skipped: 0, error: null }, /Last run: all read\./],
      [
        { result: "skipped", at: null, skipped: 2, error: null },
        /Last run: 2 mails could not be read and were left out\./,
      ],
      [
        { result: "busy", at: null, skipped: 0, error: null },
        /Last run: Gmail asked CareerOS to slow down; the rest is read soon\./,
      ],
      [
        { result: "error", at: null, skipped: 0, error: "ReadTimeout" },
        /Last run stopped \(ReadTimeout\); it tries again soon\./,
      ],
    ];
    for (const [lastRun, text] of runs) {
      server.use(
        http.get("/api/v1/mail/status", () =>
          HttpResponse.json({ ...CONNECTED, last_run: lastRun }),
        ),
      );
      const { unmount } = open();
      const section = await screen.findByRole("region", { name: "Mail" });
      expect(await within(section).findByText(text)).toBeTruthy();
      unmount();
    }
  });

  it("pauses and resumes mail reading", async () => {
    let status: MailStatusOut = CONNECTED;
    const sent: unknown[] = [];
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
      http.patch("/api/v1/mail", async ({ request }) => {
        const body = (await request.json()) as { paused: boolean };
        sent.push(body);
        status = { ...status, paused: body.paused };
        return HttpResponse.json(status);
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    const pause = await within(section).findByRole("checkbox", { name: "Pause mail reading" });
    expect(within(section).getByRole("button", { name: "Sync now" })).toBeTruthy();

    fireEvent.click(pause);

    expect(await within(section).findByText(/Mail reading is paused/)).toBeTruthy();
    expect(within(section).queryByRole("button", { name: "Sync now" })).toBeNull();
    expect(sent).toEqual([{ paused: true }]);
    fireEvent.click(within(section).getByRole("checkbox", { name: "Pause mail reading" }));
    expect(await within(section).findByRole("button", { name: "Sync now" })).toBeTruthy();
    expect(sent).toEqual([{ paused: true }, { paused: false }]);
  });

  it("shows how far reading older mail has got, and nothing once it is done", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...CONNECTED, older_mail: { read: 1200, total: 4800 } }),
      ),
    );
    const { unmount } = open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(
      await within(section).findByText(
        /Reading older mail \(the last 24 months\): 1,200 of 4,800 mails looked at\./,
      ),
    ).toBeTruthy();
    unmount();
    server.use(http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)));
    open();
    const done = await screen.findByRole("region", { name: "Mail" });
    await within(done).findByRole("checkbox", { name: "Pause mail reading" });
    expect(done.textContent).not.toMatch(/Reading older mail/);
  });

  it("keeps job mail until the person deletes it, unless they choose a time", async () => {
    let status: MailStatusOut = CONNECTED;
    const sent: unknown[] = [];
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
      http.patch("/api/v1/mail", async ({ request }) => {
        const body = (await request.json()) as { keep_mail: MailStatusOut["keep_mail"] };
        sent.push(body);
        status = { ...status, keep_mail: body.keep_mail };
        return HttpResponse.json(status);
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    const keep = await within(section).findByRole("combobox", { name: "Keep job mail" });
    expect((keep as HTMLSelectElement).value).toBe("until_deleted");

    fireEvent.change(keep, { target: { value: "90_days" } });

    await waitFor(() => expect(sent).toEqual([{ keep_mail: "90_days" }]));
    await waitFor(() => expect((keep as HTMLSelectElement).value).toBe("90_days"));
  });

  it("moves stages by mail only after the person turns it on", async () => {
    let status: MailStatusOut = CONNECTED;
    const sent: unknown[] = [];
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
      http.patch("/api/v1/mail", async ({ request }) => {
        const body = (await request.json()) as { auto_move: boolean };
        sent.push(body);
        status = { ...status, auto_move: body.auto_move };
        return HttpResponse.json(status);
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    const auto = await within(section).findByRole("checkbox", {
      name: "Move stages automatically when sure",
    });
    expect((auto as HTMLInputElement).checked).toBe(false);
    expect(
      within(section).getByText(/Moves only sure, forward steps; you can Undo for 30 days\./),
    ).toBeTruthy();

    fireEvent.click(auto);

    await waitFor(() => expect(sent).toEqual([{ auto_move: true }]));
    await waitFor(() =>
      expect(
        (
          within(section).getByRole("checkbox", {
            name: "Move stages automatically when sure",
          }) as HTMLInputElement
        ).checked,
      ).toBe(true),
    );
  });

  it("says how many rejections the person still confirms before they move on their own", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({
          ...CONNECTED,
          auto_move: true,
          rejections_to_confirm: 3,
          rejections_warmup_total: 12,
        }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(
      await within(section).findByText(
        "Rejections still ask you until you have confirmed 12 (3 to go).",
      ),
    ).toBeTruthy();
  });

  const tested = (category: string, mails: number, caught: number, wrong = 0, moves = false) => ({
    category,
    mails,
    caught,
    wrong,
    moves_on_its_own: moves,
  });

  it("says nothing moves on its own before the blind test mail exists", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({
          ...CONNECTED,
          accuracy: {
            mails: 0,
            categories: ["confirmation", "interview", "offer", "rejection"].map((c) =>
              tested(c, 0, 0),
            ),
          },
        }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(
      await within(section).findByText(
        "Not enough proof yet, so every stage change asks you first.",
      ),
    ).toBeTruthy();
    expect(within(section).queryByText(/Tested on/)).toBeNull();
  });

  it("says honestly when no category has enough proof to move on its own", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({
          ...CONNECTED,
          accuracy: {
            mails: 220,
            categories: [
              tested("confirmation", 22, 13, 1),
              tested("interview", 22, 12),
              tested("offer", 22, 13, 1),
              tested("rejection", 22, 13),
            ],
          },
        }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(
      await within(section).findByText(
        "Tested on 220 made-up mails written without seeing the rules. Not enough proof yet, so every stage change asks you first.",
      ),
    ).toBeTruthy();
    expect(within(section).queryByText(/caught/)).toBeNull();
  });

  it("shows the counts of the categories that have enough proof, and which still ask", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({
          ...CONNECTED,
          accuracy: {
            mails: 260,
            categories: [
              tested("confirmation", 40, 38, 1, true),
              tested("interview", 22, 12),
              tested("offer", 22, 13, 1),
              tested("rejection", 42, 40, 0, true),
            ],
          },
        }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(
      await within(section).findByText(
        "Tested on 260 made-up mails written without seeing the rules: caught 38 of 40 receipts and 40 of 42 rejections. Other test mails taken for one of these: 1 for receipts.",
      ),
    ).toBeTruthy();
    expect(
      within(section).getByText(
        "Interviews and offers always ask you first: not enough proof yet.",
      ),
    ).toBeTruthy();
  });

  it("drops the rejection count once the person confirmed 10", async () => {
    server.use(
      http.get("/api/v1/mail/status", () =>
        HttpResponse.json({ ...CONNECTED, auto_move: true, rejections_to_confirm: 0 }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    await within(section).findByRole("checkbox", { name: "Move stages automatically when sure" });
    expect(within(section).queryByText(/Rejections still ask you/)).toBeNull();
  });

  it("says so when Google sends the person back connected", async () => {
    server.use(http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)));
    open("/settings?mail=connected");
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(within(section).getByRole("status").textContent).toBe("Gmail is connected.");
  });

  it("turns Save reply drafts to Gmail on by asking Google for the drafts permission", async () => {
    const google = "https://accounts.google.com/o/oauth2/v2/auth?scope=gmail.compose";
    const asked: string[] = [];
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)),
      http.patch("/api/v1/mail", () =>
        HttpResponse.json({ error: { code: "mail_scope_missing", message: "" } }, { status: 409 }),
      ),
      http.post("/api/v1/mail/connect/google", ({ request }) => {
        asked.push(new URL(request.url).search);
        return HttpResponse.json({ authorization_url: google });
      }),
    );
    const assign = vi.spyOn(window.location, "assign").mockImplementation(() => {});
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    const box = await within(section).findByRole("checkbox", {
      name: "Save reply drafts to Gmail",
    });
    expect(section.textContent).toMatch(/It never sends; you do\./);

    fireEvent.click(box);

    await vi.waitFor(() => expect(assign).toHaveBeenCalledWith(google));
    expect(asked).toEqual(["?drafts=true"]);
    expect(within(section).queryByRole("alert")).toBeNull();
    assign.mockRestore();
  });

  it("turns Save reply drafts to Gmail off without going to Google", async () => {
    let status: MailStatusOut = { ...CONNECTED, drafts_enabled: true };
    const sent: unknown[] = [];
    let asked = 0;
    server.use(
      http.get("/api/v1/mail/status", () => HttpResponse.json(status)),
      http.patch("/api/v1/mail", async ({ request }) => {
        const body = (await request.json()) as { drafts_enabled: boolean };
        sent.push(body);
        status = { ...status, drafts_enabled: body.drafts_enabled };
        return HttpResponse.json(status);
      }),
      http.post("/api/v1/mail/connect/google", () => {
        asked += 1;
        return HttpResponse.json({ authorization_url: "https://accounts.google.com/" });
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "Mail" });
    const box = await within(section).findByRole("checkbox", {
      name: "Save reply drafts to Gmail",
    });
    expect((box as HTMLInputElement).checked).toBe(true);

    fireEvent.click(box);

    await waitFor(() => expect(sent).toEqual([{ drafts_enabled: false }]));
    await waitFor(() => expect((box as HTMLInputElement).checked).toBe(false));
    expect(asked).toBe(0);
  });

  it("says whether Google gave the drafts permission", async () => {
    server.use(http.get("/api/v1/mail/status", () => HttpResponse.json(CONNECTED)));
    const { unmount } = open("/settings?mail_error=drafts_not_granted");
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(within(section).getByRole("alert").textContent).toMatch(
      /did not allow CareerOS to make drafts/,
    );
    unmount();
    open("/settings?mail=drafts_on");
    const done = await screen.findByRole("region", { name: "Mail" });
    expect(within(done).getByRole("status").textContent).toMatch(/Gmail Drafts/);
  });

  it("says in plain words why Google sent the person back without a connection", async () => {
    open("/settings?mail_error=scope_missing");
    const section = await screen.findByRole("region", { name: "Mail" });
    expect(within(section).getByRole("alert").textContent).toMatch(/permission to read your mail/);
  });
});

describe("AI use", () => {
  const USED: UsageOut = {
    ...NO_AI_USE,
    items: [
      { ...NO_AI_USE.items[0]!, used: 2 },
      { ...NO_AI_USE.items[1]!, used: 7 },
    ],
  };

  it("shows runs today and this month against the limits, and when they start again", async () => {
    server.use(http.get("/api/v1/usage", () => HttpResponse.json(USED)));
    open();
    const section = await screen.findByRole("region", { name: "AI use" });
    expect(await within(section).findByText(/AI runs today: 2 of 5\. More from /)).toBeTruthy();
    expect(within(section).getByText(/AI runs this month: 7 of 100\. More from /)).toBeTruthy();
    expect(section.textContent).not.toMatch(/credit|\$|token/i);
    expect(section.textContent).toMatch(/Runs stopped before the AI was called do not count\./);
  });

  it("says which brain does the AI work, and whether a local one answers", async () => {
    const local = { ...USED, ai_provider: "local" as const, ai_reachable: false };
    server.use(
      http.get("/api/v1/usage", () =>
        HttpResponse.json({ ...local, ai_label: "free model on this Mac (qwen3.5:9b)" }),
      ),
    );
    open();
    const section = await screen.findByRole("region", { name: "AI use" });
    expect(
      await within(section).findByText(
        "AI: free model on this Mac (qwen3.5:9b) (not reachable: is Ollama running?)",
      ),
    ).toBeTruthy();
  });

  it("pauses and resumes AI with the switch", async () => {
    let usage = USED;
    const sent: unknown[] = [];
    server.use(
      http.get("/api/v1/usage", () => HttpResponse.json(usage)),
      http.patch("/api/v1/usage", async ({ request }) => {
        const body = (await request.json()) as { ai_paused: boolean };
        sent.push(body);
        usage = { ...usage, ai_paused: body.ai_paused };
        return HttpResponse.json(usage);
      }),
    );
    open();
    const section = await screen.findByRole("region", { name: "AI use" });
    fireEvent.click(await within(section).findByRole("checkbox", { name: "Pause AI" }));
    expect(await within(section).findByText(/AI is paused/)).toBeTruthy();
    fireEvent.click(within(section).getByRole("checkbox", { name: "Pause AI" }));
    await waitFor(() => expect(within(section).queryByText(/AI is paused/)).toBeNull());
    expect(sent).toEqual([{ ai_paused: true }, { ai_paused: false }]);
  });

  it("says truthfully what leaves, one line per group", async () => {
    open();
    await screen.findByRole("heading", { name: "Privacy and data" });
    for (const line of [
      "Nothing here leaves your account unless you export it or put it in a reply you send.",
      "Export gives you a file on this device. Deleting your account removes your data 30 days after you confirm; until then you can cancel.",
      "Autopilot asks before anything is sent. Job sources are fetched; your data is not sent to them. When CareerOS AI writes a draft, the text it needs is sent to our AI provider.",
    ]) {
      expect(screen.getByText(line)).toBeTruthy();
    }
  });
});
