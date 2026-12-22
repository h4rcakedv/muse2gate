from __future__ import annotations

import asyncio
import os
import shlex
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from mcp import types

from muse_connect.acp import (
    BackgroundShellManager,
    LocalToolbox,
    McpHub,
    McpToolDescriptor,
    ParseChunk,
    ParsedToolCall,
    SandboxError,
    SecurityPolicy,
    StreamingToolParser,
    ToolExecutionResult,
    mcp_hub,
    tools,
)


def _python(*args: str) -> str:
    argv = [sys.executable, "-u", *args]
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def _directory_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        # Windows can create a junction without the privileges needed for a symlink.
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            check=True,
            capture_output=True,
        )


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    return root


@pytest.fixture
async def toolbox(workspace):
    manager = BackgroundShellManager()
    try:
        yield LocalToolbox(workspace, SecurityPolicy(workspace), manager)
    finally:
        await manager.close_all()


def test_policy_resolves_paths_and_blocks_traversal_and_symlink_escapes(workspace):
    outside = workspace.parent / "outside"
    outside.mkdir()
    (outside / "file.txt").touch()
    _directory_link(workspace / "external", outside)
    inside = workspace / "inside"
    inside.mkdir()
    _directory_link(workspace / "alias", inside)
    policy = SecurityPolicy(workspace)
    assert policy.resolve_path("alias/new.txt") == inside / "new.txt"
    assert policy.resolve_path("inside/../new.txt") == workspace / "new.txt"
    if os.name == "nt":
        assert policy.resolve_path(str(inside).upper()) == inside
    for path in (
        "../outside/file.txt",
        "external/file.txt",
        "external/not-created.txt",
        str(outside),
    ):
        with pytest.raises(SandboxError, match="outside the workspace"):
            policy.resolve_path(path)
    permissive = SecurityPolicy(workspace, allow_outside_cwd=True)
    assert permissive.resolve_path("external/file.txt") == outside / "file.txt"
    assert permissive.resolve_path("../outside") == outside
    assert permissive.resolve_path("~/example") == Path.home().resolve() / "example"


@pytest.mark.parametrize(
    "command",
    [
        "ls -la",
        "dir /a",
        'cat "some file"',
        "type README.md",
        "head readme",
        "tail readme",
        "wc -l readme",
        "grep word file",
        "rg pattern .",
        "find . -name '*.py'",
        "pwd",
        "echo ok",
        "which python",
        "where python",
        "whoami",
        "uname -a",
        "stat file",
        "file root",
        "tree .",
        "git status --short",
        "git diff --stat",
        "git log -3",
        "git branch -vv",
        "git branch --list 'fix-*'",
        "git show HEAD",
        "git rev-parse HEAD",
        "git ls-files",
        "git describe --tags",
        "git tag",
        "git tag --list 'v*'",
        "python --version",
        "python3 -V",
        "node --version",
        "npm version",
        "uv version",
        "cargo -V",
        "go version",
        "rustc --version",
        "ruff check .",
        "mypy src",
        "tsc --noEmit -p tsconfig.json",
    ],
)
def test_readonly_command_allowlist(workspace, command):
    assert SecurityPolicy(workspace).is_readonly_command(command)


@pytest.mark.parametrize(
    "command",
    [
        "",
        "  ",
        "env",
        "pytest -q",
        "uv run pytest -q",
        "ls | cat",
        "ls;echo ok",
        "ls && echo ok",
        "ls || echo ok",
        "ls > log",
        "cat < log",
        "echo $(pwd)",
        "echo `pwd`",
        "ls &",
        "ls\rdir",
        "ls\ndir",
        'cat "unbalanced',
        "find . -exec echo {} +",
        "find . -execdir echo {} +",
        "find . -delete",
        "find . -ok echo {} +",
        "git branch new-branch",
        "git branch -vv new-branch",
        "git branch -D old",
        "git branch --delete old",
        "git branch -m old new",
        "git tag new-tag",
        "git tag -d old",
        "git tag --sort refname new-tag",
        "git diff --output=patch.txt",
        "env echo invoked",
        "rg --pre=cat pattern .",
        "tree -o tree.txt",
        "python main.py --version",
        "node version",
        "npm version patch",
        "uv tool install sample",
        "ruff check --fix .",
        "tsc --noEmit false",
        "tsc --noEmit --build",
    ],
)
def test_readonly_command_rejects_operators_or_mutating_options(workspace, command):
    assert not SecurityPolicy(workspace).is_readonly_command(command)


