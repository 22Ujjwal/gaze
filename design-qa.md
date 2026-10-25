# Workspace design QA

**Findings and fixes**

- **P1 — Literal Markdown in the saved answer.** The supplied screenshot shows
  `* **` as text, obscuring the event hierarchy. Marked and DOMPurify now render
  semantic lists, emphasis and headings; timestamp buttons are inserted only in
  safe text nodes. The existing saved result was reloaded without a new call.
  The combined `markdown-comparison.png` shows the same opening answer before
  and after. Fixed.
- **P2 — TRACER's eight-pixel canvas labels are hard to read.** The first combined
  timeline comparison retained the upstream small labels. The exporter now
  applies a documented 11px typography-only patch. The original template remains
  unchanged; final rendering and a regression test confirm all 15 labels. Fixed.
- **P1 — Empty patient fields and synthetic dates imply a clinical record.** The
  original viewer showed `Age: null`, a year-2000 date and a camera-switch control
  for a single-camera fictional recording. The saved public route uses elapsed
  source time, identifies fiction and omits absent chart/camera controls. Fixed.

## Comparison evidence

Source visual truth:

- User attachment: `Screenshot 2026-10-25 at 12.00.09.png`, 1156 × 1636 pixels.
  This is a cropped/zoomed report, with unknown CSS viewport and density.
- `data/local/design-review-20261025/source-tracer-timeline.png`: the pinned local
  TRACER viewer, 911 × 890 capture, first interval, chat closed.
- `data/local/design-review-20261025/source-public.png`: existing product colors,
  typography, spacing and panels.

Rendered implementation:

- `data/local/design-review-20261025/markdown-fixed.png`: 911 × 890, existing saved
  SNL answer, same input and output; not rerun.
- `data/local/design-review-20261025/implementation-heatmap-final.png` and
  [shareable timeline capture](docs/assets/tracer-timeline.png): 1280 × 720,
  first source interval, complete action matrix and source bounds.
- [deployed synthetic result](docs/assets/hosted-synthetic-result.png): 1280 × 720.
  DOM inspection confirms a 1280 × 720 CSS viewport, so no density rescaling was
  needed. The timestamp test showed the source at 3.299 seconds on the blue frame.

Full-view and focused comparisons were opened together in single image inputs:

1. `data/local/design-review-20261025/markdown-comparison.png` pairs the supplied
   report with the matching implementation answer region. The source was scaled
   to fit; layout and font-size differences caused by the source crop/zoom are
   not treated as defects. The comparison checks semantic rendering and hierarchy.
2. `data/local/design-review-20261025/timeline-comparison.png` pairs the original
   viewer with the first public implementation, without pretending their different
   viewport/layouts match pixel-for-pixel. It revealed the small-label issue.
3. `data/local/design-review-20261025/timeline-comparison-final.png` repeats that
   comparison after the typography fix. Original pixels are preserved on a padded
   comparison canvas. The same recording/action matrix is shown; source playback
   was within the first minute rather than at exactly the same second.

## Required surfaces

- **Fonts/typography:** existing DM Sans/Manrope product families retained; real
  headings, lists and bold replace Markdown syntax. Canvas text enlarged; a
  normal-size HTML table provides the equivalent values.
- **Spacing/layout:** original product panels and spacing reused; source, selected
  evidence, full timeline and report have distinct regions. No clipped controls
  or horizontal page overflow were observed at the tested desktop widths.
- **Colors/tokens:** existing green/cream palette retained. TRACER action-group
  colors remain unchanged, with textual labels and table values as alternatives.
- **Images/assets:** existing logo and official source player retained. No invented
  patient imagery, replacement icon system or redistributed source video.
- **Copy/content:** whole-recording input, saved timeline and new analysis are
  distinguished. Fiction, missing chart data, report excerpt and unverified model
  observations are explicit. Internal team planning remains off the product page.

## Interaction and console checks

- First/final interval selection, exact final 38.87-second interval and source
  link verified in the browser. Zoom/reset, hover and keyboard behavior tested
  against the actual reused renderer in DOM tests.
