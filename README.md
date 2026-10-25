# Argon Hospital

A hackathon project exploring diagnostic investigation with Gemini Argon.

We are building a workflow where a diagnostic agent requests evidence, a gatekeeper
returns permitted findings, and an independent judge evaluates the final answer
against a reference fixed before the run.

The planned integration reuses SDBench's released baseline and Harbor's execution
tools, with Langfuse for inspecting agent calls and evidence flow.

## Current status

Gemini Argon API access has passed a local connection test using `gemini-4-argon`.
This repository is the project starting point; it does not contain the diagnostic
workflow or Harbor integration yet.

Initial development will use synthetic cases. This is a research prototype, not
Microsoft's unreleased MAI-DxO implementation or a validated clinical system.

## Configuration

`.env.example` lists the planned Gemini settings without credentials. Copy it to
`.env` for local development and supply your own API key. `.env` is ignored by Git.
There is no application command to run yet.

Patient records, private traces, credentials, and local run outputs do not belong
in this repository. Use fictional fixtures for shared examples and tests.

## First milestone

Run a synthetic case through the diagnostic agent, gatekeeper, and judge; preserve
the evidence returned, final diagnosis, evaluation, and provider-reported API usage.

## Frameworks we intend to reuse

- [Microsoft SDBench](https://github.com/microsoft/sdbench)
- [Harbor](https://github.com/laude-institute/harbor)
- [Langfuse](https://github.com/langfuse/langfuse)
- [Gemini API](https://ai.google.dev/gemini-api/docs)
