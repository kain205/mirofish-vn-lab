# CAMEL / Wonderwall round-zero investigation

Investigation date: 2026-07-20 (Asia/Bangkok)

## Conclusion

The observed 15-minute “stall” was not a blocked CAMEL model request. No CAMEL agent decision was invoked in that run.

The two-round smoke test represented simulated hours 00:00 and 01:00. Its generated profiles were active only during these windows:

| Agent | Active hours |
|---|---|
| 0 | 09:00–23:00 |
| 1 | 09:00–17:00 |
| 2 | 18:00–23:00 |

`RedditSimulationRunner._get_active_agents_for_round()` therefore returned an empty list for both rounds. The round loop immediately skipped both rounds and completed in 0.0 seconds. It then intentionally entered IPC command-waiting mode so the environment remained available for interviews.

The parent `SimulationRunner` treated the still-live subprocess as a running simulation. The Reddit script emitted neither `round_end` nor `simulation_end` events, so the parent had no evidence that the loop had finished and continued reporting `running`, round `0`.

The exact long-lived await was the post-simulation IPC loop:

```python
await asyncio.wait_for(_shutdown_event.wait(), timeout=0.5)
```

This call repeats by design while waiting for interview or close commands. It was not a deadlock; completion state was missing between the simulation subprocess and its parent monitor.

The original stopped process log proves this sequence:

```text
Starting simulation loop...

Simulation loop completed!
  - Total elapsed: 0.0s
...
Entering command waiting mode - environment stays running
```

Evidence is retained in `backend/uploads/simulations/sim_4213d6669c44/simulation.log`.

## Execution path traced

The complete Reddit path from API start through persistence is:

1. `POST /api/simulation/start` in `backend/app/api/simulation.py` validates the simulation and calls `SimulationRunner.start_simulation()`.
2. `backend/app/services/simulation_runner.py` loads `simulation_config.json`, initializes `run_state.json`, and launches `backend/scripts/run_reddit_simulation.py` as a subprocess.
3. `RedditSimulationRunner.run()` creates the configured CAMEL model backend, loads personas into `SocialAgent` instances, creates a `WonderwallEnv`, resets the platform, initializes beliefs, and publishes initial posts.
4. For each round, `_get_active_agents_for_round()` filters profiles by simulated hour and probability. An empty result previously executed `continue` without emitting progress.
5. For active agents, `WonderwallEnv.step()` refreshes recommendations and concurrently calls `_perform_llm_action()` under its semaphore.
6. `SocialAgent.perform_action_by_llm()` awaits the environment prompt and calls CAMEL `ChatAgent.astep()`.
7. CAMEL gathers memory/context and calls the overridden `SocialAgent._aget_model_response()`.
8. The CAMEL OpenAI backend calls the OpenRouter-compatible `AsyncOpenAI.chat.completions.create()` client.
9. CAMEL parses the `ChatCompletion`, repairs recoverable malformed tool arguments, and executes tool requests through `_aexecute_tool()`; at most three ReAct iterations are allowed.
10. A Wonderwall `FunctionTool` invokes the async `SocialAction` method. It writes a message to `Channel.receive_queue` and waits for its matching response.
11. `Platform.running()` consumes the message, invokes the platform handler, writes the SQLite mutation, and returns the result through `Channel.send_dict`.
12. `PlatformUtils._record_trace()` persists the action to the SQLite `trace` table.
13. The tool result returns to CAMEL, then to the agent, `gather()`, the environment step, and the round loop.
14. The runner performs belief analysis and now emits `round_end`; after the loop it emits `simulation_end` before optionally entering IPC waiting mode.
15. The parent monitor reads `reddit/actions.jsonl`, advances `current_round`, and marks the simulation completed even though the interview environment remains alive.

## Layer isolation results

All tests used the existing OpenRouter configuration and the configured Wonderwall model `deepseek/deepseek-v4-flash:nitro`. No API key, authorization header, or full prompt was logged.