@pytest.mark.parametrize(
    "command",
    [
        "pip install example",
        "pip3 install example",
        "python -m pip install example",
        "uv pip install --system example",
        "uv tool install example",
        "npm install -g example",
        "npm i -g example",
        "npm install --global example",
        "pnpm add -g example",
        "yarn global add example",
        "brew install example",
        "apt install example",
        "apt-get -y install example",
        "yum install example",
        "dnf install example",
        "pacman -S example",
        "apk add example",
        "choco install example",
        "winget install example",
        "scoop install example",
        "echo preparing&&npm i -g example",
        "echo preparing\npnpm add -g example",
        "sudo apt install example",
    ],
)
def test_global_installs_always_require_approval(workspace, monkeypatch, command):
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    for mode in ("ask", "read_only", "auto"):
        policy = SecurityPolicy(workspace, approval_mode=mode)
        assert policy.is_global_package_install(command)
        assert policy.decide_tool_action("run_shell", {"command": command}) == "ask"


def test_virtualenv_installs_respect_system_overrides(workspace, monkeypatch):
    policy = SecurityPolicy(workspace, approval_mode="auto")
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    assert not policy.is_global_package_install(".venv/Scripts/pip.exe install example")
    monkeypatch.setenv("VIRTUAL_ENV", str(workspace / ".venv"))
    assert not policy.is_global_package_install("python -m pip install example")
    assert not policy.is_global_package_install("uv pip install example")
    for command in ("pip install --break-system-packages example", "pip3 install --system example"):
        assert policy.decide_tool_action("run_shell", {"command": command}) == "ask"


@pytest.mark.parametrize(
    ("mode", "mutation", "web"),
    [
        ("ask", "ask", "ask"),
        ("read_only", "deny", "ask"),
        ("auto", "allow", "allow"),
    ],
)
def test_policy_tool_approval_matrix(workspace, mode, mutation, web):
    policy = SecurityPolicy(workspace, approval_mode=mode)
    for name in ("list_files", "read_file", "search_files", "glob_files", "shell_output"):
        assert policy.decide_tool_action(name, {}) == "allow"
    for name in ("write_file", "edit_file", "kill_shell", "mcp__local__write"):
        assert policy.decide_tool_action(name, {}) == mutation
    assert policy.decide_tool_action("mcp__local__read", {}, mcp_read_only=True) == "allow"
    assert policy.decide_tool_action("run_shell", {"command": "echo ok"}) == "allow"
    assert policy.decide_tool_action("run_shell", {"command": "echo a > b"}) == mutation
    assert policy.decide_tool_action("web_fetch", {"url": "http://198.18.0.5"}) == web
    assert policy.decide_tool_action("web_fetch", {"url": "http://127.0.0.1"}) == "deny"
    assert policy.decide_tool_action("unknown_tool", {}) == "deny"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1",
        "http://169.254.169.254",
        "http://10.0.0.1",
        "http://172.16.0.1",
        "http://192.168.0.1",
        "http://224.0.0.2",
        "http://0.0.0.0",
        "http://240.0.0.1",
        "http://[::]",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "http://[fc00::1]",
        "http://[fe80::a]",
        "http://localhost.",
        "http://host.local",
        "http://metadata.google.internal",
        "file:///path",
        "https:///path",
    ],
)
def test_fetch_policy_blocks_internal_and_reserved_destinations(workspace, url):
    valid, reason = SecurityPolicy(workspace).validate_fetch_url(url)
    assert not valid and reason


def test_fetch_policy_checks_all_dns_addresses_and_allows_tun(workspace, monkeypatch):
    policy = SecurityPolicy(workspace)
    assert policy.validate_fetch_url("http://198.18.0.5") == (True, "")
    assert policy.validate_fetch_url("https://198.19.255.254") == (True, "")

    def resolve(host, port, *, type):
        assert type == socket.SOCK_STREAM
        if host == "offline.example":
            raise socket.gaierror("not found")
        public = (socket.AF_INET, type, 0, "", ("198.18.0.5", port))
        private = (socket.AF_INET6, type, 0, "", ("::1", port, 0, 0))
        return [public, private] if host == "mixed.example" else [public]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    assert policy.validate_fetch_url("https://tun.example:443") == (True, "")
    assert not policy.validate_fetch_url("https://mixed.example")[0]
    assert "resolve" in policy.validate_fetch_url("https://offline.example")[1]


def test_secret_redaction(workspace):
    text = (
        'hatch_sess="demo-session"; Authorization: Bearer demo.jwt abc '
        "sk-demo-openai ghp_demo_github xoxb-demo-slack bot123:demo-telegram "
        "https://proxy-user:demo-password@proxy.example:8888"
    )
    cleaned = SecurityPolicy(workspace).redact_secrets(text)
    assert cleaned.count("[REDACTED]") == 7
    assert "demo" not in cleaned
    assert "https://proxy-user:[REDACTED]@proxy.example:8888" in cleaned

    env_text = (
        "ADMIN_TOKEN=admin-demo ADMIN_TOKEN=x "
        "API_KEYS=key-demo FOO_SECRET=secret-demo BAR_TOKEN=token-demo "
        "CUSTOM_API_KEY=api-demo DB_PASSWORD=pass-demo HATCH_SESS=sess-demo "
        'QUOTED_SECRET="quoted-demo value"'
    )
    redacted = SecurityPolicy(workspace).redact_secrets(env_text)
    assert all(
        marker not in redacted
        for marker in (
            "admin-demo",
            "key-demo",
            "secret-demo",
            "token-demo",
            "api-demo",
            "pass-demo",
            "sess-demo",
            "quoted-demo",
        )
    )


