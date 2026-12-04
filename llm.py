"""Chat backends for the list builder: Ollama, Claude (Anthropic API) and any
OpenAI-compatible server (OpenAI, OpenRouter, llama.cpp, LM Studio, vLLM, ...).

Every backend takes Ollama-style messages ({"role": "system"|"user"|"assistant",
"content": str}) and returns the answer text. API keys come from the server's
environment (ANTHROPIC_API_KEY, OPENAI_API_KEY), never from the browser.
"""
import json
import os
import re

import anthropic
import httpx

from config import DEFAULT_CLAUDE_MODEL, DEFAULT_OPENAI_URL, OLLAMA_NUM_CTX

PROVIDERS = ("ollama", "anthropic", "openai")

# Streaming keeps tokens flowing, so this only trips if the server goes silent
# (e.g. while Ollama loads a large model into memory).
LLM_TIMEOUT = httpx.Timeout(10.0, read=300.0)

# Claude models that accept server-side refusal fallbacks ("default" routing).
CLAUDE_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
CLAUDE_SUGGESTED_MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]


class LLMError(RuntimeError):
    pass


def describe_error(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return f"no response for {LLM_TIMEOUT.read:.0f}s ({type(exc).__name__})"
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


def extract_json(text: str) -> str:
    """Hosted models like to wrap JSON in ``` fences or a sentence; keep the object."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    return text


# --- Ollama -------------------------------------------------------------------

# Claude's context window is far larger than any list's prompt; the budget only
# needs a figure that keeps the whole army in.
CLAUDE_CONTEXT = 131072


def context_window(provider: str, model: str) -> int:
    """Tokens of context the model works with: for Ollama what `make context`
    measured for this model on this machine, else OLLAMA_NUM_CTX."""
    if provider == "anthropic":
        return CLAUDE_CONTEXT
    if provider == "ollama":
        from inventory import get_model_contexts
        try:
            return get_model_contexts().get(model) or OLLAMA_NUM_CTX
        except Exception:      # no readable settings: the configured default
            return OLLAMA_NUM_CTX
    return OLLAMA_NUM_CTX


class OllamaChat:
    def __init__(self, url: str, model: str, think: bool):
        self.url = f"{url.rstrip('/')}/api/chat"
        self.model, self.think = model, think
        self.num_ctx = context_window("ollama", model)
        self.client = httpx.AsyncClient(timeout=LLM_TIMEOUT)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.client.aclose()

    async def chat(self, messages: list[dict], on_text=None) -> str:
        """Stream a chat completion and return the answer text (thinking is dropped)."""
        payload = {
            "model": self.model,
            "messages": messages,
            "format": "json",
            "think": self.think,
            # num_predict stops a runaway answer (seen: 41k characters looping over
            # units) after a few minutes; a full list needs well under 2k tokens.
            "options": {"temperature": 0.3, "num_ctx": self.num_ctx, "num_predict": 4096},
            "stream": True,
        }
        parts: list[str] = []
        written = thinking = 0
        try:
            async with self.client.stream("POST", self.url, json=payload) as res:
                if res.status_code >= 400:
                    body = (await res.aread()).decode(errors="replace")
                    try:
                        body = json.loads(body).get("error", body)
                    except (ValueError, AttributeError):
                        pass
                    raise LLMError(f"HTTP {res.status_code}: {body}".strip())
                async for line in res.aiter_lines():
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise LLMError(chunk["error"])
                    msg = chunk.get("message") or {}
                    parts.append(msg.get("content") or "")
                    if on_text:
                        written += len(parts[-1])
                        thinking += len(msg.get("thinking") or "")
                        on_text(written, thinking)
        except (httpx.HTTPError, ValueError) as e:
            raise LLMError(f"Ollama request to {self.url} failed: {describe_error(e)}") from e
        except LLMError as e:
            raise LLMError(f"Ollama request to {self.url} failed: {e}") from e
        return "".join(parts)


async def ollama_models(url: str) -> list[str]:
    return [m["name"] for m in await ollama_model_details(url)]


async def ollama_model_details(url: str) -> list[dict]:
    """The models installed in Ollama with what helps to choose: parameters,
    download size, quantization ({"name": "gemma4:26b", "params": "25.2B",
    "size_gb": 17.2, "quantization": "Q4_K_M"}). Raises LLMError with a
    readable reason when Ollama can't be reached."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            res = await client.get(f"{url.rstrip('/')}/api/tags")
            res.raise_for_status()
    except httpx.HTTPError as e:
        raise LLMError(describe_error(e)) from e
    out = []
    for m in res.json().get("models", []):
        details = m.get("details") or {}
        out.append({"name": m["name"], "params": details.get("parameter_size") or "",
                    "size_gb": round(m["size"] / 1e9, 1) if isinstance(m.get("size"), (int, float)) else None,
                    "quantization": details.get("quantization_level") or ""})
    return sorted(out, key=lambda m: m["name"])


# --- Claude (Anthropic API) -----------------------------------------------------

def _anthropic_error(exc: anthropic.AnthropicError) -> LLMError:
    if isinstance(exc, anthropic.AuthenticationError):
        return LLMError("Claude rejected the API key - check ANTHROPIC_API_KEY on the server.")
    if isinstance(exc, anthropic.NotFoundError):
        return LLMError(f"Claude: unknown model ({exc.message}).")
    if isinstance(exc, anthropic.RateLimitError):
        return LLMError("Claude rate limit hit - try again in a minute.")
    if isinstance(exc, anthropic.APIStatusError):
        return LLMError(f"Claude API error {exc.status_code}: {exc.message}")
    if isinstance(exc, anthropic.APIConnectionError):
        return LLMError(f"Could not reach the Claude API: {describe_error(exc)}")
    # Raised before any request, e.g. when no API key is configured.
    return LLMError(f"Claude is not configured: {exc} (set ANTHROPIC_API_KEY before starting the app).")


def _no_claude_credentials(exc: TypeError) -> LLMError:
    """The SDK raises a bare TypeError at request time when no credentials are set."""
    if "authentication method" not in str(exc):
        raise exc
    return LLMError("Claude is not configured: no API key found (set ANTHROPIC_API_KEY before starting the app).")


class ClaudeChat:
    def __init__(self, model: str, think: bool):
        self.model = model or DEFAULT_CLAUDE_MODEL
        # Thinking is always on for current Claude models; "think" only buys more of it.
        self.effort = "high" if think else "medium"
        self.client: anthropic.AsyncAnthropic | None = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        if self.client is not None:
            await self.client.close()

    async def chat(self, messages: list[dict], on_text=None) -> str:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        turns = [m for m in messages if m["role"] != "system"]
        params = {
            "model": self.model,
            "max_tokens": 32000,
            "system": system,
            "messages": turns,
            "output_config": {"effort": self.effort},
            # Retries resend the same big prompt; cache it.
            "cache_control": {"type": "ephemeral"},
        }
        try:
            if self.client is None:
                self.client = anthropic.AsyncAnthropic(timeout=600.0)
            if self.model in CLAUDE_FALLBACK_MODELS:
                # If a safety classifier declines, the API retries on a fallback model.
                stream = self.client.beta.messages.stream(
                    **params, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                )
            else:
                stream = self.client.messages.stream(**params)
            async with stream as s:
                if on_text:
                    written = 0
                    async for text in s.text_stream:
                        written += len(text)
                        on_text(written, 0)
                message = await s.get_final_message()
        except anthropic.AnthropicError as e:
            raise _anthropic_error(e) from e
        except TypeError as e:
            raise _no_claude_credentials(e) from e

        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            why = getattr(details, "explanation", None) or "no reason given"
            raise LLMError(f"Claude declined the request ({why}).")
        if message.stop_reason == "max_tokens":
            raise LLMError("Claude's answer was cut off (max_tokens reached).")
        return "".join(b.text for b in message.content if b.type == "text")


async def claude_models() -> list[str]:
    async with anthropic.AsyncAnthropic(timeout=10.0) as client:
        return [m.id async for m in client.models.list()]


# --- OpenAI-compatible ----------------------------------------------------------

def _openai_headers(url: str) -> dict:
    """The API key goes only to the configured OpenAI-compatible server
    (OPENAI_BASE_URL), never to an address someone typed into the browser."""
    key = os.environ.get("OPENAI_API_KEY")
    if not key or url.rstrip("/") != DEFAULT_OPENAI_URL:
        return {}
    return {"Authorization": f"Bearer {key}"}


class OpenAIChat:
    def __init__(self, url: str, model: str, think: bool):
        self.url = f"{url.rstrip('/')}/chat/completions"
        self.model = model
        self.client = httpx.AsyncClient(timeout=LLM_TIMEOUT, headers=_openai_headers(url))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.client.aclose()

    async def chat(self, messages: list[dict], on_text=None) -> str:
        payload = {"model": self.model, "messages": messages, "stream": True}
        parts: list[str] = []
        written = 0
        try:
            async with self.client.stream("POST", self.url, json=payload) as res:
                if res.status_code >= 400:
                    body = (await res.aread()).decode(errors="replace")
                    try:
                        err = json.loads(body).get("error", body)
                        body = err.get("message", err) if isinstance(err, dict) else err
                    except (ValueError, AttributeError):
                        pass
                    raise LLMError(f"HTTP {res.status_code}: {body}".strip())
                async for line in res.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if chunk.get("error"):
                        raise LLMError(str(chunk["error"]))
                    for choice in chunk.get("choices") or []:
                        parts.append((choice.get("delta") or {}).get("content") or "")
                        written += len(parts[-1])
                    if on_text:
                        on_text(written, 0)
        except (httpx.HTTPError, ValueError) as e:
            raise LLMError(f"Request to {self.url} failed: {describe_error(e)}") from e
        except LLMError as e:
            raise LLMError(f"Request to {self.url} failed: {e}") from e
        return "".join(parts)


async def openai_models(url: str) -> list[str]:
    async with httpx.AsyncClient(timeout=5.0, headers=_openai_headers(url)) as client:
        res = await client.get(f"{url.rstrip('/')}/models")
        res.raise_for_status()
        return sorted(m["id"] for m in res.json().get("data", []))


# --- Dispatch ---------------------------------------------------------------------

def make_chat(provider: str, url: str, model: str, think: bool):
    if provider == "anthropic":
        return ClaudeChat(model, think)
    if provider == "openai":
        return OpenAIChat(url, model, think)
    return OllamaChat(url, model, think)


async def list_models(provider: str, url: str) -> list[str]:
    if provider == "anthropic":
        try:
            return await claude_models()
        except anthropic.AnthropicError as e:
            raise _anthropic_error(e) from e
        except TypeError as e:
            raise _no_claude_credentials(e) from e
    try:
        return await (openai_models(url) if provider == "openai" else ollama_models(url))
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise LLMError(describe_error(e)) from e