| Layer | Result | Timing |
|---|---|---:|
| Direct OpenRouter async request with required tool call | One valid tool call | 2,847.8 ms |
| CAMEL model backend `arun()` without Wonderwall | Raw `ChatCompletion`, one valid tool call | 1,662.9 ms |
| One real-profile CAMEL agent + Wonderwall step (pre-fix isolation) | Valid `search_posts` action | 8.542 s |
| Three minimal agents concurrently | All three decisions and persistence completed | 9.297 s |
| Three real profiles concurrently | All three decisions and persistence completed | 15.487 s |
| Deliberately stuck agent beside healthy peer | Stuck task cancelled and fallback no-op recorded; peer completed | 150.7 ms with a 150 ms test timeout |

These results rule out basic OpenRouter tool-schema incompatibility, nested event loops, semaphore deadlock, queue deadlock, response parsing wait, and platform persistence as the cause of the original run.

## Structured timing instrumentation

Set the following only while diagnosing:

```bash
MIROSHARK_TIMING_ENABLED=true
```

Events are appended to `<simulation_dir>/timing.jsonl`. Every event is a JSON object containing only safe metadata such as:

- stage and timestamp;
- simulation/round and agent ID;
- provider/model name;
- start/finish elapsed time;
- configured timeout and retry limit;
- response or exception type;
- tool name, but never its arguments.

API keys, authorization headers, complete personas, complete environment prompts, and tool arguments are excluded. Full profile printing was removed, and the existing agent observation log now records only prompt character count.

Instrumented stages include:

- runner graph creation, reset, belief initialization, initial actions, every round step, completion, IPC wait, and close;
- recommendation refresh and environment gather;
- each agent decision;
- environment prompt generation;
- CAMEL agent step and model request;
- response parsing and every CAMEL tool execution;
- platform action handler and SQLite trace persistence.

Timing is disabled by default.

## Reproduction matrix after the fix

The matrix used Reddit only, real generated profiles, OpenRouter only, graph-memory updates disabled, no report, no Polymarket, all test agents explicitly active at hours 00:00–01:00, and a 45-second per-agent diagnostic timeout.

### One agent × one round

- Simulation loop: 10,737.6 ms
- Agent decision: 10,736.0 ms
- CAMEL agent step: 10,533.4 ms
- Three CAMEL model calls: 2,167.6 / 4,173.5 / 3,665.9 ms
- Tool calls: 100.8–101.1 ms
- SQLite persistence: 0.1–0.2 ms
- Result: one `round_end`, one `simulation_end`, 8 trace records, exit code 0

### Three agents × one round

- Simulation loop: 12,947.7 ms
- Agent decisions: 8,093.0 / 12,388.1 / 12,944.4 ms
- Nine CAMEL model calls: 1,227.8–6,292.7 ms
- Tool calls: 100.6–101.4 ms
- Platform handlers: 0.0–0.5 ms
- SQLite persistence: 0.0–0.2 ms
- Result: one `round_end`, one `simulation_end`, 26 trace records, exit code 0

### Three agents × two rounds

- Simulation loop: 27,023.8 ms
- Round steps: 10,646.7 / 16,375.1 ms
- Six agent decisions: 8,056.3–16,374.0 ms
- Eighteen CAMEL model calls: 1,655.5–9,349.3 ms
- Tool calls: 100.6–101.9 ms
- Platform handlers: 0.0–0.7 ms
- SQLite persistence: 0.0–0.3 ms
- Result: two `round_end` events, one `simulation_end`, 39 trace records, exit code 0

No timing sample approached the 45-second agent bound.

## Original API-path verification after the fix

The original simulation `sim_4213d6669c44` was restarted through `POST /api/simulation/start` with its original inactive-at-midnight scheduling and a two-round cap.

It emitted:

