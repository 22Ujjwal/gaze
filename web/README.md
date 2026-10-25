# Argon Hospital web workspace

The public site provides:

- `/` states the two-arm surgical-video study, reference requirements and current status. Earlier demos and implementation details sit behind one disclosure.
- `/documentary/` explores a saved long-form analysis with source-linked events,
  case filters, uncertainty and run metadata. It is a model-reported evidence
  index, not a patient chart or TRACER action matrix.
- `/tracer/` replays the saved fictional recording using the actual pinned TRACER
  timeline renderer, captions and report lookup. No new model call occurs.
- `/analyze/` starts a new whole-video background analysis through the protected
  hosted API. This does not create a new TRACER index.
- `/features/` and `/sources/` document capabilities and upstream references.

See [WEB_WORKSPACE.md](../docs/WEB_WORKSPACE.md) for the source flow, exact reuse,
public export boundary and ownership notes.

## Build and preview

Run from the repository root:

```bash
npm ci
node web/build.mjs
python3 -m http.server 8097 --bind 127.0.0.1 --directory web/dist
```

Open `http://127.0.0.1:8097/`. The local static server serves the saved pages;
it cannot run the hosted upload API.

The build copies an explicit allowlist into a fresh `web/dist`, supplies the
shared sanitized Markdown renderer, and uses esbuild to bundle the upload client
with its pinned Vercel Blob dependency. Tests, private source artifacts, downloaded
media and unrelated development files are not public build inputs. Dependency
licenses remain in the output. New assets must be explicitly added to the build.

## Vercel

Use the repository's root `vercel.json`, the **Other** framework preset and the
normal Node dependency installation. It builds with `node web/build.mjs`, serves
`web/dist`, and routes the hosted API separately. Git integration provides branch
previews and updates the configured production branch.

Python runtime dependencies for the hosted API are declared in the root
`pyproject.toml`; `uv sync --no-install-project` installs them for local checks.
They are separate from the frontend build dependencies.

The saved pages require no model credentials. Live analysis requires server-only
Gemini credentials, access/session configuration and private Blob storage. Do not
put them in browser JavaScript or a public environment-variable prefix.
[HOSTED_JOBS.md](../docs/HOSTED_JOBS.md) documents the request lifecycle, limits,
cleanup and deployment checks. An access code is a supervised demo boundary, not
institutional patient-data authentication.

## Saved public data

`demo.json` preserves the earlier fictional-run usage summary and whole-video comparison
metadata. `tracer/demo.json` holds the approved recording's 15 action labels,
four exact source intervals, caption paraphrases and a labeled report excerpt.
`documentary/analysis.json` contains the reviewed public export of the documentary
run: proposed events and case links, review notes and measured API usage.
The official YouTube embeds supply playback. These exports contain no downloaded
video, private patient chart, raw private trace or credential.

For the SNL/TRACER example, the final interval ends at 218.87 seconds; it is not padded to four minutes.
Source-relative time is used on screen. Synthetic UTC values inside the TRACER
fixture are indexing keys, not clinical dates. Activity labels are model output,
not reference annotations. No clinical accuracy or matched cost advantage is
claimed.

Regeneration and provenance are documented in [tracer/README.md](tracer/README.md)
and [documentary/README.md](documentary/README.md).
The generated files are checked in so deployment does not need private local data.
Ujjwal (`22Ujjwal`) retains frontend ownership, including tickets #3, #4 and #8;
the overlapping implementation requested by Ali requires review, not reassignment.
