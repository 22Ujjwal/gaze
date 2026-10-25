# Public site

`node web/build.mjs` copies an explicit asset list into `web/dist`. Vercel serves
that static output plus the existing authenticated upload/job API. Never copy
`data/local`, credentials, original videos or provider traces into the build.

- `/`: two source recordings and a direct path into each timeline.
- `/cases/`: reuses the documentary event renderer, then shows reviewed clip,
  frame and crop inspection exports. Original YouTube/Wistia embeds supply playback.
- `/benchmark/`: actual saved paired answers and usage; original paper results
  are separate context. JSON records provide exact prompts and observable tool I/O.
- `/analyze/`: fresh single-pass upload/question jobs. This does not execute the
  local recursive benchmark; see [HOSTED_JOBS](../docs/HOSTED_JOBS.md).

The earlier `/tracer/` and `/documentary/` viewers remain available. The current
The legacy TRACER recording is the fictional MAHAspital–SNL sketch; no downloaded show video is published.
Public case assets are explicit reviewed outputs, not runtime mock data.

Ujjwal retains frontend ownership (#3,#4,#8). This user-requested integration
needs teammate review; it does not reassign those tickets.
