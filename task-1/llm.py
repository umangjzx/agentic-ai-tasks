from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

PROVIDER = os.environ.get("WORKFLOW_PROVIDER", "ollama").lower()
DEFAULT_MODELS = {"ollama": "qwen2.5:7b", "claude": "claude-haiku-5-5"}
MODEL = os.environ.get("WORKFLOW_MODEL", DEFAULT_MODELS.get(PROVIDER, ""))
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _load_dotenv() -> None:
    for folder in [Path(__file__).resolve().parent, *Path(__file__).resolve().parents]:
        env_file = folder / ".env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
            return


STATS = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0}


class LLMError(RuntimeError):
    pass


def _ollama_call(prompt: str, system: str | None, max_tokens: int, schema: dict | None) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    body = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "options": {"num_predict": max_tokens, "temperature": 0.3},
    }
    if schema:
        body["format"] = schema
    else:
        body["options"]["repeat_penalty"] = 1.1
    if "qwen3" in MODEL:
        body["think"] = False

    request = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=600) as reply:
                data = json.loads(reply.read().decode("utf-8"))
            if data.get("done_reason") == "length" and attempt < 2:
                continue
            break
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", "replace")
            if err.code == 500 and attempt < 2:
                continue
            raise LLMError(f"Ollama error {err.code}: {detail}") from err
        except urllib.error.URLError as err:
            raise LLMError(f"Cannot reach Ollama at {OLLAMA_URL}. Run `ollama serve` first.") from err

    STATS["input_tokens"] += data.get("prompt_eval_count", 0)
    STATS["output_tokens"] += data.get("eval_count", 0)
    if data.get("done_reason") == "length":
        raise LLMError(f"Answer was cut off at max_tokens={max_tokens}.")
    return data["message"]["content"].strip()


_claude_client = None


def _claude_call(prompt: str, system: str | None, effort: str, max_tokens: int,
                 schema: dict | None) -> str:
    global _claude_client
    if _claude_client is None:
        import anthropic
        _load_dotenv()
        _claude_client = anthropic.Anthropic()

    output_config = {"effort": effort}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    kwargs = dict(
        model=MODEL,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
        output_config=output_config,
    )
    if "haiku" not in MODEL:
        kwargs["betas"] = ["server-side-fallback-2026-07-01"]
        kwargs["extra_body"] = {"fallbacks": "default"}
    if system:
        kwargs["system"] = system

    response = _claude_client.beta.messages.create(**kwargs)
    STATS["input_tokens"] += response.usage.input_tokens
    STATS["output_tokens"] += response.usage.output_tokens
    if response.stop_reason == "refusal":
        raise LLMError("The model declined this request.")
    if response.stop_reason == "max_tokens":
        raise LLMError(f"Answer was cut off at max_tokens={max_tokens}.")
    return "".join(b.text for b in response.content if b.type == "text").strip()


def _call(prompt: str, system: str | None, effort: str, max_tokens: int,
          schema: dict | None = None) -> str:
    start = time.perf_counter()
    if PROVIDER == "ollama":
        text = _ollama_call(prompt, system, max_tokens, schema)
    elif PROVIDER == "claude":
        text = _claude_call(prompt, system, effort, max_tokens, schema)
    else:
        raise LLMError(f"Unknown WORKFLOW_PROVIDER '{PROVIDER}' (use ollama or claude).")
    STATS["calls"] += 1
    STATS["seconds"] += time.perf_counter() - start
    return text


def llm(prompt: str, system: str | None = None, effort: str = "low",
        max_tokens: int = 2000) -> str:
    return _call(prompt, system, effort, max_tokens)


def llm_json(prompt: str, schema: dict, system: str | None = None,
             effort: str = "low", max_tokens: int = 2000) -> dict:
    return json.loads(_call(prompt, system, effort, max_tokens, schema))


def obj(properties: dict) -> dict:
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


_local = threading.local()


def set_sink(sink) -> None:
    _local.sink = sink


def _emit(kind: str, label: str, content: str = "") -> None:
    sink = getattr(_local, "sink", None)
    if sink:
        sink({"type": kind, "label": label, "content": content})


def banner(title: str) -> None:
    print("\n" + "=" * 78 + f"\n  {title}\n" + "=" * 78)
    _emit("banner", title)


def step(label: str, content: str = "") -> None:
    print(f"\n--- {label} " + "-" * max(0, 72 - len(label)))
    if content:
        print(content)
    _emit("step", label, content)


def report() -> None:
    print(f"\n[stats] provider={PROVIDER} model={MODEL}  calls={STATS['calls']}  "
          f"in={STATS['input_tokens']} tok  out={STATS['output_tokens']} tok  "
          f"api-time={STATS['seconds']:.1f}s")
