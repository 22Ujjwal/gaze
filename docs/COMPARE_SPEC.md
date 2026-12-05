# Compare page: spec

Status: draft for approval. No code is written until this is approved.
Route: `/compare` (new). Ali's existing pages are not touched.
Mode: Operate (judges inspect evidence), presented by the team on a shared screen.

## Job

Show the Google final-round judges, in one deliberate pass, three things in order:

1. what Gemini 4 Argon can do on its own,
2. what the TRACER harness adds,
3. what we built and measured on top, with every answer traceable to footage.

The page is a saved run. Nothing on it calls a model. It says so.

## How it is paced

One page. Each section fills one screen and snaps into place. Arrow keys,
scroll or the section rail advance. Nothing scrolls inside a section.
Every section has a fixed name, shown in the rail, so a reviewer can say
"change section 2".

## Sections

| # | Name | What the audience learns | Content | Source |
|---|---|---|---|---|
| 0 | **Overview** | The story in one line and the three steps | One sentence, the three step names as the rail, "Saved run, not live" | this spec |
| 1 | **Argon** | Argon 4 is strong on video and long context | Rows: LVBench; GraphWalks up to 128k (BFS F1); GraphWalks 256k to 1M (BFS F1); Chartography. Columns: Gemini 4 Argon, GPT-6 Astra, Claude Fable 5.1, Claude Opus 5.5. Bars, values, best per row marked | Gemini 4 Argon model card, "results as of October, 2026" |
| 2 | **Argon + harness** | A harness lifts accuracy a lot | Rows: TRACER harness (ours) with five agent models. Columns: Video, EHR, Cross-modal, Avg. | TRACER paper, Table 1 |
| 3 | **Argon + harness + our work** | Our version answers, cites footage, and records everything | Question + tabs; video; two-lane evidence timeline (given to the model vs cited); the two answers with timecode chips that seek the video | our saved SNL run |
| 4 | **Run record** | What it cost and what is unknown | One table, one row per measurement, one column per method. Preprocessing shown separately from question usage. Unknown shown as "Not recorded" | our saved run |

### Section 1 data (copied from the model card, October 2026)

| Benchmark | Gemini 4 Argon | GPT-6 Astra | Claude Fable 5.1 | Claude Opus 5.5 |
|---|---|---|---|---|
| LVBench | 91.7% | 87.5% | 79.7% | 83.7% |
| GraphWalks, up to 128k, BFS (F1) | 99.7% | 98.7% | 91.4% | 90.6% |
| GraphWalks, 256k to 1M, BFS (F1) | 84.2% | 71.8% | 65.0% | 66.8% |
| Chartography | 71.6% | 71.0% | 46.2% | 66.3% |

Scope line on the section: these are Google's general benchmarks. They are not
hospital accuracy.

### Section 2 data (TRACER paper, Table 1)

TRACER harness (ours), accuracy % on TRAJECTORY-144, averaged over 5 gold-answer placements.

| Agent model | Video | EHR | Cross-modal | Avg. |
|---|---|---|---|---|
| gpt-oss-20b | 50.3 | 93.1 | 40.0 | 57.4 |
| Qwen3.5 9B | 49.5 | 95.4 | 52.5 | 57.9 |
| Gemini 3.1 Flash Lite | 53.9 | 96.2 | 45.0 | 61.0 |
| Gemma-4 31B | 61.8 | 100.0 | 47.5 | 67.9 |
| Gemini 3.5 Flash | 72.0 | 99.2 | 72.5 | 76.9 |

Decisions recorded from the owner: the row block is labelled "TRACER harness (ours)"
and only these rows are shown. Scope line kept on the section, because it is
factual and judges will ask: ICU patient video, not Argon 4, not the SNL scene.

### Section 3 content (what is real, what is labelled)

- Measured and real: totals, calls, tokens, latency, settings, source hash,
  duration (from `web/demo.json`; whole-video 24,436 tokens, TRACER 99,612).
- Illustrative and labelled: answer text, until Ali supplies a cleared export.
- Not shown: a human reference answer (none exists yet; AH-02). It will sit in its
  own labelled place when it does, never inside a generated answer.

## Essentials kept (from AH-04, nothing silently dropped)

- Evidence clicks seek the original video, adding the interval offset.
- Whole source is distinguished from evidence actually given to the model.
- Reference answers stay separate from generated answers.
- Explicit states: not run, cannot answer, failed, unknown usage.
- First-question totals include TRACER preprocessing; additional-question usage is separate.
- Fixtures cover a trailing partial minute (3:00 to 3:39) and an unanswered question.
- No model request from the browser; no key; no local paths.
- No accuracy, clinical or cost claim. Dollar cost stays "not verified".

## Cut (duplicates and weight removed)

- The per-method grid with repeated settings, usage notes and call records: collapsed into section 4.
- "What the model received" paragraphs: carried only by the timeline lanes.
- Repeated footer notes: each caveat appears once, where it applies.
- The failed-run preview toggle on the page face: moves to a hidden `?state=` query, kept for testing.

## Not on this page

Documentary, upload, features and recording timeline stay on Ali's pages.

## Acceptance

1. Six checks above under "Essentials kept" pass, with tests where logic exists.
2. Every number on the page traces to one of three cited sources in this spec.
3. Section names in the rail match the table above exactly.
4. At 1440x900 and 1920x1080 each section fits one screen with no inner scroll.
5. At 390 px width sections stack and nothing overflows horizontally.
6. Impeccable detector reports 0 anti-patterns; text is at least 12 px; body contrast is at least 4.5:1.
7. Keyboard: arrows move between sections, chips and lanes are focusable, focus ring visible.

## Open items (need owner or Ali)

- Real answer text for the saved questions (replace illustrative).
- Whether the whole-video baseline used the same question as saved question 1.
- Vercel: serving a Vite app at `/compare` needs a `vercel.json` change; Ali reviews it.
- Paper and model-card figures are transcribed by hand; a second person should spot-check them.
