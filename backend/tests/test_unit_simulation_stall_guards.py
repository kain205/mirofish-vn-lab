"""Regression tests for the round-zero stall investigation."""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

from app.services.simulation_runner import SimulationRunner as ParentRunner
from scripts.run_reddit_simulation import RedditSimulationRunner
from wonderwall.environment.env import WonderwallEnv
from wonderwall.social_agent.belief_state import extract_topics_from_requirement


def test_topic_extraction_uses_short_no_retry_client(monkeypatch):
    captured = {}

    class FakeClient:
        model = "fake-model"
        base_url = "https://openrouter.example/v1"

        def chat(self, **_kwargs):
            return '["battery cost", "battery reliability"]'

    def fake_factory(**kwargs):
        captured.update(kwargs)
        return FakeClient()

    monkeypatch.setattr(
        "app.utils.llm_client.create_llm_client",
        fake_factory,
    )

    topics = extract_topics_from_requirement(
        "Discuss battery cost and reliability.",
        request_timeout=7,
        max_retries=0,
    )

    assert topics == ["battery cost", "battery reliability"]
    assert captured == {"timeout": 7, "max_retries": 0}


def test_one_stuck_agent_times_out_without_blocking_peer(monkeypatch):
    monkeypatch.setenv("WONDERWALL_AGENT_TIMEOUT_SECONDS", "0.05")

    class FakeAgent:
        model_backend = None

        def __init__(self, agent_id, stuck=False):
            self.social_agent_id = agent_id
            self.stuck = stuck
            self.noop_count = 0

        async def perform_action_by_llm(self):
            if self.stuck:
                await asyncio.Event().wait()
            return {"success": True}

        async def perform_action_by_data(self, *_args, **_kwargs):
            self.noop_count += 1
            return {"success": True, "fallback": "timeout"}

    async def exercise():
        env = object.__new__(WonderwallEnv)
        env.llm_semaphore = asyncio.Semaphore(2)
        slow = FakeAgent(0, stuck=True)
        fast = FakeAgent(1)
        started = time.perf_counter()
        results = await asyncio.gather(
            env._perform_llm_action(slow),
            env._perform_llm_action(fast),
        )
        return slow, fast, results, time.perf_counter() - started

    slow, fast, results, elapsed = asyncio.run(exercise())

    assert isinstance(results[0], asyncio.TimeoutError)
    assert results[1] == {"success": True}
    assert slow.noop_count == 1
    assert fast.noop_count == 0
    assert elapsed < 0.5


def test_reddit_runner_progress_events_are_jsonl(tmp_path):
    runner = object.__new__(RedditSimulationRunner)
    runner.simulation_dir = str(tmp_path)

    runner._append_runner_event({
        "event_type": "round_end",
        "round": 1,
        "active_agents": 0,
    })
    runner._append_runner_event({
        "event_type": "simulation_end",
        "total_rounds": 1,
    })

    path = tmp_path / "reddit" / "actions.jsonl"
    events = [json.loads(line) for line in path.read_text().splitlines()]
    assert events == [
        {"event_type": "round_end", "round": 1, "active_agents": 0},
        {"event_type": "simulation_end", "total_rounds": 1},
    ]


def test_parent_monitor_resets_offset_after_fresh_log_truncation(tmp_path):
    path = tmp_path / "actions.jsonl"
    path.write_text(json.dumps({
        "event_type": "round_end",
        "round": 1,
        "simulated_hours": 1,
    }) + "\n")
    state = SimpleNamespace(
        simulation_id="sim_test",
        twitter_current_round=0,
        reddit_current_round=0,
        polymarket_current_round=0,
        twitter_simulated_hours=0,
        reddit_simulated_hours=0,
        polymarket_simulated_hours=0,
        current_round=0,
        simulated_hours=0,
    )

    new_position = ParentRunner._read_action_log(
        str(path),
        position=10_000,
        state=state,
        platform="reddit",
    )

    assert new_position == path.stat().st_size
    assert state.current_round == 1
    assert state.reddit_current_round == 1
