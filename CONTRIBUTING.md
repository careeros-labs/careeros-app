# Contributing

How a change gets from your machine into `main`. The rules themselves live in one place each:
[AGENTS.md](AGENTS.md) (how to work, branches, commits, what never to do, who owns what) and
[docs/rules.md](docs/rules.md) (coding rules). This page only links to them.

## 1. Set up

Follow "Start" in the [README](README.md): `make setup`, `make db`, then `make api` and `make web`.

## 2. Make a branch

Branch off the latest `main`, one branch per pull request, in your own git worktree:

```sh
git fetch origin
git worktree add ../careeros-app-saved-searches -b feature/saved-searches origin/main
```

Name and commit rules: AGENTS.md "Commits and branches". Small example: branch `fix/sse-reconnect`, commit
"Reconnect the live feed after the laptop wakes up".

## 3. Check before every commit

```sh
make check    # the gate: lint, types, tests, build, contract, licences
make audit    # known security holes in packages (needs the internet)
```

After an API change run `make gen` first, so `packages/schema/openapi.json` and the client match the code.

## 4. Open a pull request

Push only your own branch, then `gh pr create`. The template asks what changed, how you checked it (command and
its last lines), what is not tested, the book pages and requirement IDs, and screenshots for screen changes.

## 5. Review

A reviewer reads every pull request and answers with a comment whose first line is one of:

- `REVIEW: BLOCKER (<short reason>)`: must be fixed first. The reviewer reads the new commits again.
- `REVIEW: OK (<n> minor)`: may be merged; the minor points can wait for a later PR.

Changes to sign-in, the database, encryption, sending mail, applying, the contract or a migration are also read
by the other founder (book: build/workflow.md §3). Who may merge, and when: AGENTS.md "Never".

API changelog: add one new file `docs/api-changelog.d/<short-name>.md` per contract PR (a dated line, like those in
`docs/api-changelog.md`, which is now only the history). Different files never conflict. The generated client is split
per tag and per model, so PRs with different endpoints do not touch the same file either. A contract PR opened
before this change: merge main, move your new line into a fragment file, run `make gen` once, commit.
