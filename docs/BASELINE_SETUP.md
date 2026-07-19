# Baseline setup

Baseline date: 2026-07-19 (Asia/Bangkok)

This document records the cloud-API baseline for this checkout. It intentionally keeps the original MiroShark architecture and UI. Neo4j runs in Docker; the backend and frontend run through the repository launcher; LLM and embedding calls use the repository's OpenRouter preset. Ollama is not part of this baseline.

## Repository and documentation audit

The checkout does not contain a root `README.md`. The available installation source is `docs/INSTALL.md`; configuration is described in `.env.example`, `docs/CONFIGURATION.md`, and `docs/MODELS.md`. Runtime behavior was also checked against `miroshark`, `package.json`, `backend/pyproject.toml`, and `docker-compose.yml`.

Configured remotes:

```text
origin   https://github.com/kain205/mirofish-vn-lab.git
upstream https://github.com/aaronjmars/MiroShark.git
```

Commands used to inspect and set them:

```bash
git remote -v
git remote set-url upstream https://github.com/aaronjmars/MiroShark.git
git remote -v
```

## Requirements and tested versions

`backend/pyproject.toml` requires Python 3.11 or newer. `docs/INSTALL.md` says Node.js 18 or newer, while the checked-out root `package.json` is stricter and requires Node.js 22 or newer; use Node.js 22+ for this checkout. The launcher requires `uv`, `npm`, and either Neo4j or Docker. Docker Compose is needed for the Docker Neo4j path. The Compose definition pins Neo4j 5.26 Community.

| Tool | Repository requirement | Version tested | Result |
|---|---:|---:|---|
| Python | 3.11+ | 3.14.4 | Pass |
| Node.js | 22+ (`package.json`) | 24.16.0 | Pass |
| npm | required; no exact pin | 11.13.0 | Pass |
| uv | required; no exact pin | 0.11.21 | Pass |
| Docker Engine/CLI | required for this Neo4j path | 29.1.3 | Pass |
| Docker Compose | required for this Neo4j path | 2.40.3-desktop.1 | Pass |
| Neo4j | 5.26+ in install docs; Compose pins 5.26 Community | image `neo4j:5.26-community`, runtime 5.26.28 | Pass |

Version commands:

```bash
python3 --version
node --version
npm --version
uv --version
docker --version
docker compose version
docker inspect miroshark-neo4j --format '{{.Config.Image}} {{.State.Health.Status}}'
docker logs miroshark-neo4j 2>&1 | grep -m1 'Neo4j version'
```

## Environment configuration

The active file is:

```text
/home/thanh1402/Projects/mirofish-vn-lab/.env
```

Create it only when it does not already exist. Never replace an existing file because it may contain secrets:

```bash
test -f .env || cp .env.example .env
```

The OpenRouter key is required on these five blank assignments in `.env` (current line numbers shown):

```text
16  LLM_API_KEY=
24  SMART_API_KEY=
30  NER_API_KEY=
51  OPENAI_API_KEY=
61  EMBEDDING_API_KEY=
```

Use the same user-supplied OpenRouter key in all five locations. Do not put a key in documentation, terminal output, commits, or `.env.example`. The key values were checked only as configured/missing booleans. At baseline completion, none of the required values below were missing.

Required cloud-baseline variables, with no secret values:

| Variable | Purpose |
|---|---|
| `LLM_API_KEY` | Default OpenRouter model |
| `SMART_API_KEY` | Ontology, graph reasoning, and reports |
| `NER_API_KEY` | Entity and relationship extraction |
| `OPENAI_API_KEY` | CAMEL/Wonderwall OpenAI-compatible client |
| `EMBEDDING_API_KEY` | OpenRouter embeddings |
| `NEO4J_URI` | Neo4j Bolt URI |
| `NEO4J_USER` | Neo4j user |
| `NEO4J_PASSWORD` | Neo4j password and Docker initialization value |

The unchanged active cloud preset uses OpenRouter endpoints with Mercury 2 for the default slot, Gemini 3 Flash Preview for Smart/NER, DeepSeek V4 Flash Nitro for Wonderwall, and `openai/text-embedding-3-large` at 768 dimensions for embeddings.

