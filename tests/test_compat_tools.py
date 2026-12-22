from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest

from tests.test_compat_api import (
    _ANSWER,
    _ANTHROPIC_TOOLS,
    _CALL,
    _CHAT,
    _FUNCTION,
    _MESSAGES,
    _RESPONSES,
    _TOOLS,
    Harness,
    _body,
    _events,
    _message,
)
from tests.test_compat_api import runtime as runtime

_PATHS = (_CHAT, _RESPONSES, _MESSAGES)


def _tools(path: str, *, schema: Any = None, parallel: bool = True) -> list[dict]:
    tools = {
        _CHAT: _TOOLS,
        _MESSAGES: _ANTHROPIC_TOOLS,
        _RESPONSES: [{"type": "function", **_FUNCTION}],
    }[path]
    tools = json.loads(json.dumps(tools))
    base = tools[0]["function"] if path == _CHAT else tools[0]
    if schema is not None:
        base["input_schema" if path == _MESSAGES else "parameters"] = schema
    if parallel:
        tools.append(
            {"type": "function", "function": {**base, "name": "inventory"}}
            if path == _CHAT
            else {**base, "name": "inventory"}
        )
    return tools


def _call(name: str, city: str) -> str:
    return f'<muse_tool name="{name}">{json.dumps({"city": city}, ensure_ascii=False)}</muse_tool>'


def _assistant(response: httpx.Response, path: str, stream: bool) -> Any:
    assert response.is_success, response.text
    logical = response.headers["x-muse-conversation"]
    if not stream:
        body = response.json()
        assert body["conversation_id"] == logical
        return {
            _CHAT: lambda: body["choices"][0]["message"],
            _RESPONSES: lambda: body["output"],
            _MESSAGES: lambda: {"role": "assistant", "content": body["content"]},
        }[path]()

    events = _events(response)
    if path == _CHAT:
        assert events[0][1]["choices"][0]["delta"]["role"] == "assistant"
        assert events[-1] == ("", "[DONE]") and events[-2][1]["conversation_id"] == logical
        calls: dict[int, dict] = {}
        chunks = [data["choices"][0] for _, data in events[1:-1] if data["choices"]]
        text = ""
        for chunk in chunks:
            delta = chunk["delta"]
            text += delta.get("content", "")
            for call in delta.get("tool_calls", []):
                assert delta.get("content") is None
                i = call["index"]
                if "id" in call:
                    assert i == len(calls) and call["type"] == "function"
                    assert call["function"]["name"] and call["function"]["arguments"] == ""
                    calls[i] = {key: value for key, value in call.items() if key != "index"}
                else:
                    arguments = call["function"]["arguments"]
                    assert 0 < len(arguments) <= 160
                    calls[i]["function"]["arguments"] += arguments
        assert chunks[-1]["finish_reason"] == ("tool_calls" if calls else "stop")
        return {
            "role": "assistant",
            "content": (text or None) if calls else text,
            **({"tool_calls": list(calls.values())} if calls else {}),
        }

    if path == _RESPONSES:
        assert events[-1][0] == "response.completed"
        response_body = events[-1][1]["response"]
        assert response_body["conversation_id"] == logical
        fragments: dict[str, str] = {}
        completed = {}
        for name, data in events:
            if name == "response.output_item.added" and data["item"]["type"] == "function_call":
                assert data["item"]["arguments"] == ""
                fragments[data["item"]["id"]] = ""
            if name == "response.function_call_arguments.delta":
                assert len(data["delta"]) <= 160
                fragments[data["item_id"]] += data["delta"]
            if name == "response.function_call_arguments.done":
                assert fragments[data["item_id"]] == data["arguments"]
                completed[data["item_id"]] = data["arguments"]
        for item in response_body["output"]:
            if item["type"] == "function_call":
                assert completed[item["id"]] == item["arguments"]
        return response_body["output"]

    assert events[-1] == ("message_stop", {"type": "message_stop", "conversation_id": logical})
    content: list[dict] = []
    inputs: dict[int, str] = {}
    for name, data in events:
        if name == "content_block_start":
            assert data["index"] == len(content)
            content.append(data["content_block"])
            if data["content_block"]["type"] == "tool_use":
                assert data["content_block"]["input"] == {}
                inputs[data["index"]] = ""
        elif name == "content_block_delta":
            delta = data["delta"]
            if delta["type"] == "input_json_delta":
                assert len(delta["partial_json"]) <= 160
                inputs[data["index"]] += delta["partial_json"]
            else:
                content[data["index"]]["text"] += delta["text"]
        elif name == "content_block_stop" and data["index"] in inputs:
            content[data["index"]]["input"] = json.loads(inputs[data["index"]])
    return {"role": "assistant", "content": content}


