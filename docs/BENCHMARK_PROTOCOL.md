# Compare answers on the same recorded evidence

The current exploratory pilot asks three visible-event questions about a jockey
case in the Emergency documentary. It uses 411 seconds of original footage,
assembled from 288–588, 588–632 and 2398–2465 seconds. A full gastrectomy recording
has a separate exploratory timeline; it is not yet a scored surgical study.

## Three executed approaches, one external reference row

| Approach | What answers the question |
|---|---|
| A: direct Argon | Complete 411-second montage + frozen question/options; native agentic video processing |
| B: Argon + TRACER | Same coverage → minute perception, 15-label index, report → released `reports_video` question loop |
| C: B + recursive evidence | B plus one `get_case_inspection` tool exposing frozen, question-blind clip observations and independent frame/crop checks |
| Original paper | Published external results only. Different data/backbones; never included in our paired ranking |

All model calls request `gemini-4-argon`. This is a mutable alias, not a dated
immutable snapshot. A uses medium thinking and an 8,192 output-token cap; B/C use
upstream defaults and 25 turns. B/C minute clips are transcoded at 540px, and their
raw-video tool requests 5 FPS. A uses provider-controlled navigation. This is a
pipeline comparison, not an equal-compute or identical-encoding experiment.

## Freeze before answering

The inference manifest contains source path/hash/duration/URL, completed TRACER
store fingerprint, question/options and a hash of a separate reference file.
Reference letters remain outside inference. Scoring rejects a changed key.
Each question receives fresh reasoning context and the same option order.

The jockey references were prepared from source frames by an AI assistant that
had not seen the recursive outputs. They concern a visible abdominal probe,
bed transfer and hospital→garden→sofa screen sequence. They are not clinician
annotations, independent human validation or medical ground truth. Selection
came from an existing model-generated case index. This is a small exploratory
comprehension check; it cannot show general clinical superiority.

C's extra evidence is prepared before answering without questions/options or
reference feedback. The model chooses whether to call its new tool. An absent
call is reported as absent, not described as an executed recursive lookup.
No prompt or answer is revised after scoring to improve the result.

## Released code and declared changes

Pinned TRACER: `e19c9a2cb937e18c3822153c8ebf364d5471142d`.
The sibling checkout remains clean. We reuse its agent loop, system/perception
prompts, tools, report template and deterministic MCQ scorer. Declared adapters:

- Report context identifies edited/public footage and absent EHR.
- Two report-discovery handlers use exact manifest bounds, preserving upstream
  declarations and saved report content.
- C adds one read-only tool; it does not replace B's tools or instructions.

The upstream 15 labels represent ICU activity, not surgical phases, staffing
counts or diagnoses. Unknown perception labels become zero in the released
binary timeline; raw perception JSON retains the distinction. ICU prompt
assumptions remain a known mismatch for these videos.

## Run and preserve

Prepare the entire source explicitly; `prepare_video.py` defaults to only three
minutes. Complete `run_video.py` indexing before freezing the store fingerprint.
A/B remain available through `benchmark_video.py`. For three approaches:

```bash
python -m scripts.benchmark_case \
  --manifest data/local/study/manifest.json \
  --inspection data/local/inspection/case-analysis.json \
  --composition data/local/study/composition.json \
  --out data/local/comparison-01
python -m scripts.benchmark_video score \
  --run data/local/comparison-01 \
  --references data/local/study/references.json \
  --out data/local/score-01.json
```

Use a fresh process and output directory. Source hashes, complete coverage,
audio parity and the clean pinned checkout are checked before model calls.
Attempts are never overwritten or automatically resumed. The composition map
records the actual extraction/encoding operation; it is not an independent
pixel-equivalence proof.

## Report what was measured

- **Answer:** released deterministic extraction. Attempted failures or malformed
  answers count wrong; unattempted/incomplete plans have no aggregate score.
- **Evidence:** display actual answer text, tool I/O and source references.
  Correct letters do not validate rationales or timestamps. No automatic
  clinical/evidence correctness grade is claimed.
- **Usage:** separate answering, TRACER indexing, C preparation and shared
  whole-documentary selection. Allocate selection equally for this pilot;
  retain prior attempts separately. Unknown provider counters stay unknown.
- **Time:** label question wall time separately from source acquisition,
  indexing and recursive preparation. SDK-internal retries may not be visible.
- **Cost:** tokens are not invoice dollars. No verified dollar price is assumed.

The public site reads explicit reviewed exports of completed results. A schema
validator checks format and bounds, not truth. Source seconds measure edited
playback, not care duration or staff productivity. Fixed option order, three
questions and one case preclude a general accuracy claim.

## Paper context

[TRACER Table 1](https://arxiv.org/html/2610.21266v1) reports 61.0% versus 49.3%
with the same Gemini 3.1 Flash Lite backbone. Its best 76.9% uses Gemini 3.5 Flash.
TRAJECTORY-144 contains 144 questions over two ICU stays, 264 hours of video plus
EHR, averaged over five answer placements. Those raw inputs are not released.
Our edited public video, absent EHR, model and evaluation differ. We have not
reproduced the paper or demonstrated that an approach defeats it.
