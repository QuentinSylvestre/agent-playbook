"""Single-turn subscription CLI adapters for mediated fixture retrieval.

Stock Codex read-only mode still permits host reads. Require an independently
audited standalone launcher which isolates host files, disables model tools,
network tools and MCP, uses only the subscription and enforces the requested
model/effort. Set LOADING_CODEX_LAUNCHER to its absolute executable path and
LOADING_CODEX_SHA256 to its reviewed SHA-256. Never derive the pin at runtime.
The launcher accepts --model M --effort E, UTF-8 task text on stdin and returns
one JSON object {model, effort, isolated:true, tools:[], answer, usage}.
Usage input_tokens includes cached tokens. cost means measured effective cost.
The digest checks code identity, not the quality of the operator's isolation.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys


class ProviderError(RuntimeError):
    pass


def _launcher():
    path = Path(os.environ.get("LOADING_CODEX_LAUNCHER", ""))
    pin = os.environ.get("LOADING_CODEX_SHA256")
    if (not path.is_absolute() or not path.is_file() or path.is_symlink()
            or not os.access(path, os.X_OK) or path.suffix.lower() in (".cmd", ".bat")
            or hashlib.sha256(path.read_bytes()).hexdigest() != pin):
        raise ProviderError("verified Codex launcher unavailable")
    return str(path)


def _usage(provider, raw):
    fields = ["input_tokens", "cached_tokens", "output_tokens", "cost", "credits", "api_equivalent_usd"]
    if provider == "claude":
        fields.extend(["cache_read_input_tokens", "cache_creation_input_tokens"])
    data = {k: raw.get(k) for k in fields}
    for key, value in data.items():
        if value is None:
            continue
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or (key.endswith("_tokens") and type(value) is not int)):
            raise ValueError("invalid usage")
    if provider == "claude":
        data["cached_tokens"] = data.pop("cache_read_input_tokens")
        parts = [data["input_tokens"], data["cached_tokens"], data.pop("cache_creation_input_tokens")]
        data["input_tokens"] = sum(parts) if None not in parts else None
    if data["input_tokens"] is not None and (data["cached_tokens"] or 0) > data["input_tokens"]:
        raise ValueError("inconsistent token usage")
    return data


def call(provider, model, effort, prompt, cwd):
    """Caller must reserve capacity first. Never return raw process diagnostics."""
    try:
        if (provider not in ("claude", "kiro", "codex") or any(Path(cwd).iterdir())
                or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]*", s) for s in (model, effort))):
            raise ProviderError("invalid provider, workspace or configuration")
        if provider == "codex":
            command = [_launcher(), "--model", model, "--effort", effort]
        else:
            # Separate process keeps API keys and endpoint overrides out of
            # runners.py without changing environment for other threads.
            command = [sys.executable, "-I", str(Path(__file__).resolve()), provider, model, effort]
        allowed = {"PATH", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TMP", "TEMP", "TMPDIR",
                   "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL", "XDG_RUNTIME_DIR",
                   "DBUS_SESSION_BUS_ADDRESS", "HOMEDRIVE", "HOMEPATH"}
        env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
        proc = subprocess.run(command, input=prompt, cwd=cwd, env=env,
                              capture_output=True, encoding="utf-8", timeout=465, check=True)
        data = json.loads(proc.stdout)
        if provider == "codex" and (data.get("isolated") is not True or data.get("tools") != []
                                   or data.get("model") != model or data.get("effort") != effort):
            raise ProviderError("unverified Codex response")
        if not isinstance(data["answer"], str) or not data["answer"].strip():
            raise ValueError("empty response")
        return data["answer"], _usage(provider, data["usage"])
    except ProviderError:
        raise
    except Exception:
        raise ProviderError("provider call failed") from None


if __name__ == "__main__":
    # This private worker only supports the existing tool-free runners.
    import runpy
    run = runpy.run_path(str(Path(__file__).with_name("runners.py")))["run"]
    try:
        result = run(*sys.argv[1:], sys.stdin.buffer.read().decode("utf-8"), Path.cwd())
        print(json.dumps(result))
    except Exception:
        sys.exit(1)