def _calls(assistant: Any, path: str) -> list[tuple[str, str, Any]]:
    if path == _CHAT:
        return [
            (call["id"], call["function"]["name"], json.loads(call["function"]["arguments"]))
            for call in assistant.get("tool_calls", [])
        ]
    if path == _MESSAGES:
        return [
            (part["id"], part["name"], part["input"])
            for part in assistant["content"]
            if part["type"] == "tool_use"
        ]
    return [
        (item["call_id"], item["name"], json.loads(item["arguments"]))
        for item in assistant
        if item["type"] == "function_call"
    ]


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("parallel", [True, False])
def test_tool_delta_reassembly_matches_json(
    runtime: Harness, path: str, parallel: bool, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    a, b = 'Atas' * 402, "o" * 320
    reply = _call("weather", a) + _call("inventory", b)
    body = _body(path, model="muse-ephemeral", tools=_tools(path))
    if path == _MESSAGES:
        body["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": not parallel}
    else:
        body["parallel_tool_calls"] = parallel
    results = []
    for stream in (False, True):
        runtime.replies.append(reply)
        response = runtime.client.post(
            path, json=body | {"stream": stream, "stream_options": {"include_usage": True}}
        )
        calls = _calls(_assistant(response, path, stream), path)
        assert len({call_id for call_id, _, _ in calls}) == len(calls)
        results.append([(name, args) for _, name, args in calls])
    assert (
        results[0]
        == results[1]
        == (
            [("weather", {"city": a}), ("inventory", {"city": b})]
            if parallel
            else [("weather", {"city": a})]
        )
    )
    assert ('Pada putaran ini, paling banyak hanya boleh menggunakan satu alat' in runtime.sent[0][0]) is (not parallel)
    assert ('Panggilan yang melebihi batas panggilan alat dalam satu kali telah diabaikan' in caplog.text) is (not parallel)
    assert a not in caplog.text and b not in caplog.text


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("rounds,parallel", [(1, False), (2, False), (2, True)])
def test_tool_result_loops_only_send_the_new_results(
    runtime: Harness,
    path: str,
    stream: bool,
    rounds: int,
    parallel: bool,
) -> None:
    field = "input" if path == _RESPONSES else "messages"
    history: list[dict] = [_message('Gunakan alat tersebut untuk melakukan pencarian')]
    fields = _body(path, **{field: history}, tools=_tools(path), stream=stream)
    sid = None
    for turn in range(rounds):
        text = f"round-{turn}"
        runtime.replies.append(
            text + _call("weather", text) + (_call("inventory", text) if parallel else "")
        )
        response = runtime.client.post(path, json=fields)
        assistant = _assistant(response, path, stream)
        calls = _calls(assistant, path)
        assert len(calls) == (2 if parallel else 1)
        if sid is not None:
            assert response.headers["x-muse-session-id"] == sid
        sid = response.headers["x-muse-session-id"]
        fields["conversation_id"] = response.headers["x-muse-conversation"]
        outputs = [(call_id, f"value-{turn}-{i}") for i, (call_id, _, _) in enumerate(calls)]
        if path == _CHAT:
            history.append(assistant)
            history.extend(
                {"role": "tool", "tool_call_id": call_id, "content": out}
                for call_id, out in outputs
            )
        elif path == _RESPONSES:
            history.extend(assistant)
            history.extend(
                {"type": "function_call_output", "call_id": call_id, "output": out}
                for call_id, out in outputs
            )
        else:
            history.append(assistant)
            history.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": call_id, "content": out}
                        for call_id, out in outputs
                    ],
                }
            )
    final = runtime.client.post(path, json=fields)
    assistant = _assistant(final, path, stream)
    assert final.headers["x-muse-session-id"] == sid and not _calls(assistant, path)
    assert _ANSWER in repr(assistant)
    assert len(runtime.sent) == rounds + 1
    for turn, (prompt, session, _) in enumerate(runtime.sent[1:]):
        assert session == sid and 'Gunakan alat tersebut untuk melakukan pencarian' not in prompt and "JSON Schema:" not in prompt
        assert f"value-{turn}-0" in prompt
        if parallel:
            assert f"value-{turn}-1" in prompt
        if turn > 0:
            assert f"value-{turn - 1}-0" not in prompt