def test_parser_holds_every_partial_tag_in_character_stream():
    parser = StreamingToolParser()
    first = '<muse_tool name="read_file"> {"path": "a.py"} </muse_tool>'
    second = '<muse_tool name=\'glob_files\'>\n```json\n{"pattern": "**/*.py"}\n```\n</muse_tool>'
    visible: list[str] = []
    calls: list[ParsedToolCall] = []
    for char in "First. " + first + " Between. " + second + " End.":
        chunk = parser.feed(char)
        assert "<" not in chunk.visible_text
        visible.append(chunk.visible_text)
        calls.extend(chunk.tool_calls)
    assert parser.flush() == ParseChunk("", [])
    assert "".join(visible) == "First.  Between.  End."
    assert calls == [
        ParsedToolCall("read_file", {"path": "a.py"}, first),
        ParsedToolCall("glob_files", {"pattern": "**/*.py"}, second),
    ]


def test_parser_multiple_calls_invalid_json_and_flush():
    parser = StreamingToolParser()
    assert parser.feed("Compare 1 <") == ParseChunk("Compare 1 ", [])
    chunk = parser.feed(
        " 2.<muse_tool name='broken'>{oops}</muse_tool>"
        "<muse_tool name='array'>[]</muse_tool>"
        "<muse_tool name='valid'>{}</muse_tool>Done<muse_tool name=\"read_f"
    )
    assert chunk.visible_text == "< 2.Done"
    assert [call.name for call in chunk.tool_calls] == ["broken", "array", "valid"]
    assert chunk.tool_calls[0].arguments["_raw"] == "{oops}"
    assert chunk.tool_calls[0].arguments["_parse_error"]
    assert "JSON object" in chunk.tool_calls[1].arguments["_parse_error"]
    assert chunk.tool_calls[2].arguments == {}
    assert parser.flush() == ParseChunk("", [])
    assert parser.feed("Plain <") == ParseChunk("Plain ", [])
    assert parser.flush() == ParseChunk("<", [])
    assert parser.feed("<muse_tool name='unfinished'>{\"part\":").tool_calls == []
    assert parser.flush() == ParseChunk("", [])
    assert parser.feed("Next turn") == ParseChunk("Next turn", [])



def test_parser_accepts_anthropic_style_closing_tag():
    # Live 2026-12-22: the model closed a Bash call with </atem:parameter>, the parser
    # dropped it, and the client task completed with no result.
    parser = StreamingToolParser()
    raw = '<muse_tool name="Bash">{"command": "pwd"}</atem:parameter>'
    visible: list[str] = []
    calls: list[ParsedToolCall] = []
    for char in "Cek dulu. " + raw + " Selesai.":
        chunk = parser.feed(char)
        visible.append(chunk.visible_text)
        calls.extend(chunk.tool_calls)
    assert parser.flush() == ParseChunk("", [])
    assert "".join(visible) == "Cek dulu.  Selesai."
    assert calls == [
        ParsedToolCall(
            "Bash",
            {"command": "pwd"},
            '<muse_tool name="Bash">{"command": "pwd"}</muse_tool>',
        )
    ]


def test_parser_accepts_every_alternate_closing_tag():
    # Audit 2026-12-22: atem:function_calls is the Anthropic wrapper closer and
    # was missing from the accepted set, so such a call was dropped silently.
    for name in ("atem:parameter", "atem:invoke", "atem:function_calls", "function_calls"):
        parser = StreamingToolParser()
        raw = '<muse_tool name="Bash">{"command": "pwd"}</' + name + ">"
        visible: list[str] = []
        calls: list[ParsedToolCall] = []
        for char in "Cek. " + raw + " Selesai.":
            chunk = parser.feed(char)
            visible.append(chunk.visible_text)
            calls.extend(chunk.tool_calls)
        assert parser.flush() == ParseChunk("", [])
        assert "".join(visible) == "Cek.  Selesai.", name
        assert [call.arguments for call in calls] == [{"command": "pwd"}], name


def test_parser_recovers_from_interrupted_opening_without_leaking_it():
    parser = StreamingToolParser()
    assert parser.feed("Start <muse_tool name='interrupted") == ParseChunk("Start ", [])
    raw = "<muse_tool name='retry'>{}</muse_tool>"
    assert parser.feed(raw + "Done.") == ParseChunk("Done.", [ParsedToolCall("retry", {}, raw)])


