"""Cursor Agent CLI client.

Drop-in replacement for `openrouter.py` that drives the local `cursor-agent`
binary instead of the OpenRouter HTTP API.

Under the hood each call spawns:
    cursor-agent -p --output-format stream-json --trust --mode <mode> \
                 --workspace <sandbox> --model <model> <prompt>

`--mode ask` is the safe default: read-only Q&A behavior so the agent does
not try to grep/edit files. The sandbox workspace is an empty temp dir so the
agent has nothing to poke at even if it tried.
"""

import asyncio
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


CURSOR_AGENT_BIN = "cursor-agent"

_SANDBOX_DIR: Optional[Path] = None
_MODELS_CACHE: Optional[Dict[str, Any]] = None
_MODELS_CACHE_TTL = 600.0


def _get_sandbox() -> Path:
    """Return a long-lived empty workspace for cursor-agent.

    Reusing a single dir across calls avoids the per-call setup overhead the
    agent pays when it sees an unfamiliar workspace for the first time.
    """
    global _SANDBOX_DIR
    if _SANDBOX_DIR is None or not _SANDBOX_DIR.exists():
        _SANDBOX_DIR = Path(tempfile.gettempdir()) / "llm-council-sandbox"
        _SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    return _SANDBOX_DIR


def _messages_to_prompt(messages: List[Dict[str, str]]) -> str:
    """Flatten an OpenAI-style messages array into a single prompt string.

    cursor-agent's `-p` mode accepts one positional prompt, not a chat
    history. The council only ever sends 1-2 messages (often just a single
    user turn), so a simple labeled concatenation preserves all signal.
    """
    if len(messages) == 1 and messages[0].get("role") == "user":
        return messages[0].get("content", "")

    parts: List[str] = []
    for msg in messages:
        role = (msg.get("role") or "user").upper()
        content = msg.get("content") or ""
        parts.append(f"[{role}]\n{content}")
    return "\n\n".join(parts)


def _parse_stream_json(stdout: bytes) -> Optional[str]:
    """Extract the final assistant text from a stream-json transcript.

    cursor-agent emits one JSON object per line. The terminal `result` event
    with `subtype == "success"` carries the full assistant reply in its
    `result` field. We fall back to the last `assistant` event's text if no
    success result is found (e.g. when the run errored mid-way).
    """
    final_text: Optional[str] = None
    last_assistant_text: Optional[str] = None
    error_message: Optional[str] = None

    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue

        ev_type = obj.get("type")

        if ev_type == "result":
            if obj.get("subtype") == "success" or obj.get("is_error") is False:
                final_text = str(obj.get("result", "")) or final_text
            else:
                error_message = str(obj.get("error") or obj.get("result") or "cursor-agent error")

        elif ev_type == "assistant":
            msg = obj.get("message") or {}
            for block in msg.get("content", []) or []:
                if isinstance(block, dict) and block.get("type") == "text":
                    text = block.get("text") or ""
                    if text:
                        last_assistant_text = text

    if final_text:
        return final_text
    if last_assistant_text:
        return last_assistant_text
    if error_message:
        print(f"[cursor-agent] error event: {error_message}")
    return None


async def query_model(
    model: str,
    messages: List[Dict[str, str]],
    timeout: float = 180.0,
    mode: str = "ask",
    env_vars: Optional[Dict[str, str]] = None,
    system: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Run a single cursor-agent invocation.

    Args:
        model: cursor-agent model id (e.g. "gpt-5.5-medium").
        messages: OpenAI-style messages list.
        timeout: hard wallclock cap; the subprocess is killed on overrun.
        mode: "ask" (read-only Q&A, default), "plan" (planning), or
            "default" (omit the --mode flag and let the agent pick).
        env_vars: extra env vars merged into the subprocess env.
        system: optional system / role hint prepended to the user prompt as a
            [SYSTEM] block. cursor-agent CLI has no real system slot, so this
            is the closest analog.

    Returns a dict {'content': str, 'reasoning_details': None}, or None on
    failure (so callers can degrade gracefully).
    """
    prompt = _messages_to_prompt(messages)
    if system and system.strip():
        prompt = f"[SYSTEM]\n{system.strip()}\n\n[USER]\n{prompt}"

    sandbox = str(_get_sandbox())

    args: List[str] = [
        CURSOR_AGENT_BIN,
        "-p",
        "--output-format", "stream-json",
        "--trust",
        "--workspace", sandbox,
        "--model", model,
    ]
    if mode in ("ask", "plan"):
        args += ["--mode", mode]
    args.append(prompt)

    merged_env = {**os.environ, "NO_COLOR": "1"}
    if env_vars:
        merged_env.update({str(k): str(v) for k, v in env_vars.items() if k})

    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=sandbox,
            env=merged_env,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            print(f"[cursor-agent:{model}] timed out after {timeout}s")
            return None

        if proc.returncode != 0:
            err_tail = (stderr.decode(errors="replace") or "")[-400:]
            print(f"[cursor-agent:{model}] exit={proc.returncode} stderr={err_tail}")
            return None

        content = _parse_stream_json(stdout)
        if not content:
            print(f"[cursor-agent:{model}] no result event found in stream")
            return None

        return {"content": content, "reasoning_details": None}

    except FileNotFoundError:
        print(
            f"[cursor-agent:{model}] '{CURSOR_AGENT_BIN}' not found on PATH. "
            "Install Cursor CLI and run `cursor-agent login` first."
        )
        return None
    except Exception as e:
        print(f"[cursor-agent:{model}] unexpected error: {e}")
        return None


async def query_discussants_parallel(
    discussants: List[Dict[str, Any]],
    messages: List[Dict[str, str]],
) -> List[Dict[str, Any]]:
    """Fan out a prompt to multiple discussants in parallel.

    Each discussant carries its own model + mode + timeout + env_vars +
    description (system prompt). Returns a list aligned with input order,
    each entry: {'discussant': <input>, 'response': dict | None}.
    """
    async def _one(d: Dict[str, Any]) -> Dict[str, Any]:
        resp = await query_model(
            model=d.get("model", ""),
            messages=messages,
            timeout=float(d.get("timeout", 180)),
            mode=d.get("mode", "ask"),
            env_vars=d.get("env_vars") or {},
            system=d.get("description") or None,
        )
        return {"discussant": d, "response": resp}

    return await asyncio.gather(*(_one(d) for d in discussants))


def list_available_models(force_refresh: bool = False) -> List[str]:
    """Return cursor-agent's supported model ids.

    Caches for 10 minutes since `cursor-agent --list-models` is ~1s of
    subprocess overhead and the answer rarely changes.
    """
    global _MODELS_CACHE
    now = time.time()
    if (
        not force_refresh
        and _MODELS_CACHE is not None
        and now - _MODELS_CACHE["fetched_at"] < _MODELS_CACHE_TTL
    ):
        return list(_MODELS_CACHE["models"])

    try:
        result = subprocess.run(
            [CURSOR_AGENT_BIN, "--list-models"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return []
        models: List[str] = []
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            low = line.lower()
            if low.startswith("available") or low.startswith("loading"):
                continue
            head = line.split(" - ", 1)[0].strip()
            if head and "-" in head or head in ("auto",):
                models.append(head)
        _MODELS_CACHE = {"models": models, "fetched_at": now}
        return list(models)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []
