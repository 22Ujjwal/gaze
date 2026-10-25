# Argon Hospital

A hackathon project for asking questions about hospital video and inspecting the
evidence behind each answer, using Gemini Argon.

The current milestone extends [TRACER](https://github.com/zanedurante/tracer-harness):
video becomes a timestamped activity timeline and reports, then an agent uses
tools to retrieve relevant evidence. EHR records are an additional source only
when they actually belong to the case.

See the [feature specification](docs/FEATURE_SPEC.md) for the existing capabilities,
video data flow, storage limitations, and the next implementation steps.

## Current status

TRACER is installed in a separate local checkout. Its nine offline tests and demo
passed. `gemini-4-argon` also passed a synthetic timeline-tool test and answered a
question in its viewer. Inline-video and Files API transport also passed a
four-second nonclinical generated-video test with Argon. A full new-scene
perception-to-answer run has not been tested yet.

This repository contains the project specification and configuration example.
TRACER's implementation is not vendored here, and there is no public deployment.

Initial development will use synthetic cases. This is a research prototype, not
Microsoft's unreleased MAI-DxO implementation or a validated clinical system.

## Configuration

`.env.example` lists the planned Gemini settings without credentials. Copy it to
`.env` for local development and supply your own API key. `.env` is ignored by Git.
There is no application command to run yet.

Patient records, private traces, credentials, and local run outputs do not belong
in this repository. Use fictional fixtures for shared examples and tests.

## First milestone

Run a short video scene without adding fabricated EHR records. Show timestamped
observations, evidence-backed answers, every model call, and upload/usage records.
Evaluate against questions and reference timestamps fixed before the run.

SDBench/Harbor diagnosis evaluation remains a separate future workstream. TRACER
does not implement SDBench's diagnosis–gatekeeper–judge loop.

## Frameworks we intend to reuse

- [TRACER](https://github.com/zanedurante/tracer-harness)
- [Microsoft SDBench](https://github.com/microsoft/sdbench)
- [Harbor](https://github.com/laude-institute/harbor)
- [Langfuse](https://github.com/langfuse/langfuse)
- [Gemini API](https://ai.google.dev/gemini-api/docs)