- Hosted unlock, direct upload, background completion, result download and a
  timestamp seek passed on production. Both the six-second fixture and complete
  14 MB fictional recording completed. Their results were preserved privately.
- Application console logs showed no errors during the hosted test. Two earlier
  Google sign-in warnings belonged to the Vercel login page, not this application.
- Six catalog tests cover filters, reset, empty/error states and source links.

**Residual test gap:** a physical phone/small mobile viewport was not captured.
Responsive rules exist, but this report does not claim mobile visual validation.
Multi-hour footage, live cameras, clinical EHR overlays and new-upload TRACER
indexing remain product work; the UI labels those limits.

No actionable P0/P1/P2 findings remain in the tested scope.

final result: passed

## Documentary extension — 25 October 2026

The existing product is the visual target, extended with the pinned TRACER
event lanes rather than a replacement timeline library. The documentary is a
different source and data type; it intentionally uses case intervals instead
of the fictional recording's 15-label perception matrix.

**Findings and fixes**

- **P2 — Internal case IDs cluttered the filters.** The first screenshot showed
  long IDs appended to every case label. Numbered case labels and a two-column
  layout now retain distinct cases without exposing implementation keys.
  `filters-comparison.png` shows the initial and final states together.
- **P2 — Lane labels covered early events.** In the first timeline screenshot,
  the white label overlay hid much of the first episode's markers. Labels now
  occupy a separate line above each track, preserving the original time mapping.
  `timeline-comparison.png` shows the correction; the final full-extent capture
  exposes all 77 markers across 12 cases and one unlinked transition lane.

Evidence is in `data/local/design-review-documentary-20261025/`:

- `product-comparison.png` combines the existing product capture
  `data/local/design-review-20261025/source-public.png` (911 × 890 pixels) with
  `selected-source.png` (1280 × 720). Different routes, source content, scroll
  positions and viewports are explicit; this checks shared visual language,
  not pixel-equivalent layout. Original pixels are preserved on a padded canvas.
- `initial-filters.png` and `final-filters.png` share the same 1280 × 720 viewport,
  search term and source bounds. Their combined input provides the focused
  typography/spacing comparison.
- `timeline.png` and `timeline-final.png` are combined at their native resolution;
  scroll positions differ to expose the respective problem and fixed tracks.
  The [shareable final capture](docs/assets/documentary-timeline.png) retains
  the complete 02:06:05.76 source axis.
- The browser reported a 1280 × 720 CSS viewport and devicePixelRatio 2; the
  browser screenshot API returned 1280 × 720 PNGs. No additional density scaling
  was applied.

**Required surfaces:** shared DM Sans/Manrope typography and green/cream tokens
remain. The intro is compact, source and selected evidence align, and case
labels are separate from markers. The existing logo and official source embed
are retained. No replacement imagery or source recording is shipped. Model
status, five unresolved content issues and unknown API cost are explicit.
No horizontal page overflow was observed (body width equals the viewport).

**Interactions:** case text search returned seven jockey events; an unmatched
query displayed the empty state; procedure filtering returned seven events.
Zoom/reset retained the exact source bounds. Selecting the 01:40:34 chapter
produced a source link at 6034 seconds and populated its evidence panel. The
ev-017 review link selected 1040 seconds. Selection returns the reader to the
source panel. Application console error log was empty. Unit tests additionally
cover checkbox filtering, keyboard selection, malicious labels and invalid times.
The source content and clinical claims were not validated by these UI tests.

Residual gaps: no physical-phone or small-viewport capture; no clinician review
or independent timestamp audit. Existing responsive rules are retained. These
gaps do not establish mobile usability or clinical accuracy.

No actionable P0/P1/P2 design findings remain in the tested desktop scope.

final result: passed

## Repository and product-story cleanup — 25 October 2026

The homepage now leads with the long documentary and explicitly labels the
older SNL section as the original fictional workflow check. The documentary
filters have a collapsed explanation of the nine event types, free-text
observations, evidence types and case colors. No analysis, source offsets,
model prompts or review findings changed.

