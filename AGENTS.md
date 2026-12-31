# Agent / contributor guide

Working rules for anyone — human or agent — changing this repo.

## Engineering rules

<!-- shared-engineering-rules -->
Shared across the Arango tooling estate. Claude Code loads `CLAUDE.md`, so a
local `CLAUDE.md` must contain the line `@AGENTS.md` for these rules to reach it.
Workspace interaction rules are in `docs/development/UI_RULES.md`. Keep each rule
in one place.

### Read before write
Match the codebase, don't fight it. Before writing anything, search for how it is
already done: existing patterns, utilities, similar types, endpoint shapes, test
helpers, error conventions. If a helper exists, call it — don't write a second
one. Reuse the established naming, file organisation, error handling and logging
style. Your job is to make the codebase *more* consistent, not less.

### Surface, don't guess
A wrong guess implemented is worse than an honest question asked. Try to resolve
uncertainty yourself first (codebase, docs, tests). If it is still unclear —
ambiguous requirements, several valid approaches, a breaking change, an
architectural choice, unclear scope — state what you understand, what is
unclear, and the options with trade-offs, then wait. Confidence is not a
substitute for the user's knowledge.

### Incremental over atomic
Small steps that individually work beat large steps that eventually work. Each
increment must be verifiable, reversible, reviewable in under five minutes, and
deployable on its own. At every checkpoint the tree must compile, pass tests and
be functional. Refactor by adding alongside, migrating callers one at a time,
then removing the old. Warning signs: more than ~5 files at once, an hour with no
commit, or a change you cannot describe in one sentence — slice smaller.

### Test what you touch
Changed code means changed behaviour, and behaviour needs a test. New function →
unit test. New endpoint → integration test. Bug fix → a regression test that
would have caught it. Refactor → existing tests must pass, and if they don't
cover the path, add coverage *first*. For every file you modify, check there is a
test file, that it covers what you changed, and that you actually ran it. Tests
must be deterministic, fast, isolated, clearly named, and assert behaviour rather
than absence of a crash. "I tested manually" and "I'll add tests later" are not
acceptable.

### Verify before claiming done
If you didn't run it, you didn't ship it. Before saying work is complete: build
it, test it, actually exercise the changed path, and look at the output. Frontend
(`frontend/`): `npm run typecheck`, `test`, `build` (no lint is configured).
Backend: `pytest`, plus the CI gates in `.github/workflows/ci.yml` — `flake8
--select=E9,F63,F7,F82` and `black --check graph_analytics_ai tests` fail the
build; `mypy` is advisory. Claiming "I've implemented X" without verifying X
works is not a mistake, it's a false statement.

### Comprehensiveness over simplification
This is production software; simplification is the enemy of completeness. Every
change must address error handling (no swallowed errors — every handler does
something, with messages saying what failed, with what input, and why), edge
cases (empty/nil, boundaries, invalid input, unicode, concurrency), configuration
rather than hardcoding for anything that could differ across environments, test
completeness, observability (structured logging, metrics, health), security
(validate at boundaries, no secrets in code or logs, authz checks), documentation,
UI states (loading / error / empty / success, plus accessibility), data integrity
(validation, constraints, transactions, idempotency) and performance (pagination,
caching, indexing). Never ship happy-path-only, empty catch blocks, magic numbers,
copy-paste divergence, or `console.log` debugging.

### Wiring over deletion
Unused code usually means a missing feature, not garbage. A linter warning about
an unused import, variable or parameter is a request to *finish the
implementation*, not to delete it. Do not delete "unused" code without proving it
is genuinely obsolete. An unused `ctx` gets passed down; an unused `err` gets
handled; an unused prop gets wired to rendering or logic; a `useEffect` missing
dependencies gets a stabilised dependency via `useCallback`/`useMemo` — never an
`eslint-disable`. Anything added in the previous turn is mandatory to use. A
passing lint check on a broken feature is a failure.

### Modularity and structure
Everything has a place. Size limits: source 1500 lines, tests 2000, config 500,
docs 1000 — past that, split. Split also when you cannot find things without
searching or the file holds unrelated concerns. Placement: shared types in the
core/types module, tests beside their source (except E2E), configs in `configs/`,
scripts in `scripts/` — not the repo root. Each module should have one
responsibility, a minimal public API, hidden internals, and be independently
testable. A new developer should be able to find any file from what it does,
without searching.