async def _remaining_output(manager: BackgroundShellManager, shell_id: str) -> tuple[dict, str]:
    output = []
    async with asyncio.timeout(8):
        while True:
            state = await manager.read_output(shell_id, wait_sec=1.0)
            output.append(state["output"])
            if not state["running"]:
                return state, "".join(output)


async def test_background_shell_waits_and_reads_incrementally(workspace):
    script = workspace / "steps.py"
    script.write_text(
        "import os, time\nfrom pathlib import Path\n"
        "os.write(1, b'first\\n')\nwhile not Path('continue').exists(): time.sleep(0.01)\n"
        "os.write(2, b'second\\n')\n",
        encoding="utf-8",
    )
    manager = BackgroundShellManager()
    try:
        shell_id = await manager.spawn(_python(str(script)), workspace)
        partial = await manager.read_output(shell_id, wait_sec=6, limit_chars=3)
        assert partial["output"] == "fir" and partial["running"] and partial["exit_code"] is None
        assert (await manager.read_output(shell_id))["output"] == "st\n"
        assert (await manager.read_output(shell_id))["output"] == ""
        (workspace / "continue").touch()
        state, output = await _remaining_output(manager, shell_id)
        assert output == "second\n"
        assert state["exit_code"] == 0 and state["elapsed_sec"] >= partial["elapsed_sec"]
    finally:
        await manager.close_all()


async def test_background_shell_kills_descendants_and_enforces_active_limit(workspace):
    child = workspace / "child.py"
    child.write_text(
        "import os, time\nfrom pathlib import Path\n"
        "os.write(1, b'child-ready\\n')\nwhile not Path('continue').exists(): time.sleep(0.01)\n"
        "Path('child-survived').touch()\n",
        encoding="utf-8",
    )
    manager = BackgroundShellManager(max_shells=1)
    try:
        command = _python(
            "-c",
            "import subprocess, sys, time; subprocess.Popen([sys.executable, 'child.py']); time.sleep(30)",
        )
        shell_id = await manager.spawn(command, workspace)
        state = await manager.read_output(shell_id, wait_sec=6)
        assert state["running"] and state["output"] == "child-ready\n"
        with pytest.raises(RuntimeError, match="At most 1"):
            await manager.spawn(_python("-c", "print('unused')"), workspace)
        killed = await manager.kill(shell_id)
        assert (
            killed["shell_id"] == shell_id and killed["killed"] and killed["exit_code"] is not None
        )
        (workspace / "continue").touch()
        await asyncio.sleep(0.25)
        assert not (workspace / "child-survived").exists()
        assert not (await manager.read_output(shell_id))["running"]
        assert not (await manager.kill(shell_id))["killed"]
    finally:
        await manager.close_all()


async def test_background_shell_bounded_ring_and_close_all(workspace):
    manager = BackgroundShellManager(max_shells=2, max_buffer_bytes=8)
    try:
        shell_id = await manager.spawn(_python("-c", "print('0123456789abc', end='')"), workspace)
        async with asyncio.timeout(6):
            while manager.list_shells()[0]["running"]:
                await asyncio.sleep(0.01)
        assert manager.list_shells()[0]["buffered_bytes"] == 8
        assert (await manager.read_output(shell_id, limit_chars=3))["output"] == "567"
        assert (await manager.read_output(shell_id))["output"] == "89abc"
        command = _python("-c", "import time; time.sleep(30)")
        await manager.spawn(command, workspace)
        await manager.spawn(command, workspace)
    finally:
        await manager.close_all()
    assert all(
        not state["running"] and state["exit_code"] is not None for state in manager.list_shells()
    )


async def test_list_and_read_files_skip_noise_and_check_line_and_byte_limits(toolbox, workspace):
    (workspace / "a.txt").write_text("first\nhatch_sess=demo-cookie\nthird\n", encoding="utf-8")
    (workspace / "z" / "nested" / "deep").mkdir(parents=True)
    (workspace / "z" / "nested" / "deep" / "leaf").touch()
    (workspace / ".hidden").touch()
    for ignored in (
        ".git",
        "node_modules",
        ".venv",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
    ):
        (workspace / ignored).mkdir()
        (workspace / ignored / "ignored.txt").touch()
    listed = await toolbox.execute("list_files", {})
    assert listed.ok and listed.output.splitlines() == [
        "a.txt",
        "z/",
        "z/nested/",
        "z/nested/deep/",
    ]
    hidden = await toolbox.execute("list_files", {"include_hidden": True, "max_depth": 1})
    assert hidden.output.splitlines() == [".hidden", "a.txt", "z/"]
    result = await toolbox.execute("read_file", {"path": "a.txt", "start_line": 2, "end_line": 3})
    assert result.ok and result.output == "2: hatch_sess=[REDACTED]\n3: third"
    assert (workspace / "a.txt").resolve() in toolbox.read_files
    (workspace / "large.txt").write_text('Teks' * (128 * 1024), encoding="utf-8")
    large = await toolbox.execute("read_file", {"path": "large.txt"})
    assert (
        large.ok and large.output.startswith('1: Teks') and len(large.output.encode()) <= 128 * 1024
    )
    (workspace / "binary.dat").write_bytes(b"prefix\x00\xff")
    binary = await toolbox.execute("read_file", {"path": "binary.dat"})
    assert not binary.ok and "Binary" in binary.output


