# Langfuse tracing — short design (2026-12-13)

## Why
The owner wants Langfuse: a step-by-step timeline of every agent run (model calls, tool calls, time,
tokens, cost) with scores, next to our own `/logs` page. Useful once real staff use the bot.

## Goals
- Every run (chat, scheduled report, eval) becomes one Langfuse trace: root span, one `generation` per
  model call (model, tokens, cost), one `tool` observation per tool call (name, time, ok/error, rows).
- Same id as our `/logs` ref, so a run is found in both places.
- 👍/👎 and our automatic check flags go to Langfuse as scores.
- Off unless keys are set in Render. No keys = app behaves exactly as today.

## Non-goals / anti-goals
- No company text leaves by default: question, answer, tool inputs/outputs and error text are NOT sent
  unless `LANGFUSE_SEND_TEXT=1`. Even then, phone numbers and emails are masked.
- The user's email is never sent; a short one-way hash is sent as the user id.
- Langfuse must never slow or break an answer: send in a background thread, swallow errors, short timeout.
- `/logs` stays; Langfuse is extra.

## Approaches considered
1. **Langfuse Python SDK** (OpenTelemetry based): extra dependencies, spans must be opened/closed live
   inside the streaming generator; harder to keep "never break an answer".
2. **Legacy ingestion API** (`/api/public/ingestion`): removed on Langfuse Cloud on 2026-11-16. Ruled out.
3. **Raw OTLP HTTP/JSON to `/api/public/otel/v1/traces`** (chosen): `Trace` already sees every event with
   timings; at `finish()` we build the spans with exact start/end times and post one JSON request with
   `requests` (already a dependency). Small, testable, no new packages.

## How (decided)
- Settings (Render env): `LANGFUSE_SECRET_KEY`, `LANGFUSE_PROJECT_ID` (Bearer + `langfuse-project-id`
  header, as Langfuse docs show) or `LANGFUSE_PUBLIC_KEY` (Basic public:secret, the classic form);
  `LANGFUSE_HOST` (default EU `https://cloud.langfuse.com`); `LANGFUSE_SEND_TEXT` (default off).
- Header `x-langfuse-ingestion-version: 4` so data shows in real time.
- Trace id = 32-hex derived from our run id (OTel needs 32 hex); scores use the same function.
- Cost: our INR cost converted to USD with `USD_INR`; INR also in metadata.
- Scores via `POST /api/public/scores` (JSON array): `thumbs` (1/-1) on feedback, `flags` count and one
  boolean per flag at finish. Feedback finds the run id from the `runs` table by message id.

## Left to the builder
- Exact masking regex; metadata keys; which tags (source, bot, models).
