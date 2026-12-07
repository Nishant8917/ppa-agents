import json
import os
import stat
import sys

import pytest
from pydantic import BaseModel

from ppa.llm.provider import (ClaudeCodeProvider, LLMClient, LLMError, LLMRequest, MockProvider,
                              PolicyDenied, extract_json, resolve_claude_executable)


class Ping(BaseModel):
    ok: bool
    echo: str


def _req(tmp_path, **kw):
    return LLMRequest(agent="t", purpose="ping", user_content="hi", schema=Ping, cwd=tmp_path / "llm", **kw)


# Shape verified on the GT laptop (7 Dec): single JSON object.
VERIFIED = {"type": "result", "subtype": "success", "is_error": False, "duration_ms": 2100,
            "num_turns": 1, "result": '{"ok": true, "echo": "x"}', "session_id": "s1",
            "total_cost_usd": 0.0123, "usage": {"input_tokens": 50, "output_tokens": 9,
                                                "cache_read_input_tokens": 1000},
            "modelUsage": {"claude-sonnet-5-5": {}}}


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": 1} thanks') == {"a": 1}
    with pytest.raises(LLMError):
        extract_json("no json here")


def test_retry_feeds_validation_error_back(tmp_path):
    mock = MockProvider({"ping": [{"ok": "maybe"}, {"ok": True, "echo": "x"}]})
    logged = []
    res = LLMClient(mock, on_call=logged.append).complete(_req(tmp_path))
    assert res.data.ok is True and res.attempts == 2
    assert [r["ok"] for r in logged] == [False, True]
    assert (tmp_path / "llm" / "calls.jsonl").read_text().count("\n") == 2


def test_gives_up_after_two_retries(tmp_path):
    mock = MockProvider({"ping": [{"bad": 1}] * 3})
    with pytest.raises(LLMError, match="after 3 attempts"):
        LLMClient(mock).complete(_req(tmp_path))
    assert len(mock.calls) == 3


def test_policy_denial_is_not_retried(tmp_path):
    mock = MockProvider({"ping": [PolicyDenied("blocked by hook"), {"ok": True, "echo": "x"}]})
    with pytest.raises(PolicyDenied):
        LLMClient(mock).complete(_req(tmp_path))
    assert len(mock.calls) == 1


def test_parse_verified_output_shape():
    raw = ClaudeCodeProvider.parse_output(json.dumps(VERIFIED), "", 0, 10)
    assert raw.cost_usd == 0.0123 and raw.input_tokens == 50 and raw.model == "claude-sonnet-5-5"
    assert extract_json(raw.text) == {"ok": True, "echo": "x"}


def test_parse_prefers_structured_output():
    raw = ClaudeCodeProvider.parse_output(json.dumps(VERIFIED | {"structured_output": {"ok": False, "echo": "s"}}),
                                          "", 0, 10)
    assert raw.payload == {"ok": False, "echo": "s"}


def test_parse_policy_error():
    out = json.dumps(VERIFIED | {"is_error": True, "result": "Request blocked by hook: AI security policy"})
    with pytest.raises(PolicyDenied):
        ClaudeCodeProvider.parse_output(out, "", 1, 10)
    with pytest.raises(LLMError):
        ClaudeCodeProvider.parse_output("", "segfault", 1, 10)


def test_args_have_required_flags_and_no_forbidden_ones(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text("x")
    p = ClaudeCodeProvider(executable=str(fake))
    args = p.build_args(_req(tmp_path, role="judgement"), {"type": "object"}, tmp_path / "sys.md")
    joined = " ".join(args)
    for flag in ("-p", "--output-format json", "--system-prompt-file", "--max-turns 1",
                 "--model opus", "--no-session-persistence", "--max-budget-usd"):
        assert flag in joined
    assert "--json-schema" not in joined          # schema goes in the prompt by default
    assert args[args.index("--tools") + 1] == ""
    monkeypatch.setenv("CLAUDE_CODE_JSON_SCHEMA", "1")
    args2 = " ".join(p.build_args(_req(tmp_path, role="judgement"), {"type": "object"}, tmp_path / "sys.md"))
    assert "--json-schema" in args2 and "--max-turns 2" in args2
    for forbidden in ("--bare", "--dangerously-skip-permissions", "--setting-sources"):
        assert forbidden not in joined


def test_cmd_wrapper_skips_json_schema_and_ps1_rejected(tmp_path):
    cmd = tmp_path / "claude.cmd"
    cmd.write_text("x")
    p = ClaudeCodeProvider(executable=str(cmd))
    assert p.kind == "cmd"
    assert "--json-schema" not in p.build_args(_req(tmp_path), {}, tmp_path / "s.md")
    ps1 = tmp_path / "claude.ps1"
    ps1.write_text("x")
    with pytest.raises(LLMError, match="ps1"):
        resolve_claude_executable(str(ps1))


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shebang fake")
def test_end_to_end_with_fake_claude(tmp_path):
    """Fake `claude` that checks it got the prompt on stdin (not argv) and runs in the call cwd."""
    fake = tmp_path / "claude"
    fake.write_text(f"""#!/usr/bin/env python3
import json, os, sys
prompt = sys.stdin.read()
assert "Reply with ONE JSON object" in prompt, "prompt not on stdin"
assert all("Reply with ONE JSON" not in a for a in sys.argv), "prompt leaked into argv"
out = json.loads({json.dumps(json.dumps(VERIFIED))})
out["result"] = json.dumps({{"ok": True, "echo": os.path.basename(os.getcwd())}})
print(json.dumps(out))
""")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    res = LLMClient(ClaudeCodeProvider(executable=str(fake))).complete(_req(tmp_path))
    assert res.data.ok and res.data.echo == "llm"            # ran inside the per-call folder
    assert res.raw.cost_usd == 0.0123
    assert (tmp_path / "llm" / "system_prompt.md").exists()