async def test_search_and_glob_skip_binary_ignored_and_escaped_entries(toolbox, workspace):
    (workspace / "sub").mkdir()
    (workspace / "sub" / "deep").mkdir()
    (workspace / "node_modules").mkdir()
    outside = workspace.parent / "outside"
    outside.mkdir()
    _directory_link(workspace / "outside-link", outside)
    for path, content, modified in [
        ("root.txt", "first\nNeedle 12\n", 1700000001),
        ("sub/deep/inner.txt", "needle 34\n", 1700000002),
        ("node_modules/vendor.txt", "needle 56\n", 1700000003),
        ("../outside/escaped.txt", "needle 78\n", 1700000004),
    ]:
        target = workspace / path
        target.write_text(content, encoding="utf-8")
        os.utime(target, (modified, modified))
    (workspace / "sub" / "binary.log").write_bytes(b"needle 78\x00\xff")
    matches = await toolbox.execute(
        "search_files", {"query": r"needle \d+", "glob": "*.txt", "regex": True}
    )
    assert matches.ok and matches.output.splitlines() == [
        "root.txt:2: Needle 12",
        "sub/deep/inner.txt:1: needle 34",
    ]
    strict = await toolbox.execute(
        "search_files", {"query": "needle", "case_sensitive": True, "max_results": 1}
    )
    assert strict.output == "sub/deep/inner.txt:1: needle 34"
    invalid = await toolbox.execute("search_files", {"query": "[", "regex": True})
    assert not invalid.ok
    recursive = await toolbox.execute("glob_files", {"pattern": "**/*.txt"})
    assert recursive.ok and recursive.output.splitlines() == ["sub/deep/inner.txt", "root.txt"]
    shallow = await toolbox.execute("glob_files", {"pattern": "*.txt"})
    assert shallow.ok and shallow.output == "root.txt"
    blocked = await toolbox.execute("read_file", {"path": "outside-link/escaped.txt"})
    assert not blocked.ok and "outside the workspace" in blocked.output


async def test_glob_keeps_200_most_recent_matches(toolbox, workspace):
    for index in range(202):
        path = workspace / f"{index:03d}.txt"
        path.touch()
        timestamp = 1700000000 + index
        os.utime(path, (timestamp, timestamp))
    result = await toolbox.execute("glob_files", {"pattern": "**/*.txt"})
    assert result.ok
    assert result.output.splitlines() == [f"{index:03d}.txt" for index in range(201, 1, -1)]


async def test_write_requires_explicit_read_and_previews_without_mutation(toolbox, workspace):
    target = workspace / "existing.txt"
    target.write_bytes(b"old\n")
    args = {"path": "existing.txt", "content": "new\n"}
    preview = toolbox.preview_diff("write_file", args)
    assert preview and "-old\n+new\n" in preview
    assert not toolbox.read_files
    refused = await toolbox.execute("write_file", args)
    assert refused == ToolExecutionResult(
        False,
        "Refusing to overwrite existing file before read_file has been called on it in this session.",
    )
    assert target.read_text(encoding="utf-8") == "old\n"
    assert (await toolbox.execute("read_file", {"path": "existing.txt"})).ok
    update = await toolbox.execute("write_file", args)
    assert update.ok and update.diff == preview and target.read_bytes() == b"new\n"
    create = await toolbox.execute("write_file", {"path": "nested/new.txt", "content": 'Buat Baru'})
    assert (
        create.ok
        and create.diff
        and create.diff.startswith("--- /dev/null\n+++ b/nested/new.txt\n")
    )
    assert (workspace / "nested" / "new.txt").read_text(encoding="utf-8") == 'Buat Baru'
    assert (workspace / "nested" / "new.txt").resolve() in toolbox.read_files
    assert toolbox.modified_files == ["existing.txt", "nested/new.txt"]
    assert toolbox.preview_diff("write_file", {"path": "../skip", "content": ""}) is None


