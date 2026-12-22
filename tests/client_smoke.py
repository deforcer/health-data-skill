"""Opt-in real client discovery, with no model requests or live personal data."""

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from fixtures import TABLE

import install


def environment(home):
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "LANG",
            "LC_ALL",
            "SystemRoot",
            "COMSPEC",
            "PATHEXT",
            "TMPDIR",
            "TEMP",
            "TMP",
        )
        if k in os.environ
    }
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        CODEX_HOME=str(home / ".codex"),
        CLAUDE_CONFIG_DIR=str(home / ".claude"),
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        DISABLE_AUTOUPDATER="1",
        DISABLE_TELEMETRY="1",
        ANTHROPIC_BASE_URL="http://127.0.0.1:9",
        OPENAI_BASE_URL="http://127.0.0.1:9",
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_CACHE_HOME=str(home / ".cache"),
    )
    return env


def discover(client, workspace, env):
    if client == "codex":
        args = ["app-server", "--listen", "stdio://"]
        requests = [
            {
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "skill_test", "version": "1.0"}},
            },
            {"method": "initialized", "params": {}},
            {
                "id": 2,
                "method": "skills/list",
                "params": {"cwds": [str(workspace)], "forceReload": True},
            },
        ]
    else:
        args = [
            "--print",
            "--verbose",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--setting-sources",
            "project",
            "--no-session-persistence",
        ]
        requests = [
            {
                "type": "control_request",
                "request_id": "health-test",
                "request": {"subtype": "initialize"},
            }
        ]
    command = shutil.which(client)
    if not command:
        raise RuntimeError(f"{client} unavailable")
    lines = queue.Queue()
    with subprocess.Popen(
        [command, *args],
        cwd=workspace,
        env=env,
        encoding="utf-8",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:

        def receive():
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        reader = threading.Thread(target=receive, daemon=True)
        reader.start()
        try:
            for request in requests:
                proc.stdin.write(json.dumps(request) + "\n")
                proc.stdin.flush()
                if request.get("method") == "initialized":
                    continue
                while True:
                    line = lines.get(timeout=30)
                    if line is None:
                        raise RuntimeError(f"{client} closed before discovery")
                    response = json.loads(line)
                    if client == "codex" and response.get("id") == request["id"]:
                        if "error" in response:
                            raise RuntimeError("Client initialization failed")
                        if request["id"] == 2:
                            skills = [
                                s for folder in response["result"]["data"] for s in folder["skills"]
                            ]
                            return any(
                                s["name"] == install.NAME and s.get("enabled", True) for s in skills
                            )
                        break
                    if client == "claude" and response.get("type") == "control_response":
                        commands = response["response"].get("response", {}).get("commands", [])
                        return any(c["name"] == install.NAME for c in commands)
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=5)
            reader.join(5)


def run(client):
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        home = base / "home"
        workspace = base / "workspace"
        home.mkdir()
        (home / ".codex").mkdir()
        workspace.mkdir()
        env = environment(home)
        (home / ".codex" / "config.toml").write_text(
            "[projects." + json.dumps(str(workspace)) + ']\ntrust_level = "trusted"\n',
            encoding="utf-8",
        )
        if discover(client, workspace, env):
            raise RuntimeError("Unexpected skill before installation")
        skill = install.install(workspace, client, False)
        if not discover(client, workspace, env):
            raise RuntimeError("Installed skill missing")
        print(client, "clean discovery passed")
        path = workspace / "private"
        src = workspace / "fixture.csv"
        src.write_text(TABLE, encoding="utf-8")

        def helper(command, *args):
            out = subprocess.check_output(
                [sys.executable, "-I", skill / "scripts/health.py", command, path, *args],
                cwd=workspace,
                env=env,
                encoding="utf-8",
            )
            return json.loads(out)

        helper("init", "--language", "fr", "--report", "ru")
        if helper("inventory", src)["totals"]["csv"] != 1:
            raise RuntimeError("Inventory mismatch")
        arguments = (src, "--source", "generated", "--batch", "one", "--single-person", "--summary")
        if helper("import", *arguments)["added"] != {"clinical": 1}:
            raise RuntimeError("Intake report mismatch")
        found = helper("find", "Example")
        if found["data"]["result"] != "9" or helper("evidence", found["id"])["locator"] != "row:2":
            raise RuntimeError("Wrong result or missing source")
        helper("correct", found["id"], "--field", "sample", "03/04/2024", "--reason", "New date")
        if helper("queue", "--snippets")["items"][0]["locator"] != "row:2":
            raise RuntimeError("Review item missing")
        helper(
            "correct", found["id"], "--field", "sample", "2024-04-03", "--reason", "Confirmed order"
        )
        options = ("--profile", "claude", "--target", "demo", "--include", "clinical")
        preview = helper("preview", *options)
        if preview["instructions_language"] != "ru" or helper("status")["targets"]:
            raise RuntimeError("Preview changed project or used the wrong language")
        install.install(workspace, client, True)
        if (
            not discover(client, workspace, env)
            or helper("status")["settings"]["language"] != "fr"
            or helper("find", "Example")["id"] != found["id"]
            or helper("find", "Example")["data"]["day"] != "2024-04-03"
            or helper("import", *arguments)["copies"] != 1
            or helper("preview", *options) != preview
        ):
            raise RuntimeError("Upgrade or resume failed")
        helper("undo", found["id"], "--reason", "Revisit date")
        if not helper("queue")["items"]:
            raise RuntimeError("Undo did not restore the review item")
        print(client, "restarted discovery and scripted helper workflow passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=install.CLIENTS)
    run(parser.parse_args().client)
