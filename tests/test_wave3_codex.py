"""A structured Codex result must come from one completed, policy-compliant turn."""

import hashlib
import json

import pytest

from paperstudio.providers import ProviderError, codex


TEXT = '{"score": 7}'
THREAD = {"type": "thread.started", "thread_id": "thread-a"}
START = {"type": "turn.started"}
MESSAGE = {"type": "item.completed", "item": {"id": "item-1", "type": "agent_message", "text": TEXT}}
END = {"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}}


def _reply(*events, closed_book=True):
    stream = b"\n".join(json.dumps(event).encode() for event in events)
    return codex._cli_reply(stream, b"", 0, "private", {}, closed_book=closed_book)


@pytest.mark.parametrize("extra", [
    [START],
    [START, MESSAGE],
    [THREAD],
    [dict(THREAD, thread_id="thread-b"), START],
    [dict(START, turn_id="turn-b")],
    [END, START, MESSAGE],
])
def test_never_reuse_a_message_across_duplicate_or_restarted_turns(extra):
    with pytest.raises(ProviderError, match="^invalid_response$") as rejected:
        _reply(THREAD, START, MESSAGE, *extra, END)
    assert rejected.value.output_sha256 is None


@pytest.mark.parametrize("start,message,end", [
    ({"turn_id": "a"}, {}, {"turn_id": "b"}),
    ({"id": "a"}, {}, {"id": "b"}),
    ({}, {"turn_id": "a"}, {"turn_id": "b"}),
    ({"turn_id": "a"}, {"turn_id": "b"}, {"turn_id": "a"}),
    ({}, {"item": dict(MESSAGE["item"], turn_id="a")}, {"turn": {"id": "b"}}),
    ({"turn": {"id": "a"}}, {"turnId": "b"}, {}),
    ({}, {"thread_id": "thread-b"}, {}),
    ({}, {}, {"thread_id": "thread-b"}),
    ({}, {}, {"turn": {"thread_id": "thread-b"}}),
    ({}, {}, {"turn_id": []}),
])
def test_reject_conflicting_or_malformed_ids_even_without_another_start(start, message, end):
    with pytest.raises(ProviderError, match="^invalid_response$") as rejected:
        _reply(THREAD, START | start, MESSAGE | message, END | end)
    assert rejected.value.output_sha256 is None
    assert (rejected.value.input_tokens, rejected.value.output_tokens) == (7, 3)


def test_native_idless_turn_and_consistently_tagged_turn_both_work():
    reasoning = {"type": "item.completed", "item": {"type": "reasoning", "id": "reasoning-1"}}
    assert _reply(THREAD, START, reasoning, MESSAGE, END).text == TEXT
    reply = _reply(THREAD, dict(START, turn_id="turn-a"),
                   dict(MESSAGE, item=dict(MESSAGE["item"], turn_id="turn-a", thread_id="thread-a")),
                   dict(END, turn={"id": "turn-a"}, truncated=False))
    assert (reply.text, reply.finish_reason) == (TEXT, "turn.completed")


@pytest.mark.parametrize("item_type", ["command_execution", "web_search", "mcp_tool_call", "collab_tool_call"])
def test_closed_book_rejects_results_after_tool_use(item_type):
    tool = {"type": "item.started", "item": {"type": item_type}}
    with pytest.raises(ProviderError, match="^invalid_response$"):
        _reply(THREAD, START, tool, MESSAGE, END)
    assert _reply(THREAD, START, tool, MESSAGE, END, closed_book=False).text == TEXT


@pytest.mark.parametrize("fields", [
    {"truncated": True},
    {"response": {"truncated": True}},
    {"turn": {"truncated": True}},
    {"error": {"code": "TRUNCATED_LENGTH"}},
    {"error": "TRUNCATED_LENGTH"},
    {"status": "TRUNCATED_LENGTH"},
    {"finish_reason": "TRUNCATED_LENGTH"},
    {"native_finish_reason": "TRUNCATED_LENGTH"},
    {"usage": dict(END["usage"], truncated=True)},
])
def test_truncation_takes_precedence_over_success_and_keeps_usage(fields):
    with pytest.raises(ProviderError, match="^TRUNCATED_LENGTH$") as rejected:
        _reply(THREAD, START, MESSAGE, END | fields)
    error = rejected.value
    assert (error.finish_reason, error.input_tokens, error.output_tokens) == ("length", 7, 3)
    assert error.output_sha256 == hashlib.sha256(TEXT.encode()).hexdigest()


def test_item_or_compatible_launcher_explicitly_signals_truncation():
    with pytest.raises(ProviderError, match="^TRUNCATED_LENGTH$"):
        _reply(THREAD, START, dict(MESSAGE, item=dict(MESSAGE["item"], truncated=True)), END)
    with pytest.raises(ProviderError, match="^TRUNCATED_LENGTH$"):
        _reply({"score": 7, "truncated": True})


def test_generated_message_content_is_not_transport_metadata():
    answer = '{"truncated":true,"error":"TRUNCATED_LENGTH"}'
    message = dict(MESSAGE, item=dict(MESSAGE["item"], text=answer))
    assert _reply(THREAD, START, message, END).text == answer
