# Deployment and team workflow

The shared workspace is live at **https://argon-hospital.vercel.app**.
`/tracer/` replays saved results; `/analyze/` runs a new whole-video analysis
after the user unlocks the team demo.
Vercel project `argon-hospital` belongs to account `ali-maq`, under the
`alis-projects-b102d2cc` team. It is connected to `Ali-Maq/argon-hospital`.
The repository remains private. Saved examples and documentation are publicly
readable; hosted jobs require team access and a session-bound job token.

GitHub deploys `main` to production. A successful deployment confirms the website
build, not media availability or a completed model run. Each teammate's deployment
access is separate from their GitHub repository access.

## Make a change

1. Pick your assigned [issue](https://github.com/Ali-Maq/argon-hospital/issues)
   and move it to **In progress** on the
   [Kanban board](https://github.com/users/Ali-Maq/projects/2/).
2. Pull `main`, create a feature branch and make the smallest useful change.
3. Run the relevant tests. For the frontend:
   `node web/build.mjs` and `python3 -m unittest discover -s web/tests -v`.
4. Open a pull request and link the issue. Vercel's Git integration is configured
   to build branch previews and deploy `main` to production.
5. Review the preview and checks before merging. Keep the issue in **In review**
   until its acceptance checks pass.

GitHub repository access and Vercel deployment access are separate. If Vercel
blocks a collaborator's deployment, read the deployment check and resolve that
account/team permission; do not put credentials in Git or make the repo public
to work around it. Individual teammate preview access has not yet been tested.

## What gets deployed

`vercel.json` runs `node web/build.mjs` and serves `web/dist`.
The build clears that output folder, copies the explicit reviewed asset list in
[`web/build.mjs`](../web/build.mjs), and bundles the analysis and recording players. Public
assets include the saved evidence and TRACER pages, feature catalog, source list
and analysis form. They contain no Gemini key, patient records, raw private
traces or downloaded full source videos. YouTube-backed examples use the official
embed. The Pitt pages contain saved analyses, not the episode recordings.

On Library or TRACER, **Open your recording** reads a file directly in the
browser and compares its SHA-256 with the saved analysis source. It does not
upload to Vercel or Gemini. A different encoding requires explicit opt-in and
remains labeled **alignment unverified**. The analysis hash is not replaced by
the chosen file's hash. Playback selection is cleared on reload or episode change.

The deployment also includes `api/handler.py` and `api/upload-token.mjs`. Those
server-side functions validate session/job access, use private Blob storage and
submit background Gemini Interactions. The Gemini credential stays on the
server. The recorded workflow builds a whole-video index, then inspects selected
clips, frames and crops; it does not recreate the paper's minute-level TRACER run. See
[HOSTED_JOBS.md](HOSTED_JOBS.md) for configuration, retention and recovery.

The current workflow accepts sources up to 2 GiB and three hours; sources over
100 MiB require the local media worker. These are admission limits, not a promise
of exhaustive inspection or a completed run. The whole-video pass selects a
bounded set of clips for deeper analysis. [HOSTED_JOBS.md](HOSTED_JOBS.md) documents
the worker, concurrency, retained evidence and incomplete-run recovery.

## Moving to a teammate's Vercel team

The teammate must invite the signed-in deployer to their Vercel team. An email
address alone does not authorize deployment. Confirm the target appears in
`vercel teams ls` before changing project ownership or configuration.

Vercel supports project transfer when the deployer owns the source team and is
a member of the destination team. Review the destination, domains, environment
variables and billing before transferring. Blob storage has a separate transfer
process; moving the website does not upload recordings from a developer's disk.
See [Vercel's transfer documentation](https://vercel.com/docs/projects/transferring-projects).

Keep the current project running until the destination's build, model access,
private storage, worker and playback have each been verified. Never commit API
keys or full episode files to make them available on a new deployment.

Local manual deployment uses the same configuration:

```bash
npx vercel@65.2.0 deploy --prod --scope alis-projects-b102d2cc
```

`.vercelignore` excludes local data and development files from CLI uploads;
the build allowlist controls public output. `.vercel/` stays Git-ignored.
The installed older CLI could not deploy; version 65.2.0 completed the deployment.

The initial static deployment returned HTTP 200 for the production page and
`demo.json`, and 404 for `/.env`, `/data/local/`, `/README.md` and the test source.
The current [verification report](VERIFICATION_2026-10-25.md) covers the deployed
TRACER viewer and real hosted uploads. Implementation of the hosted path does
not close every acceptance criterion in [#7](https://github.com/Ali-Maq/argon-hospital/issues/7)
and [#8](https://github.com/Ali-Maq/argon-hospital/issues/8); use their checklists
for remaining shared-service work.


## New local uploads

The local app at `http://127.0.0.1:8098/live/` can analyze a new recording with
the server-side Gemini credential. See [LIVE_DEMO.md](LIVE_DEMO.md). It is not
the process hosted on Vercel. The separate hosted API described above uses
private storage and session-bound jobs. The local app remains single-user and
loopback-only, with its own 100 MiB / ten-minute bounds. Do not expose that
development server as the shared service.
