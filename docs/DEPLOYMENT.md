# Deployment and team workflow

The saved-result demo is live at **https://argon-hospital.vercel.app**.
Vercel project `argon-hospital` belongs to account `ali-maq`, under the
`alis-projects-b102d2cc` team. It is connected to `Ali-Maq/argon-hospital`.
The repository remains private; the production demo is publicly readable.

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
The build clears that output folder and copies exactly five reviewed files:
`index.html`, `styles.css`, `app.js`, `demo.json`, and `assets/mark.svg`.
This is a static replay of saved results. It has no Gemini key, patient records,
raw model traces, downloaded video, upload endpoint or live Python worker.
The source video uses its official YouTube embed.

Local manual deployment uses the same configuration:

```bash
npx vercel@65.2.0 deploy --prod --scope alis-projects-b102d2cc
```

`.vercelignore` excludes local data and development files from CLI uploads;
the build allowlist controls public output. `.vercel/` stays Git-ignored.
The installed older CLI could not deploy; version 65.2.0 completed the deployment.

The production page and `demo.json` returned HTTP 200 without authentication.
Checks for `/.env`, `/data/local/`, `/README.md` and the test source returned 404.
Timeline selection and workflow controls were tested on the deployed page.
Live model jobs are separate work in [#7](https://github.com/Ali-Maq/argon-hospital/issues/7)
and [#8](https://github.com/Ali-Maq/argon-hospital/issues/8).


## New local uploads

The local app at `http://127.0.0.1:8098/live/` can analyze a new recording with
the server-side Gemini credential. See [LIVE_DEMO.md](LIVE_DEMO.md). It is not
part of the static Vercel deployment. A public upload path still needs private
storage, a durable worker, authentication and per-user job access; its limits
must be set explicitly rather than proxying a large recording through a static
site or exposing the loopback development server.