### Mock fidelity
A test that passes against a wrong-signature mock is a test that didn't run.
Before mocking any production symbol, open the real declaration and read it; the
mock's constructor args, method signatures and field types must mirror the real
ones so a signature change breaks the test. Never infer a mock's shape from how
the test reads it, and never use `any` to make a mock "flexible" — that disables
the safety net. This rule exists because of a real bug: a mocked `ApiError` took
`(status, message)` while the real class takes `(status, body)`; every test was
internally consistent, CI was green, and the error-handling assertions proved
nothing. The frontend uses vitest (mocks are `vi.fn()`); its tests live in
`__tests__/` directories beside the source under `frontend/src/`.

### Checkpoint regularly
Commit early, push often; large uncommitted changesets are disasters waiting to
happen. Commit when a feature is complete, when tests pass, before a risky
refactor, before switching tasks, and before ending a session. One logical change
per commit — if you can't describe it in one line it's too big. Use scoped,
descriptive messages (`fix(curation): atomic reparent endpoint`), not "updates" or
"wip".

## Requirements

`docs/PRD_AGENTIC_GRAPH_ANALYTICS_UI.md` says what the product must do.

- Never claim a requirement is implemented without a `file:line` reference. A
  test is not an implementation.
- If the code rightly differs from the PRD, propose new PRD text. Do not leave
  the difference unmentioned, and do not edit the PRD until the change is accepted.

## Arango UI design rules

These cover how the interface looks. For how it behaves — where actions live, how
objects open, how destructive actions are confirmed — read
`docs/development/UI_RULES.md` before changing `frontend/src/components/`.

All interfaces must match the ArangoDB web platform (Agentic AI Suite, chat,
GraphRAG). The values below are the tokens in `frontend/src/app/styles.css`, which is
the source of truth. Do not introduce shades outside these groups; add a token instead.

### Brand and hierarchy
Clean and professional with generous white space. Teal is the action colour
(primary buttons, links, checkmarks, active states); lime takes that role on dark
surfaces. Dark slate text on white in content areas. The side rail is dark teal with
white icons and labels in both themes. Red is for errors and deletions only, used
sparingly.

### Typography
**Inter** globally — no decorative fonts. Headings semi-bold and clearly larger
than body text; body text regular. **Geist Mono** for code, technical blocks and
inline variables. Both are self-hosted; do not load fonts from a CDN.

### Colour

Primary and actions:

| Token | Light | Dark | Usage |
| --- | --- | --- | --- |
| `--aga-accent` | `#00576e` teal | `#befe99` lime | Links, checkmarks, active states |
| `--aga-accent-strong` | `#014654` | `#b0eb8f` | Hover on primary elements |
| `--aga-accent-fill` | `#00576e` | `#befe99` | Primary button fill |
| `--aga-accent-fill-text` | `#f8fafc` | `#014654` | Text on that fill |
| `--aga-accent-soft` | `#eefbd5` | lime @ 16% | Selected tabs, chips, pills |

Text and layout:

| Token | Light | Dark | Usage |
| --- | --- | --- | --- |
| `--aga-bg` | `#ffffff` | `#020618` | Page background |
| `--aga-panel-soft` | `#f1f5f9` | `#1d293d` | Panels, tables, code blocks |
| `--aga-border` | `#e2e8f0` | white @ 10% | Subtle separators |
| `--aga-text` | `#1d293d` | `#f8fafc` | Paragraphs, labels, standard text |
| `--aga-muted` | `#62748e` | `#90a1b9` | Helper text, hints, secondary info |
| `--aga-danger` | `#9f0712` | `#ff6467` | Error messages, destructive buttons |

Side rail, the same in both themes:

| Token | Value | Usage |
| --- | --- | --- |
| `--aga-rail-from` / `--aga-rail-to` | `#014654` / `#012d3a` | Background gradient |
| `--aga-rail-text` | `#ffffff` | Icons and labels |
| `--aga-rail-hover` | `#06838a` | Hover highlight |
| `--aga-rail-selected` | `#befe99` | Selected item, with `#014654` text |

### Brand assets
**Avocado icon** — the square mark only, used in the narrow left side menu or as
the app icon. **Full logo** — Avocado plus the "ArangoDB" wordmark in dark text,
only on white or pale pages.

### Screen patterns

**Home / AI Suite landing** — white or soft background image; title must read
exactly `"Arango Agentic AI Suite"`; clean cards with short feature descriptions
and prominent teal `"Run"` buttons.

**Chat interfaces (GraphRAG, Ada, …)** — white chat canvas; text input bounded by
thin gray borders; teal for the send button; responses rendered
as clean markdown with headings, bullets and light-gray code boxes.

**Forms and settings** — clean white background; readable dark-gray descriptive
labels above or beside inputs; a primary teal confirm button alongside a
secondary gray cancel.

**Data visualisations and graphs** — light gray workspace canvas; teal
accents for selected nodes and paths; nodes and text labels must stay legible
against the canvas.