async def test_edit_applies_all_changes_atomically_and_preserves_line_endings(toolbox, workspace):
    target = workspace / "edit.txt"
    original = b"alpha\r\nbeta\r\ndup dup\r\n"
    target.write_bytes(original)
    bad = {
        "path": "edit.txt",
        "edits": [{"old_text": "alpha", "new_text": "one"}, {"old_text": "dup", "new_text": "two"}],
    }
    assert toolbox.preview_diff("edit_file", bad) is None
    failed = await toolbox.execute("edit_file", bad)
    assert not failed.ok and "matches more than once" in failed.output
    assert not (await toolbox.execute("edit_file", bad | {"replace_all": "false"})).ok
    assert target.read_bytes() == original and toolbox.modified_files == []
    args = {
        "path": "edit.txt",
        "edits": [
            {"old_text": "alpha\r\n", "new_text": "one\r\n"},
            {"old_text": "beta", "new_text": "two"},
        ],
    }
    preview = toolbox.preview_diff("edit_file", args)
    assert preview and "+one\r\n+two\r\n" in preview and target.read_bytes() == original
    result = await toolbox.execute("edit_file", args)
    assert (
        result.ok and result.diff == preview and target.read_bytes() == b"one\r\ntwo\r\ndup dup\r\n"
    )
    assert (
        await toolbox.execute(
            "edit_file",
            {"path": "edit.txt", "old_text": "dup", "new_text": "three", "replace_all": True},
        )
    ).ok
    assert target.read_bytes() == b"one\r\ntwo\r\nthree three\r\n" and toolbox.modified_files == [
        "edit.txt"
    ]
    assert not list(workspace.glob(".muse-*"))


async def test_run_shell_exit_codes_redaction_limits_and_timeout(toolbox, workspace):
    (workspace / "sub").mkdir()
    command = _python(
        "-c",
        "import os, sys; print(os.path.basename(os.getcwd())); print('sk-demo-value', file=sys.stderr)",
    )
    result = await toolbox.execute("run_shell", {"command": command, "cwd": "sub"})
    assert result.ok and result.metadata["exit_code"] == 0 and "sub" in result.output
    assert "[REDACTED]" in result.output and "sk-demo-value" not in result.output
    failed = await toolbox.execute("run_shell", {"command": _python("-c", "raise SystemExit(7)")})
    assert not failed.ok and failed.metadata["exit_code"] == 7 and "Exit code: 7" in failed.output
    escaped = await toolbox.execute("run_shell", {"command": command, "cwd": ".."})
    assert not escaped.ok and "outside the workspace" in escaped.output
    huge = await toolbox.execute("run_shell", {"command": _python("-c", "print('x' * 100000)")})
    assert huge.ok and len(huge.output.encode()) <= 64 * 1024 and "truncated" in huge.output
    async with asyncio.timeout(8):
        timed_out = await toolbox.execute(
            "run_shell",
            {"command": _python("-c", "import time; time.sleep(30)"), "timeout_sec": 0.25},
        )
    assert not timed_out.ok and timed_out.metadata["timed_out"] and "timed out" in timed_out.output


async def test_toolbox_background_output_and_kill(toolbox):
    command = _python("-c", "import time; print('ready'); time.sleep(30)")
    started = await toolbox.execute("run_shell", {"command": command, "background": True})
    shell_id = started.metadata["shell_id"]
    assert started.ok and shell_id in started.output
    output = await toolbox.execute("shell_output", {"shell_id": shell_id, "wait_sec": 6})
    assert output.ok and "ready" in output.output and output.metadata["running"]
    killed = await toolbox.execute("kill_shell", {"shell_id": shell_id})
    assert killed.ok and killed.metadata["killed"] and killed.metadata["exit_code"] is not None
    unknown = await toolbox.execute("shell_output", {"shell_id": "missing"})
    assert not unknown.ok and "Unknown shell ID" in unknown.output


def _mock_http(monkeypatch, handler):
    real_client = httpx.AsyncClient
    options = []

    def make_client(**kwargs):
        options.append(kwargs.copy())
        kwargs.pop("proxy", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(tools.httpx, "AsyncClient", make_client)
    return options


async def test_web_fetch_blocks_ssrf_before_initial_and_redirect_requests(toolbox, monkeypatch):
    hits = []

    def respond(request):
        hits.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/"})

    options = _mock_http(monkeypatch, respond)
    private = await toolbox.execute("web_fetch", {"url": "http://127.0.0.1/"})
    assert not private.ok and not options and not hits
    redirect = await toolbox.execute("web_fetch", {"url": "http://198.18.0.5/start"})
    assert not redirect.ok and "private" in redirect.output and hits == ["http://198.18.0.5/start"]


async def test_web_fetch_uses_proxy_parses_html_and_caps_chars(toolbox, monkeypatch):
    toolbox.proxy = "http://explicit-proxy.example:8123"

    def respond(request):
        if request.url.path == "/start":
            return httpx.Response(302, headers={"Location": "http://198.18.0.6/page"})
        if request.url.path == "/json":
            return httpx.Response(
                200, headers={"Content-Type": "application/json"}, text='{"name":"Muse"}'
            )
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            text=(
                "<h1>Welcome &amp; hello</h1><style>bad-style</style><script>bad-script</script>"
                "<p>Read <b>this</b>.</p><p>hatch_sess=demo-cookie</p>"
            ),
        )

    options = _mock_http(monkeypatch, respond)
    html = await toolbox.execute("web_fetch", {"url": "http://198.18.0.5/start"})
    assert html.ok and html.output == "Welcome & hello\nRead this.\nhatch_sess=[REDACTED]"
    assert html.metadata["url"] == "http://198.18.0.6/page"
    assert options[0]["proxy"] == toolbox.proxy and options[0]["trust_env"] is False
    assert options[0]["follow_redirects"] is True and options[0]["timeout"] == 30.0
    limited = await toolbox.execute("web_fetch", {"url": "http://198.18.0.5/page", "max_chars": 7})
    assert limited.ok and limited.output == "Welcome"
    json_text = await toolbox.execute("web_fetch", {"url": "http://198.18.0.5/json"})
    assert json_text.ok and json_text.output == '{"name":"Muse"}'