An environment-template bug was found during the first ontology request: inline Unicode arrow comments after blank key assignments were parsed by `python-dotenv` as literal key values. The comments in `.env.example` were moved to their own lines, leaving each default assignment truly blank. The same safe formatting correction was applied to the ignored `.env` without replacing any user-supplied value.

## Exact clean-start procedure

From the repository root:

```bash
git remote set-url upstream https://github.com/aaronjmars/MiroShark.git
test -f .env || cp .env.example .env
# Open .env and populate the five API-key assignments listed above.
chmod +x miroshark
./miroshark
```

The launcher installs dependencies when needed, starts only the `neo4j` Compose service when no native Neo4j is available, starts Flask on port 5001, and starts Vite on port 3000. Do not run an unqualified `docker compose up` for this cloud baseline because the default Compose file also defines Ollama and the full application image.

Useful lifecycle commands:

```bash
./miroshark status
./miroshark stop
./miroshark
```

If Neo4j must be started independently, use only its service:

```bash
docker compose up -d neo4j
docker inspect miroshark-neo4j --format '{{.State.Health.Status}}'
```

Docker Desktop under WSL exposes forwarded ports that may not appear in `lsof`. The launcher received a minimal `/dev/tcp/127.0.0.1/<port>` fallback so it recognizes reachable ports 3000, 5001, and 7687 instead of starting duplicate processes.

## Health verification

Commands used:

```bash
./miroshark status
curl --fail --silent --show-error http://127.0.0.1:5001/health
curl --fail --silent --show-error --output /dev/null \
  --write-out '%{http_code}\n' http://127.0.0.1:3000/
docker inspect miroshark-neo4j --format '{{.State.Health.Status}}'
```

The Neo4j Bolt query was verified without printing credentials:

```bash
cd backend
uv run python - <<'PY'
import os
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv('../.env')
with GraphDatabase.driver(
    os.environ['NEO4J_URI'],
    auth=(os.environ['NEO4J_USER'], os.environ['NEO4J_PASSWORD']),
) as driver:
    print(driver.verify_connectivity() is None)
    print(driver.execute_query('RETURN 1 AS value').records[0]['value'])
PY
```

Observed results: Neo4j `healthy`, Bolt query returned `1`, backend health returned HTTP 200, and frontend returned HTTP 200.

## Minimal end-to-end smoke test

Input document (193 characters):

```text
Alice leads Acme Labs. Bob is an independent analyst who reviews Acme Labs. Alice believes the new battery will succeed; Bob is cautious about cost and reliability.
```

Simulation requirement:

```text
A brief public discussion about whether Acme Labs' new battery succeeds.
```

The smoke test used one project, Reddit only, three generated agents, graph-memory updates disabled, cross-platform behavior disabled, and a hard limit of two rounds.

| Stage | Identifier/result | Status |
|---|---|---|
| Create project and upload tiny text | `proj_3389d1dbd3a0` | Succeeded |
| Generate ontology | 10 entity types, 8 edge types | Succeeded |
| Build knowledge graph | graph `e4f10aba-199f-4b46-819b-8933ded4a69c`; 3 nodes, 3 edges, 1 chunk | Succeeded |
| Generate agent profiles | 3 profiles | Succeeded |
| Prepare simulation | `sim_4213d6669c44`; Reddit only | Succeeded after config retry described below |
| Run simulation | Initial run appeared stuck at round 0; root cause was later identified and fixed | Succeeded after progress fix; active 3-agent × 2-round matrix completed in 27.024 s |
| Confirm action logs | SQLite trace and `log/social.agent.log`: 3 sign-ups and 3 initial posts | Succeeded at the raw log/database layer; public actions API returned 0 because no round completed |
| Generate report | `report_0b430d5ae42c`; completed, 17,723 Markdown characters / 143 lines | Succeeded from the partial run |

Profile preparation downloaded the configured `BAAI/bge-reranker-v2-m3` model to the local Hugging Face cache once (approximately 2.27 GB). Subsequent runs reuse that cache.

The first configuration-generation response for event settings was valid JSON but had the wrong top-level shape (a list instead of an object). `SimulationConfigGenerator` now treats a non-object JSON response as a retryable provider response. A focused fake-client check confirmed that a list response is retried and the following object response is accepted. The existing config-only retry endpoint then completed without regenerating the profiles.