```json
{"event_type":"round_end","round":1,"simulated_hours":1.0,"total_actions":5,"active_agents":0}
{"event_type":"round_end","round":2,"simulated_hours":2.0,"total_actions":5,"active_agents":0}
{"event_type":"simulation_end","total_rounds":2,"total_actions":5,"elapsed_seconds":0.001}
```

The API immediately reported `completed`, current round `2/2`, `reddit_completed=true`, while the subprocess correctly remained alive for IPC interviews. `POST /api/simulation/close-env` then shut it down cleanly.

## Fixes applied

### Completion/progress fix—the root-cause fix

`run_reddit_simulation.py` now writes `reddit/actions.jsonl` progress events:

- every round emits `round_end`, including a round with zero active agents;
- the loop emits `simulation_end` before entering interview command-waiting mode.

This separates “simulation completed” from “environment remains alive for interviews” without changing the architecture.

### Per-agent bounded cancellation

Each Wonderwall agent decision is bounded by `WONDERWALL_AGENT_TIMEOUT_SECONDS` (default 60 seconds). On timeout:

1. the stuck coroutine is cancelled;
2. a structured timeout event is emitted;
3. a real Wonderwall `do_nothing` fallback is persisted;
4. other agents and the round continue.

This is explicitly logged as a timeout fallback, not presented as a model-selected action.

`asyncio.gather(..., return_exceptions=True)` prevents one failed task from holding or aborting all peers, and logs the exception count.

### Synchronous belief-topic guard

This was not the cause of the recorded stall, but the investigation found a real event-loop hazard immediately before the round loop: belief-topic extraction used the synchronous default LLM client with a 300-second request timeout and SDK retries.

It now runs through `asyncio.to_thread()` with a 20-second request timeout, zero SDK retries, a 22-second outer bound, and deterministic keyword fallback. Thus an unrelated topic request cannot freeze the asyncio loop.

### Logging privacy

- Removed full profile printing during agent construction.
- Replaced full environment-prompt logs with prompt character counts.
- Timing logs contain no prompt bodies, tool arguments, credentials, or request headers.

## Failure modes investigated

| Suspected failure | Finding |
|---|---|
| Synchronous work blocking asyncio | A pre-round synchronous topic request was a genuine risk and is now off-loop/bounded, but it completed in the original run |
| Nested event-loop calls | None on the Reddit path |
| Semaphore/lock/queue deadlock | Not reproduced; 1- and 3-agent layers completed |
| CAMEL retry loop | No retry loop caused the original run; model timings completed normally in isolated/matrix tests |
| Malformed tool response | Existing repair path remained effective; no parse errors in the matrix |
| `gather()` waiting forever for one agent | Previously possible; now bounded per agent and exception-isolated |
| OpenRouter/CAMEL tool incompatibility | Ruled out by direct, backend, single-agent, and concurrent tests |
| Parser waiting for a missing field | Not observed; parsing completed synchronously after each response |
| Missing timeouts | Environment-level per-agent bound added; belief-topic client reduced from 300 seconds/retries to 20 seconds/no retries |
| Action waiting for missing platform state | Not reproduced; tool round-trip was about 101 ms |
| Swallowed background exception | Timing/error events and gather exception counts now surface failures |
| Process alive after simulation loop | This was the actual status bug: intentional IPC waiting was conflated with simulation execution |

## Tests

Focused regression tests:

```bash
cd backend
uv run pytest -q \
  tests/test_unit_simulation_stall_guards.py \
  tests/test_smoke_camel_agent.py
```

Result: 6 focused tests passed. The complete backend suite also passed: 1,439 passed, 17 skipped.

The new tests cover bounded/no-retry topic extraction, cancellation of one stuck agent without blocking a healthy peer, timeout fallback no-op behavior, JSONL progress event generation, and monitor recovery when a fresh run truncates an old progress log.

## CAMEL replacement decision

A replacement decision layer is not justified. CAMEL completed all isolated requests and the full 1×1, 3×1, and 3×2 matrix with the existing OpenRouter model. The original symptom was scheduling plus missing progress signaling, not CAMEL incompatibility.