async def test_web_fetch_stops_stream_after_five_mib(toolbox, monkeypatch):
    class Stream(httpx.AsyncByteStream):
        chunks = 0
        closed = False

        async def __aiter__(self):
            block = b"x" * (1024 * 1024)
            for _ in range(6):
                self.chunks += 1
                yield block

        async def aclose(self):
            self.closed = True

    stream = Stream()
    _mock_http(
        monkeypatch,
        lambda request: httpx.Response(200, headers={"Content-Type": "text/plain"}, stream=stream),
    )
    result = await toolbox.execute("web_fetch", {"url": "http://198.18.0.5/", "max_chars": 10})
    assert result.ok and result.output == "x" * 10 and stream.closed and stream.chunks == 5


def _initialize(*, tools_available: bool = True) -> types.InitializeResult:
    return types.InitializeResult(
        protocolVersion="2025-11-25",
        serverInfo=types.Implementation(name="mock", version="1"),
        capabilities=types.ServerCapabilities(
            tools=types.ToolsCapability() if tools_available else None
        ),
    )


async def test_mcp_naming_annotations_pagination_errors_and_timeout(monkeypatch):
    parameters = []
    exited = []
    tool_calls = []
    schema = {"type": "object", "properties": {"phrase": {"type": "string"}}}

    @asynccontextmanager
    async def stdio(params):
        owner = asyncio.current_task()
        parameters.append(params)
        try:
            yield params.command, object()
        finally:
            assert asyncio.current_task() is owner
            exited.append(params.command)

    class Session:
        def __init__(self, read, write):
            self.command = read

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def initialize(self):
            if self.command == "slow":
                await asyncio.sleep(10)
            return _initialize()

        async def list_tools(self, *, params):
            if params is None:
                return types.ListToolsResult(
                    tools=[
                        types.Tool(
                            name="look.up",
                            description="Look up a phrase",
                            inputSchema=schema,
                            annotations=types.ToolAnnotations(readOnlyHint=True),
                        )
                    ],
                    nextCursor="more",
                )
            assert isinstance(params, types.PaginatedRequestParams) and params.cursor == "more"
            return types.ListToolsResult(tools=[types.Tool(name="look-up", inputSchema=schema)])

        async def call_tool(self, name, *, arguments):
            tool_calls.append((self.command, name, arguments))
            if arguments.get("mode") == "slow":
                await asyncio.sleep(10)
            if arguments.get("mode") == "error":
                return types.CallToolResult(
                    isError=True, content=[types.TextContent(type="text", text="lookup failed")]
                )
            if arguments.get("mode") == "structured":
                return types.CallToolResult(content=[], structuredContent={"phrase": 'frasa'})
            return types.CallToolResult(
                content=[types.TextContent(type="text", text="answer sk-demo-mcp-secret")]
            )

    monkeypatch.setattr(mcp_hub, "stdio_client", stdio)
    monkeypatch.setattr(mcp_hub, "ClientSession", Session)
    hub = McpHub(connect_timeout_sec=0.2, call_timeout_sec=0.1)
    try:
        status = await asyncio.create_task(
            hub.connect_servers(
                [
                    {"name": "broken", "type": "stdio"},
                    {"name": "slow", "command": "slow"},
                    {
                        "name": "Dev Tools",
                        "command": "one",
                        "args": ["arg"],
                        "env": [{"name": "ENV_A", "value": "a"}],
                    },
                    {"name": "Dev-Tools", "command": "two", "env": {"ENV_B": "b"}},
                ]
            )
        )
        assert not status["broken"]["connected"] and "command" in status["broken"]["error"]
        assert not status["slow"]["connected"] and "timed out" in status["slow"]["error"]
        assert status["Dev Tools"]["tool_count"] == 2 and status["Dev-Tools"]["connected"]
        assert hub.status_summary() == list(status.values())
        assert parameters[1].args == ["arg"] and parameters[1].env == {"ENV_A": "a"}
        assert parameters[2].env == {"ENV_B": "b"}
        names = [tool.qualified_name for tool in hub.list_tools()]
        assert names == [
            "mcp__Dev_Tools__look_up",
            "mcp__Dev_Tools__look_up_2",
            "mcp__Dev_Tools_2__look_up",
            "mcp__Dev_Tools_2__look_up_2",
        ]
        assert hub.list_tools()[0] == McpToolDescriptor(
            names[0], "Dev Tools", "look.up", "Look up a phrase", schema, True
        )
        assert (
            hub.is_read_only(names[0])
            and not hub.is_read_only(names[1])
            and not hub.is_read_only("missing")
        )
        assert await hub.call_tool(names[0], {"phrase": "hello"}) == ToolExecutionResult(
            True, "answer [REDACTED]"
        )
        assert tool_calls[-1] == ("one", "look.up", {"phrase": "hello"})
        assert await hub.call_tool(names[1], {"mode": "error"}) == ToolExecutionResult(
            False, "lookup failed"
        )
        assert tool_calls[-1][1] == "look-up"
        structured = await hub.call_tool(names[2], {"mode": "structured"})
        assert (
            structured.ok and '"phrase": "frasa"' in structured.output and tool_calls[-1][0] == "two"
        )
        timed_out = await hub.call_tool(names[0], {"mode": "slow"})
        assert not timed_out.ok and "timed out" in timed_out.output
        assert not (await hub.call_tool("no-such-tool", {})).ok
    finally:
        await asyncio.create_task(hub.close())
    assert sorted(exited) == ["one", "slow", "two"] and hub.list_tools() == []