The initial simulation appeared to remain at round 0 for more than 15 minutes and was stopped cleanly. Follow-up investigation showed that it was not blocked in CAMEL: both truncated rounds represented 00:00–01:00, while every generated agent was inactive during those hours. The loop finished in 0.0 seconds and intentionally entered interview command-waiting mode, but the Reddit runner had emitted no progress/completion events, so the parent continued reporting `running` at round 0.

A separate bounded concurrency probe sent three tiny required-tool calls to the exact configured Wonderwall/OpenRouter model. All three returned valid tool calls in 3.7-4.6 seconds. Subsequent layer tests and active-agent matrices confirmed CAMEL/Wonderwall compatibility. See `docs/CAMEL_STALL_INVESTIGATION.md` for the complete trace and timings.

Report generation was then invoked against the preserved partial run. It completed successfully with report ID `report_0b430d5ae42c`. The generated report is longer than the requested “short” characterization (17,723 Markdown characters across 143 lines); the baseline endpoint does not expose a short-length control.

## Build and automated checks

```bash
npm run build
cd backend
uv run pytest -q
```

Results:

- Frontend production build: passed (732 modules transformed).
- Backend suite after the stall fix: 1,439 passed, 17 skipped, 809 warnings in 12.85 seconds.
- Skips were the repository's opt-in integration tests. Warnings were deprecations plus the expected mocked webhook thread exception from `test_unit_webhook.py`.

## Ollama correction performed during setup

An Ollama pull/container was started before the cloud-only direction was confirmed. Only the setup-specific Ollama resources were removed; Neo4j was not stopped, removed, or modified.

Commands used:

```bash
docker rm --force miroshark-ollama
docker image rm ollama/ollama:latest
docker volume rm mirofish-vn-lab_ollama_data
docker inspect miroshark-neo4j --format '{{.State.Health.Status}}'
```

Verified afterward: no Ollama container, image, or MiroShark-specific Ollama volume remained, and `miroshark-neo4j` stayed healthy. No Docker Compose definition was edited.

## Errors and minimal fixes

| Error | Cause | Minimal fix |
|---|---|---|
| Launcher did not recognize Docker Desktop/WSL forwarded ports | `lsof` could not see the listeners even though TCP connections succeeded | Added a TCP-connect fallback to `check_port` in `miroshark` |
| Ontology request failed with an ASCII header-encoding error containing an arrow character | Inline comments on blank key assignments became literal values in `python-dotenv` | Put comments on preceding lines in `.env.example` and the ignored `.env` |
| Event configuration crashed on `.get` against a list | Cloud model returned valid JSON with an unexpected top-level shape | Retry non-dictionary JSON in `simulation_config_generator.py` |
| Two-round run appeared stuck at round 0 | Both simulated hours had zero eligible agents; the loop completed and entered IPC waiting, but Reddit emitted no `round_end`/`simulation_end` | Emit progress for empty and active rounds and completion before IPC waiting |
| One future agent request could hold `gather()` | Agent decisions previously had no environment-level deadline | Added per-agent bounded cancellation, explicit timeout no-op fallback, and exception-isolated gather |
| Synchronous belief-topic request could block asyncio | Default sync LLM client used a 300-second timeout plus retries inside the async runner | Run it off-loop with a 20-second/no-retry request bound and deterministic fallback |

No broad dependency upgrades, refactors, UI changes, localization, architecture changes, or Docker Compose edits were made.

## Current baseline status

- Installation and dependency resolution: succeeded.
- Neo4j: running and healthy in Docker.
- Backend: running on port 5001 and healthy.
- Frontend: running on port 3000 and returns HTTP 200.
- Action-log persistence: succeeded. Reddit now also emits parent-consumable round/completion JSONL events.
- Report generation: succeeded from the partial run (`report_0b430d5ae42c`).
- Complete pipeline: succeeded after the progress fix. A forced-active 3-agent × 2-round matrix completed in 27.024 seconds; the original inactive-at-midnight configuration now correctly reports completed 2/2 while preserving the interview environment.
- Missing required environment values: none.
