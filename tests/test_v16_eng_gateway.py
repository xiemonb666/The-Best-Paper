"""No account or network access. Exercise the real SQLite project ledger."""

import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import BaseModel

from paperstudio.providers import (
    Budget, BudgetExceeded, ConsentRequired, OpenAICompatProvider, ProviderError, ProviderGateway, Reply,
)
from paperstudio.providers import codex, gateway


class Reading(BaseModel):
    pages: int


REQUEST = {"task": "read", "prompt": "An unpublished example.", "schema": Reading}
ANSWER = '{"pages":7}'


def _api(**kwargs):
    return OpenAICompatProvider("reader", input_usd_per_million=2, output_usd_per_million=5, **kwargs)


def _totals(ledger):
    with ledger._db() as db:
        return db.execute("SELECT requests, tokens, cost, unpriced_api FROM usage_totals").fetchone()


def test_no_default_request_or_output_ceiling(tmp_path, monkeypatch):
    assert Budget().max_requests is None
    provider = _api()
    assert provider.max_output_tokens is None
    for invalid in (False, 0, -3, 1.1):
        with pytest.raises(ValueError):
            replace(provider, max_output_tokens=invalid)
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    dispatch = AsyncMock(return_value=Reply(ANSWER, 11, 20_000))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", dispatch)
    for index in range(34):
        ledger.run(provider, **REQUEST, evaluation_run_id=str(index))
    assert dispatch.await_count == 34
    assert _totals(ledger)[:2] == (34, 34 * 20_011)


def _response(inputs=12, outputs=5):
    return httpx.Response(200, json={
        "choices": [{"finish_reason": "stop", "message": {"content": ANSWER}}],
        "usage": {"prompt_tokens": inputs, "completion_tokens": outputs},
    })


@pytest.mark.parametrize("token_room, dollar_room, configured, expected", [
    (None, None, None, None),
    (71, None, None, 71),
    (None, 18_765, None, 18_765),
    (220, 123, None, 123),
    (123, 220, None, 123),
    (500, 300, 37, 37),
    (61, 700, 1000, 61),
])
def test_budget_caps_only_this_wire_request(tmp_path, monkeypatch, token_room, dollar_room, configured, expected):
    provider = _api(api_key="fake", max_output_tokens=configured)
    inputs = ProviderGateway.estimate(provider, REQUEST["prompt"], Reading).input_tokens
    budget = Budget(
        max_requests=1,
        max_tokens=None if token_room is None else inputs + token_room,
        max_cost_usd=None if dollar_room is None else (2 * inputs + 5 * dollar_room + 0.25) / 1e6,
    )
    ledger = ProviderGateway(tmp_path, budget=budget)
    ledger.set_consent(provider, True)
    bodies = []

    async def send(client, request, **kwargs):
        bodies.append(json.loads(request.content))
        return _response()

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    assert ledger.run(provider, **REQUEST) == Reading(pages=7)
    assert provider.max_output_tokens == configured
    assert len(bodies) == 1
    assert bodies[0].get("max_completion_tokens") == expected
    entry, = ledger.events()
    assert entry.usage["max_output_tokens"] == expected
    if expected is not None:
        assert entry.usage["reserved_tokens"] == inputs + expected
        assert entry.usage["reserved_cost_usd"] == pytest.approx((2 * inputs + 5 * expected) / 1e6)
    assert entry.usage["metered_tokens"] == 17


def test_exhausted_budget_allows_only_free_matching_cache_hits(tmp_path, monkeypatch):
    provider = _api(api_key="fake")
    inputs = ProviderGateway.estimate(provider, REQUEST["prompt"], Reading).input_tokens
    ledger = ProviderGateway(tmp_path, budget=Budget(max_tokens=inputs + 42))
    ledger.set_consent(provider, True)
    bodies = []

    async def send(client, request, **kwargs):
        bodies.append(json.loads(request.content))
        return _response(inputs, 42)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    assert ledger.run(provider, **REQUEST) == Reading(pages=7)
    assert ledger.run(provider, **REQUEST) == Reading(pages=7)
    with pytest.raises(BudgetExceeded, match="token_limit"):
        ledger.run(provider, **REQUEST, bypass_cache=True)
    with pytest.raises(BudgetExceeded, match="token_limit"):
        ledger.run(replace(provider, max_output_tokens=21), **REQUEST)
    assert [r.status for r in ledger.events()] == [
        "success", "cached", "rejected_before_dispatch", "rejected_before_dispatch",
    ]
    assert _totals(ledger)[:2] == (1, inputs + 42)
    assert len(bodies) == 1 and bodies[0]["max_completion_tokens"] == 42