async def test_mcp_http_and_sse_bypass_ambient_proxy_on_loopback(monkeypatch):
    seen = []
    real_client = httpx.AsyncClient
    monkeypatch.setenv("HTTP_PROXY", "http://ambient.example:8080")
    monkeypatch.setenv("NO_PROXY", "")

    def make_http_client(**kwargs):
        seen.append((kwargs["trust_env"], kwargs["headers"]))
        return real_client(**kwargs)

    @asynccontextmanager
    async def http_transport(url, *, http_client):
        assert url == "http://127.0.0.1:12345/mcp"
        assert http_client.headers["x-test"] == "http"
        yield object(), object(), lambda: None

    @asynccontextmanager
    async def sse_transport(url, *, headers, httpx_client_factory):
        assert url == "http://[::1]:12345/sse"
        async with httpx_client_factory(
            headers=headers, timeout=httpx.Timeout(3), auth=None
        ) as client:
            assert client.headers["x-test"] == "sse"
            yield object(), object()

    class Session:
        def __init__(self, read, write):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def initialize(self):
            return _initialize(tools_available=False)

    monkeypatch.setattr(mcp_hub.httpx, "AsyncClient", make_http_client)
    monkeypatch.setattr(mcp_hub, "streamable_http_client", http_transport)
    monkeypatch.setattr(mcp_hub, "sse_client", sse_transport)
    monkeypatch.setattr(mcp_hub, "ClientSession", Session)
    hub = McpHub()
    try:
        status = await hub.connect_servers(
            [
                {
                    "name": "http",
                    "type": "http",
                    "url": "http://127.0.0.1:12345/mcp",
                    "headers": {"X-Test": "http"},
                },
                {
                    "name": "sse",
                    "type": "sse",
                    "url": "http://[::1]:12345/sse",
                    "headers": [{"name": "X-Test", "value": "sse"}],
                },
            ]
        )
        assert all(item["connected"] and item["tool_count"] == 0 for item in status.values())
        assert seen == [(False, {"X-Test": "http"}), (False, {"X-Test": "sse"})]
    finally:
        await hub.close()


async def test_mcp_real_stdio_session_survives_separate_connect_call_and_close_tasks(workspace):
    server = workspace / "mcp_server_fixture.py"
    server.write_text(
        "from mcp.server.fastmcp import FastMCP\nfrom mcp.types import ToolAnnotations\n"
        "app = FastMCP('fixture')\n"
        "@app.tool(annotations=ToolAnnotations(readOnlyHint=True), structured_output=False)\n"
        "def greet(name: str) -> str:\n    return f'Hello {name}'\n"
        "app.run(transport='stdio')\n",
        encoding="utf-8",
    )
    hub = McpHub(connect_timeout_sec=10, call_timeout_sec=5)
    try:
        status = await asyncio.create_task(
            hub.connect_servers(
                [
                    {"name": "fixture", "command": sys.executable, "args": [str(server)]},
                ]
            )
        )
        assert status["fixture"]["connected"], status
        assert hub.is_read_only("mcp__fixture__greet")
        result = await asyncio.create_task(hub.call_tool("mcp__fixture__greet", {"name": "Ada"}))
        assert result == ToolExecutionResult(True, "Hello Ada")
    finally:
        await asyncio.create_task(hub.close())
    assert hub.status_summary() == []