@pytest.mark.parametrize(
    ("path", "param"),
    [
        (_CHAT, "tools[0].function.parameters"),
        (_RESPONSES, "tools[0].parameters"),
        (_MESSAGES, "tools[0].input_schema"),
    ],
)
@pytest.mark.parametrize(
    "schema",
    [
        {"type": "not-a-schema-type"},
        {"$ref": "https://example.invalid/remote-schema.json"},
        {"$ref": "#/$defs/absent"},
        {"$dynamicRef": "https://example.invalid/remote#anchor"},
    ],
)
def test_rejects_invalid_schemas_and_remote_refs(
    runtime: Harness,
    path: str,
    param: str,
    schema: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_network(*_args, **_kwargs):
        pytest.fail("schema resolution tried to fetch a remote resource")

    monkeypatch.setattr("urllib.request.urlopen", no_network)
    response = runtime.client.post(path, json=_body(path, tools=_tools(path, schema=schema)))
    assert response.status_code == 400 and response.json()["error"]["param"] == param
    assert response.json()["error"]["muse_action"] == "manual" and not runtime.sent
    if path != _MESSAGES:
        assert response.json()["error"]["code"] == "invalid_tool_schema"


@pytest.mark.parametrize(
    "draft",
    ["http://json-schema.org/draft-07/schema#", "https://json-schema.org/draft/2020-12/schema"],
)
def test_local_ref_validation_and_repair_without_replaying_prompt(
    runtime: Harness, draft: str
) -> None:
    schema = {
        "$schema": draft,
        "type": "object",
        "properties": {"city": {"$ref": "#/definitions/city"}},
        "required": ["city"],
        "definitions": {"city": {"type": "string"}},
    }
    runtime.replies.extend(
        ('<muse_tool name="weather">{"city":42,"private":"do-not-repeat"}</muse_tool>', _CALL)
    )
    response = runtime.client.post(_CHAT, json=_body(tools=_tools(_CHAT, schema=schema)))
    assert _calls(_assistant(response, _CHAT, False), _CHAT)[0][2] == {"city": 'Tokyo'}
    assert len(runtime.sent) == 2 and runtime.sent[0][1] == runtime.sent[1][1]
    repair = runtime.sent[-1][0]
    assert "type" in repair and 'Silakan keluarkan kembali panggilan lengkap' in repair
    assert all(secret not in repair for secret in ("do-not-repeat", "42", 'Permintaan pertama'))


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("stream", [False, True])
def test_invalid_arguments_never_escape_after_failed_repair(
    runtime: Harness, path: str, stream: bool
) -> None:
    runtime.replies.extend(('<muse_tool name="weather">[broken]</muse_tool>', "no corrected call"))
    response = runtime.client.post(path, json=_body(path, stream=stream, tools=_tools(path)))
    assert response.status_code == 502 and response.headers["content-type"].startswith(
        "application/json"
    )
    error = response.json()["error"]
    assert error["type"] == "api_error" and error["muse_action"] == "retry"
    if path != _MESSAGES:
        assert error["code"] == "invalid_tool_arguments"
    assert "broken" not in response.text and len(runtime.sent) == 2


def test_tool_validation_and_repair_can_be_disabled_separately(runtime: Harness) -> None:
    client = runtime.client
    invalid = '<muse_tool name="weather">{"city":123}</muse_tool>'
    assert client.put("/api/settings", json={"api": {"tool_repair_retries": 0}}).is_success
    runtime.replies.append(invalid)
    response = client.post(_CHAT, json=_body(tools=_TOOLS))
    assert response.status_code == 502 and len(runtime.sent) == 1
    assert client.put("/api/settings", json={"api": {"tool_validation": False}}).is_success
    runtime.replies.append(invalid)
    response = client.post(_CHAT, json=_body(tools=_TOOLS))
    assert _calls(_assistant(response, _CHAT, False), _CHAT)[0][2] == {"city": 123}
    assert len(runtime.sent) == 2


@pytest.mark.parametrize("path", _PATHS)
def test_tool_choice_none_named_and_disabled_behavior(runtime: Harness, path: str) -> None:
    client = runtime.client
    named = (
        {"type": "tool", "name": "weather"}
        if path == _MESSAGES
        else {"type": "function", "name": "weather"}
        if path == _RESPONSES
        else {"type": "function", "function": {"name": "weather"}}
    )
    none = {"type": "none"} if path == _MESSAGES else "none"
    runtime.replies.extend((_CALL, _call("inventory", "excluded") + _CALL))
    body = _body(path, tools=_tools(path), tool_choice=none)
    suppressed = client.post(path, json=body)
    assert not _calls(_assistant(suppressed, path, False), path)
    assert "JSON Schema:" not in runtime.sent[-1][0]
    chosen = client.post(path, json=body | {"tool_choice": named})
    assert [name for _, name, _ in _calls(_assistant(chosen, path, False), path)] == ["weather"]
    assert 'weather harus dipanggil' in runtime.sent[-1][0] and "- inventory:" not in runtime.sent[-1][0]
    assert client.put("/api/settings", json={"api": {"tools_enabled": False}}).is_success
    for choice in (named, {"type": "any"} if path == _MESSAGES else "required"):
        refused = client.post(path, json=body | {"tool_choice": choice})
        assert refused.status_code == 400 and 'telah dinonaktifkan' in refused.json()["error"]["message"]
        if path != _MESSAGES:
            assert refused.json()["error"]["code"] == "tools_not_supported"
    fallback = client.post(path, json=body | {"tool_choice": "auto"})
    assert fallback.headers["x-muse-tools"] == "disabled" and fallback.is_success
    assert not _calls(_assistant(fallback, path, False), path)
    assert "JSON Schema:" not in runtime.sent[-1][0] and len(runtime.sent) == 3


def test_parse_reply_keeps_alternate_closer_mentioned_in_prose():
    # Audit 2026-12-22: splitting on alternate closers and re-feeding the
    # canonical tag rewrote prose that merely mentioned the broken closer.
    from muse_connect.compat.prompt import ToolPolicy, parse_reply
    from muse_connect.compat.schema import CompatRequest, CompatTool, ToolChoice

    request = CompatRequest(
        protocol="openai",
        model="muse",
        messages=(),
        system="",
        tools=(CompatTool("Bash", "", {"type": "object"}, ""),),
        tool_choice=ToolChoice(),
        client_hint="",
        stream=False,
        include_usage=False,
    )
    policy = ToolPolicy(request=request, enabled=True)
    closer = "</" + "atem:parameter>"
    text = f"penutup rusak itu {closer} ya"
    assert parse_reply(text, policy, 0).parts == (text,)
    call = '<muse_tool name="Bash">{"command": "pwd"}</' + "atem:function_calls>"
    result = parse_reply(f"Cek. {call} Selesai.", policy, 0)
    assert [part for part in result.parts if isinstance(part, str)] == ["Cek. ", " Selesai."]
    calls = [part for part in result.parts if not isinstance(part, str)]
    assert [(c.name, json.loads(c.arguments)) for c in calls] == [("Bash", {"command": "pwd"})]