def test_locked_reservation_prevents_double_spend_and_settles_per_call(tmp_path, monkeypatch):
    provider = _api(api_key="fake")
    inputs = ProviderGateway.estimate(provider, REQUEST["prompt"], Reading).input_tokens
    budget = Budget(max_tokens=inputs + 120)
    first = ProviderGateway(tmp_path, budget=budget)
    second = ProviderGateway(tmp_path, budget=budget)
    first.set_consent(provider, True)
    bodies = []
    ready, release = asyncio.Event(), asyncio.Event()

    async def send(client, request, **kwargs):
        bodies.append(json.loads(request.content))
        ready.set()
        await release.wait()
        return _response()

    async def run():
        pending = asyncio.create_task(first.run_async(provider, **REQUEST, bypass_cache=True))
        try:
            await asyncio.wait_for(ready.wait(), timeout=5)
            assert _totals(first)[:2] == (1, inputs + 120)
            with pytest.raises(BudgetExceeded, match="token_limit"):
                await second.run_async(provider, **REQUEST, bypass_cache=True)
        finally:
            release.set()
            await pending
        await second.run_async(provider, **REQUEST, bypass_cache=True)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    asyncio.run(run())
    assert [body["max_completion_tokens"] for body in bodies] == [120, 103]
    assert _totals(first)[:2] == (2, 34)
    assert provider.max_output_tokens is None


@pytest.mark.parametrize("reported", [Reply(ANSWER, total_tokens=19), ProviderError("invalid_response", total_tokens=19)])
def test_aggregate_usage_is_exact_even_when_cost_split_is_unknown(tmp_path, monkeypatch, reported):
    provider = _api()
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    monkeypatch.setattr(OpenAICompatProvider, "_generate", AsyncMock(side_effect=[reported]))
    if isinstance(reported, ProviderError):
        with pytest.raises(ProviderError) as exc:
            ledger.run(provider, **REQUEST)
        assert exc.value.total_tokens == 19
    else:
        ledger.run(provider, **REQUEST)
    usage = ledger.events()[0].usage
    assert usage["input_tokens"] is usage["output_tokens"] is usage["cost_usd"] is None
    assert usage["metered_tokens"] == usage["total_tokens"] == 19
    assert usage["estimated"] == usage["usage_unknown"] == 0
    assert _totals(ledger) == (1, 19, pytest.approx(95e-6), 0)


def test_rejections_survive_restart_without_dispatching_or_charging(tmp_path, monkeypatch):
    dispatch = AsyncMock(return_value=Reply(ANSWER, 9, 2))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", dispatch)
    provider = _api(api_key="synthetic-secret")
    ledger = ProviderGateway(tmp_path)
    with pytest.raises(ConsentRequired):
        ledger.run(provider, **REQUEST, evaluation_run_id="first")
    denial = ledger.set_consent(provider, False)
    with pytest.raises(ConsentRequired):
        ledger.run(provider, **REQUEST)
    grant = ledger.set_consent(provider, True)
    for budget, api, reason in [
        (Budget(max_requests=0), provider, "request_limit"),
        (Budget(max_tokens=1), provider, "token_limit"),
        (Budget(max_cost_usd=0), provider, "cost_limit"),
        (Budget(max_cost_usd=1), OpenAICompatProvider("reader"), "price_unknown"),
    ]:
        with pytest.raises(BudgetExceeded, match=reason):
            ProviderGateway(tmp_path, budget=budget).run(api, retries=2, **REQUEST)
    dispatch.assert_not_awaited()
    assert _totals(ledger) == (0, 0, 0.0, 0)
    events = ProviderGateway.read_ledger(tmp_path)[1]
    assert ledger.runs() == []
    assert events == ledger.events() == ProviderGateway(tmp_path).runs(include_rejected=True)
    assert [e.error for e in events] == [
        "consent_required", "consent_required", "request_limit", "token_limit", "cost_limit", "price_unknown",
    ]
    assert events[0].consent is None and events[0].evaluation_run_id == "first"
    assert events[1].consent == denial.id
    assert all(e.consent == grant.id for e in events[2:])
    for event in events:
        assert event.status == "rejected_before_dispatch"
        assert event.usage["metered_tokens"] == event.usage["reserved_tokens"] == 0
        assert REQUEST["prompt"] not in event.model_dump_json()
        assert "synthetic-secret" not in event.model_dump_json()
    # In particular the denial of an unpriced API cannot poison future budgets.
    restarted = ProviderGateway(tmp_path, budget=Budget(max_requests=1, max_cost_usd=1))
    assert restarted.run(provider, **REQUEST) == Reading(pages=7)
    assert restarted.run(provider, **REQUEST) == Reading(pages=7)
    assert [row.status for row in restarted.runs()] == ["success", "cached"]
    assert _totals(restarted) == (1, 11, pytest.approx(28e-6), 0)


