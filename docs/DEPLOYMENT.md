# Deployment and team workflow

The shared workspace is live at **https://argon-hospital.vercel.app**.
`/tracer/` replays saved results; `/analyze/` runs a new whole-video analysis
after the user unlocks the team demo.
Vercel project `argon-hospital` belongs to account `ali-maq`, under the
`alis-projects-b102d2cc` team. It is connected to `Ali-Maq/argon-hospital`.
The repository remains private. Saved examples and documentation are publicly
readable; hosted jobs require team access and a session-bound job token.

The first Git-triggered production deployment was verified for commit `d8ffe84`: GitHub
reported **Vercel / success — Deployment has completed**. This verifies the
owner-to-main deployment path; each teammate's preview access remains to be checked.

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
[`web/build.mjs`](../web/build.mjs), and bundles the hosted upload client. Public
assets include the saved evidence and TRACER pages, feature catalog, source list
and analysis form. They contain no Gemini key, patient records, raw private
traces or downloaded source video. Saved source playback uses the official
YouTube embed.

The deployment also includes `api/handler.py` and `api/upload-token.mjs`. Those
server-side functions validate session/job access, use private Blob storage and
submit one background Gemini Interaction. The Gemini credential stays on the
server. New uploads do not build a TRACER timeline. See
[HOSTED_JOBS.md](HOSTED_JOBS.md) for configuration, retention and recovery.

The hosted form enforces 100 MiB and three hours; these are bounds, not validated
long-video capability. Production browser tests completed a six-second synthetic
recording and the complete 218.87-second fictional SNL source. Both recorded
model usage and accepted resource-deletion requests. The latter is not an
independent deletion guarantee. [Verification evidence](VERIFICATION_2026-10-25.md)
records the actual runs and remaining limits.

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
