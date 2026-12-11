# Careers sites we cannot read yet: what I measured, and a proposal

Written 10 Dec 2026 by Achyuth's builder. Plan row C2. Nothing here is built; it asks for 3 decisions (end of page).

## 1. What we read today

The careers-site reader (`sources/readers/careers_site.py`) reads a company's own site like this: robots.txt, then
the sitemaps, then job pages under a jobs/careers/positions/openings/vacancies/requisitions folder, then the
**JobPosting data block** in each page (JSON-LD, the data meant for Google). A page without that block is skipped.

## 2. What I measured

On 10 Dec I ran the real reader, read-only (nothing stored), on 22 big-company careers sites. It obeyed robots.txt,
waited 2 s between requests to one site, and sampled 3 job pages per site.

| Result | Sites (job pages found) | Count |
|---|---|---|
| **Read today**: job pages carry JSON-LD | Boeing (1,072), Qualcomm (2,255), Ericsson (587), Target (5,163), TEKsystems (1,199), Adobe (281), CVS Health (1,720) | 7 |
| **Job pages without JSON-LD** | Verizon (1,115: plain HTML, no job data block); Insight Global (89: 2 of 3 sampled pages had none) | 2 |
| **Job pages not found in the sitemaps** | IBM and Siemens (one sitemap per language, more files than the 5 a read may open; Siemens' pages sit under `/externaljobs/`, a folder name we do not look for); AT&T (one 5,000-row sitemap that starts with category pages); Walmart (its jobs are on another site); Oracle (empty sitemap) | 5 |
| **Cannot be read** | Lowe's and Best Buy (403, a browser check: never got around, H3); UnitedHealth (sitemap larger than our size limit); Apple, Home Depot and Dell (the careers address forwards to another site); Robert Half (no such host); Kforce (no sitemap) | 8 |

The reasons for IBM, Siemens and AT&T are my best reading of the sitemaps; each needs a closer look before a fix.

**What this says:** pages without JSON-LD are a real gap but a small one (2 of 22). **Not finding the job pages at
all is bigger** (5 of 22), and those sites may well carry JSON-LD once we find their pages.

One more finding: on Verizon's page our HTML-to-text step (`jobs/text.py`) lets style text leak into the job text
(`svg]:size-3.5">`). Modern sites put `>` inside class names; our tag pattern ends the tag there. This affects
every reader that turns HTML into text, not just this one.

## 3. Options for job pages without JSON-LD

**A. Microdata** (the older way to mark up job data). 0 of 22 sites used it. Skip for now.

**B. Read the page as text, with strict checks, no AI** (recommended, once allowed):
- Title from the page's one `<h1>`; job text from `<main>` or `<article>`; job id and link = the page address.
- Keep the page as a job only if all hold: exactly one `<h1>`; 500+ characters of text; an "Apply" link or button
  on the page; the page is under a job folder in the sitemap. Otherwise it is a "page without a job" (remembered
  and skipped, as in #360).
- Place, pay, contract type and dates are **not** taken from the page layout. They come later from the text through
  the fact rules we already have, each with its quote, or stay "Not stated" (H1: never invent facts).
- Turned on **per board** by an operator after a dry run (a new reader name, for example `careers_page_text`,
  chosen with `add-board --page-text`), never switched on by itself for every site. The job shows its source as
  "read from the page text".
- Size: about 250 lines plus tests; no migration, no endpoint, no new dependency.
- Risk: an info page (FAQ, team page) saved as a job. The checks above and the per-board choice keep this small.

**C. One reader per careers platform** (Phenom, Avature, Jibe, Radancy) that reads the platform's own job data in
the page. Good quality, but one reader each, and most of these sites already carry JSON-LD. Only where B is not
good enough.

**D. AI reads the page.** Not now: the AI gateway is not built, it costs money per page (H10 daily ceiling), and a
model can invent a fact (H1). Plain text extraction cannot invent anything.

## 4. Proposed order

1. **Find the job pages** (the bigger gap): per-language sitemaps, a few more folder names, and a sitemap that is
   cut at 5,000 rows. Each change starts with a dry run on the sites above, then a small PR.
2. **Fix the HTML-to-text leak** in `jobs/text.py` (helps every reader).
3. **Option B**, behind the per-board choice, first for Verizon and Insight Global.
4. C or D only if B's results are not good enough.

## 5. Decisions needed

| # | Question | Default until answered (H16) |
|---|---|---|
| 1 | May we store a job read from plain page text (no job data block), shown as "read from the page text", with its facts only from the text's own words? | No: such pages are skipped, as today |
| 2 | If yes: switched on per board by an operator after a dry run (recommended), or for every careers site? | Per board |
| 3 | Is the order in §4 right (find pages first, then the text fix, then B)? | Yes; steps 1 and 2 need no decision and start now |

**Answered 10 Dec 2026 by Achyuth** (full access, owner decision of 10 Dec in AGENTS.md): "yes to all 3,
build the plain-text reader". So: such jobs are stored and marked as read from the page text; the reader is chosen
per board (`careers_page_text`, `add-board ... --page-text`) after a dry run; the order stands (steps 1 and 2 are done:
#364, #373).

## 6. Limits of this check

3 pages per site, one day, from a home internet connection. A site that answers our home connection may answer a
cloud server differently. No site was read past its robots.txt, and none of these numbers are stored anywhere.