Browser evidence is in `data/local/design-review-cleanup-20261025/`:
`before-home.png` and `after-home.png` use the same 911 × 890 viewport at the
page top. `event-vocabulary.png` records the expanded explanation at 1280 ×
720, with all 77 events loaded. Text and navigation fit at those widths; no
application console errors were reported. Mobile remains untested.

The shared answer renderer now also links elapsed timestamps above 99 minutes.
Regression tests cover 100:00, 126:05, equivalent hour notation, malformed
chains, source bounds and actual seek callbacks. All 153 Python tests,
45 subtests and 41 Node tests passed. Production verification follows the
merge; no new model calls were needed for this cleanup.

## Matched procedure study — 25 October 2026

The homepage now presents one experiment: whole-video Argon versus TRACER with
Argon, beginning with procedure steps and sequence. Existing evidence viewers,
uploads and saved results remain reachable. No analysis was rewritten to fit the
new story.

1. **Choose the study.** The previous homepage mixed documentary extraction,
   fictional-run usage and a large feature inventory. These are different tasks,
   so their proximity invited a comparison the data could not support. The new
   opening identifies the two approaches, the candidate recording and the fact
   that no surgical score exists. Healthy at the tested desktop width.
2. **Inspect the method and evidence.** The two approach cards lead to answer,
   citation and usage criteria. The documentary remains one direct navigation
   away; methodology and earlier demos sit in a native disclosure. This reduces
   navigation choices without deleting working evidence. Healthy in the tested
   desktop interactions.

Current-run evidence is in `data/local/design-review-benchmark-20261025/`:
`01-tracer-before.png`, `02-home-before.png`, `03-study-after.png`,
`04-method-after.png` and `05-study-final-local.png`. The local captures are
911 × 890 pixels. Each was inspected. The after views use the existing fonts,
colors, logo and components. The homepage's obsolete JavaScript was removed;
static content, links and the native disclosure need no replacement runtime.

The method disclosure opens and navigation targets exist. No application
console errors or horizontal overflow were observed at the tested width.
Headings, a skip link, textual status and native controls provide semantic
structure; this is not a screen-reader or full accessibility audit. Mobile
visual behavior and physical-device use remain unverified.

The synthetic model run checks backend execution separately; its successful
answer does not validate clinical accuracy or the UI's source claims. Production
verification and the final screenshot are recorded after deployment.
# Three-tab workspace — 25 October 2026

The existing site is the design reference. Overview now leads with the original
documentary and its saved evidence; Benchmark holds the comparison and limitations;
Live demo opens the existing upload flow. Navigation is shared across all seven
public HTML routes. No new timeline renderer or design system was introduced.

Before/after evidence is in `data/local/design-review-inspection-20261025/`:

- `01-before-home.png` and `02-after-home.png`: same 911 × 890 viewport, page top.
  Opened together to compare hierarchy, typography, spacing and content. The old
  experimental setup no longer obscures the source recording and timeline entry.
- `03-benchmark.png`: active tab, unrun surgical status and unchanged A/B methods.
  The third method is explicitly proposed, with no invented score or run control.
- `04-mobile-home.png` and `05-mobile-benchmark.png`: browser viewport set to
  390 × 844. All three navigation links remain visible; the video fits, cards
  stack, and body width equals viewport width. This is browser breakpoint testing,
  not a physical-phone test. The temporary viewport override was reset.
- `06-documentary-source.png`: selecting the existing event at 00:03:15 produced
  the original source link at 195 seconds and its saved 00:03:15–00:04:27 evidence.
  All 77 events remained loaded; the analysis file hash is unchanged.

Shared fonts, colors, logo, source embed and existing controls are retained.
Route navigation uses ordinary links with `aria-current`; it does not imitate
an in-page tab widget. Active states, labels and mobile layout were inspected.
The Benchmark disclosure opens correctly. Clip/frame model passes are described
as planned in the hosted interface, not presented as functioning controls.

The local static server cannot serve the analysis API, so its upload-page API
404 is not an end-to-end hosted test. The existing form and handler are unchanged;
production API readiness is checked after deployment. No source video, private
trace or downloaded frame is included in the public asset allowlist.
