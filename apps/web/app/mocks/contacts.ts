import type { ApplicationJobOut, PersonIn, PersonOut, PersonUpdateIn } from "@careeros/api-client";
import { HttpResponse, http } from "msw";

// Fictional contacts for the mock API and the tests.
export function makePerson(overrides: Partial<PersonOut> = {}): PersonOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000c1",
    name: "Priya Raman",
    role: "vendor_rep",
    company: "Example Staffing",
    title: "Bench sales recruiter",
    email: "priya@example.com",
    phone: "+1 555 010 0101",
    linkedin_url: "https://www.linkedin.com/in/priya-example",
    notes: "Prime vendor for Example Bank.",
    tags: ["prime"],
    last_contacted_on: "2026-12-01",
    source: "manual",
    applications: [],
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    version: 1,
    ...overrides,
  };
}

const conflict = () =>
  HttpResponse.json({ error: { code: "conflict", message: "" } }, { status: 409 });
const notFound = () =>
  HttpResponse.json({ error: { code: "not_found", message: "" } }, { status: 404 });

/**
 * Contact endpoints that keep people in memory and behave like the API: newest first, and a
 * change needs the version that was loaded (else 409). `jobOf` names the job of an application.
 */
export function peopleApi(jobOf: (applicationId: string) => ApplicationJobOut | undefined) {
  const people: PersonOut[] = [];
  const sent: (PersonIn | PersonUpdateIn)[] = [];
  const linked = (ids: string[] | null | undefined) =>
    (ids ?? []).flatMap((id) => {
      const job = jobOf(id);
      return job ? [{ application_id: id, job }] : [];
    });
  // shortcut: a tiny Connections.csv reader (no quoted commas); enough for the screens and tests.
  async function readFile(request: Request) {
    const file = (await request.formData()).get("file");
    const lines = typeof file === "string" || !file ? [] : (await file.text()).split(/\r?\n/);
    const start = lines.findIndex((line) => line.startsWith("First Name,"));
    if (start < 0) return null;
    const header = (lines[start] ?? "").split(",");
    const seen = new Set(people.map((p) => p.linkedin_url).filter(Boolean));
    const rows = lines.slice(start + 1).flatMap((line, at) => {
      if (!line.trim()) return [];
      const cells = line.split(",");
      const cell = (name: string) => cells[header.indexOf(name)]?.trim() || null;
      const name = [cell("First Name"), cell("Last Name")].filter(Boolean).join(" ");
      const url = cell("URL");
      const status = !name ? "bad" : url && seen.has(url) ? "existing" : "new";
      if (url) seen.add(url);
      const reason =
        status === "bad"
          ? "No name in this row."
          : status === "existing"
            ? "Already a contact."
            : null;
      return [
        {
          line: start + at + 2,
          status,
          name,
          company: cell("Company"),
          title: cell("Position"),
          email: cell("Email Address"),
          linkedin_url: url,
          reason,
        } as const,
      ];
    });
    const count = (status: string) => rows.filter((r) => r.status === status).length;
    return {
      rows,
      counts: { new: count("new"), existing: count("existing"), bad: count("bad") },
      has_contact_columns: header.includes("Company"),
    };
  }
  const notConnections = () =>
    HttpResponse.json(
      { error: { code: "validation_failed", message: "Not a Connections.csv" } },
      { status: 422 },
    );
  const handlers = [
    http.post("/api/v1/contacts/import/linkedin/preview", async ({ request }) => {
      const preview = await readFile(request);
      return preview ? HttpResponse.json(preview) : notConnections();
    }),
    http.post("/api/v1/contacts/import/linkedin", async ({ request }) => {
      const preview = await readFile(request);
      if (!preview) return notConnections();
      for (const row of preview.rows.filter((r) => r.status === "new")) {
        people.push(
          makePerson({
            id: crypto.randomUUID(),
            name: row.name,
            role: "other",
            company: row.company,
            title: row.title,
            email: row.email,
            linkedin_url: row.linkedin_url,
            notes: null,
            tags: [],
            last_contacted_on: null,
            source: "linkedin_export",
          }),
        );
      }
      const { new: created, existing, bad } = preview.counts;
      return HttpResponse.json({ created, existing, bad }, { status: 201 });
    }),
    http.get("/api/v1/contacts", () =>
      HttpResponse.json({ items: [...people].reverse(), next_cursor: null }),
    ),
    http.post("/api/v1/contacts", async ({ request }) => {
      const body = (await request.json()) as PersonIn;
      sent.push(body);
      const now = new Date().toISOString();
      const { application_ids, ...fields } = body;
      const person = makePerson({
        ...fields,
        id: crypto.randomUUID(),
        tags: body.tags ?? [],
        applications: linked(application_ids),
        created_at: now,
        updated_at: now,
        version: 1,
      });
      people.push(person);
      return HttpResponse.json(person, { status: 201, headers: { ETag: '"1"' } });
    }),
    http.get("/api/v1/contacts/:id", ({ params }) => {
      const person = people.find((p) => p.id === params.id);
      return person ? HttpResponse.json(person) : notFound();
    }),
    http.patch("/api/v1/contacts/:id", async ({ request, params }) => {
      const at = people.findIndex((p) => p.id === params.id);
      const current = people[at];
      if (!current) return notFound();
      if (request.headers.get("If-Match") !== `"${current.version}"`) return conflict();
      const body = (await request.json()) as PersonUpdateIn;
      sent.push(body);
      const { application_ids, ...fields } = body;
      const next = {
        ...current,
        ...fields,
        applications:
          application_ids === undefined ? current.applications : linked(application_ids),
        version: current.version + 1,
      } as PersonOut;
      people[at] = next;
      return HttpResponse.json(next);
    }),
    http.delete("/api/v1/contacts/:id", ({ request, params }) => {
      const at = people.findIndex((p) => p.id === params.id);
      const current = people[at];
      if (!current) return notFound();
      if (request.headers.get("If-Match") !== `"${current.version}"`) return conflict();
      people.splice(at, 1);
      return new HttpResponse(null, { status: 204 });
    }),
  ];
  return { handlers, people, sent };
}