def test_rejection_visible_in_project_state_after_restart(tmp_path, monkeypatch):
    from paperstudio.service import PaperStudioService

    dispatch = AsyncMock(return_value=Reply(ANSWER))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", dispatch)
    source = tmp_path / "article.md"
    source.write_text("# Sample\n\nAn example paragraph.\n", encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source)
    ledger = service.provider_gateway(project.id)
    with pytest.raises(ConsentRequired):
        ledger.run(_api(), **REQUEST)
    dispatch.assert_not_awaited()
    reopened = PaperStudioService()
    reopened.load_project(project.project_dir)
    event, = reopened.get_state(project.id).model_runs
    assert event.status == "rejected_before_dispatch"
    assert event == ledger.events()[0]


@pytest.mark.parametrize("error", ["TRUNCATED_LENGTH", "invalid_response", "invalid_output"])
def test_failed_completions_settle_actual_usage_and_never_enter_cache(tmp_path, monkeypatch, error):
    provider = _api(max_output_tokens=35)
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    first = (Reply('{"pages":"7"}', 41, 13) if error == "invalid_output" else
             ProviderError(error, input_tokens=41, output_tokens=13, stderr="do not persist"))
    dispatch = AsyncMock(side_effect=[first, Reply(ANSWER, 2, 3)])
    monkeypatch.setattr(OpenAICompatProvider, "_generate", dispatch)
    with pytest.raises(ProviderError, match=error) as failure:
        ledger.run(provider, **REQUEST, retries=3)
    assert (failure.value.input_tokens, failure.value.output_tokens) == (41, 13)
    row, = ledger.runs()
    assert row.status == "failed" and row.error == error
    assert "do not persist" not in row.model_dump_json()
    assert row.usage["metered_tokens"] == row.usage["total_tokens"] == 54
    assert row.usage["usage_unknown"] == row.usage["estimated"] == 0
    assert row.usage["reserved_tokens"] == ledger.estimate(provider, REQUEST["prompt"], Reading).total_tokens
    assert _totals(ledger) == (1, 54, pytest.approx(147e-6), 0)
    with ledger._db() as db:
        assert db.execute("SELECT count(*) FROM cache").fetchone() == (0,)
    assert ledger.run(provider, **REQUEST) == Reading(pages=7)
    assert ledger.run(provider, **REQUEST) == Reading(pages=7)
    assert [r.status for r in ledger.events()] == ["failed", "success", "cached"]
    assert dispatch.await_count == 2


@pytest.mark.parametrize("inputs, outputs", [(None, None), (0, None), (None, 17), (90_000, None)])
def test_partial_metering_is_preserved_without_inventing_a_total(tmp_path, monkeypatch, inputs, outputs):
    provider = _api()
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    dispatch = AsyncMock(side_effect=ProviderError("invalid_response", input_tokens=inputs, output_tokens=outputs))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", dispatch)
    with pytest.raises(ProviderError):
        ledger.run(provider, **REQUEST)
    usage = ledger.runs()[0].usage
    assert (usage["input_tokens"], usage["output_tokens"]) == (inputs, outputs)
    assert usage["metered_tokens"] is usage["cost_usd"] is None
    assert usage["estimated"] == usage["usage_unknown"] == 1
    assert usage["total_tokens"] >= usage["reserved_tokens"] > 0
    assert usage["total_tokens"] >= (inputs or 0) + (outputs or 0)
    assert _totals(ledger) == (1, usage["total_tokens"], pytest.approx(usage["budgeted_cost_usd"]), 0)


def test_legacy_cache_cannot_certify_a_complete_response(tmp_path, monkeypatch):
    provider = _api(max_output_tokens=100)
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    legacy_key = gateway._sha(json.dumps([
        gateway._scope(provider), gateway._sha(REQUEST["prompt"]), REQUEST["task"], provider.model,
        "1", gateway._schema(Reading), provider.max_output_tokens, provider.response_format,
    ], sort_keys=True))
    with ledger._db(write=True) as db:
        db.execute("INSERT INTO cache VALUES(?,?)", (legacy_key, '{"pages":1}'))
    dispatch = AsyncMock(return_value=Reply(ANSWER, 9, 2))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", dispatch)
    assert ledger.run(provider, **REQUEST) == Reading(pages=7)
    dispatch.assert_awaited_once()


def test_cli_reads_large_structured_output_without_clipping():
    async def read():
        stream = asyncio.StreamReader()
        expected = b'{"text":"' + b"x" * (9 * 1024**2) + b'"}'
        stream.feed_data(expected)
        stream.feed_eof()
        assert await codex._stdout(stream) == expected

    asyncio.run(read())
