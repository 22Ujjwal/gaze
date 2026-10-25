# Public demo

A static, read-only view of the completed fictional-video run. The frontend uses
the official YouTube embed and `demo.json`, a manually curated export of aggregate
usage and short paraphrased observations. It publishes no source video, raw model
transcript, patient chart or API credential.

Run from the repository root:

```bash
node web/build.mjs
python3 -m http.server 8097 --bind 127.0.0.1 --directory web/dist
python3 -m unittest discover -s web/tests -v
```

Open `http://127.0.0.1:8097`. The time segments change the displayed evidence; the
play button navigates the official embed to that source time. Workflow nodes
explain the actual processing stages. No action makes a model call.

## Vercel

Import the GitHub repository with the **Other** framework preset. The repository's
root `vercel.json` runs `node web/build.mjs` and selects `web/dist` as its static
output directory. The build uses only Node built-ins; no package install or
environment variables are required. Keep Git integration enabled for previews on
branches and production updates from the production branch.

The build copies an explicit five-file allowlist into a fresh `web/dist` directory.
README files, tests and other files are excluded even if they are added to `web/`.
The root `.vercelignore` also limits the upload. Publishing local run directories
would expose private traces and redistribute source media.

The long-running Python video worker remains local. A hosted upload/chat service
needs a separate authenticated API, job queue, durable storage and secret handling;
this static deployment does not supply them.

## Data contract

- `source`: public provenance and exact duration.
- `tracer_run`: measured totals and role breakdown, preserving unknown costs.
- `segments`: source offsets and short paraphrased model observations.
- `whole_video_run`: kept separate from the chunked TRACER run. If set to
  `status: "complete"`, provide `description`, `details` (a string array) and `note`
  from a verified run. Do not mark it complete based on model capability alone.

The source is fictional edited comedy. No clinical accuracy is claimed. Any new
public run must be explicitly approved for sharing and curated before replacing
`demo.json`. Frontend ownership: Ujjwal (`22Ujjwal`).
