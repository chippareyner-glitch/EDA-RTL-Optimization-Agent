"""OpenAI-compatible LLM client (DeepSeek / Gemini / Qwen) with bounded retries & token budget."""

import http.client
import json
import time
from urllib import error, request

from src.config import llm_config


class ModelUnavailable(RuntimeError):
    """Stop the generation loop instead of retrying a dead service every round."""


class DeepSeekClient:
    def __init__(self, config=llm_config, token_limit=64000):
        if not config.api_key or config.api_key == "your-deepseek-api-key-here":
            raise ModelUnavailable("Set DEEPSEEK_API_KEY in the environment or project .env")
        self.config = config
        self.token_limit = token_limit
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.attempts = 0
        self.usage_unknown = False
        self.active_model = config.model

    def _model_candidates(self):
        raw = [self.active_model, self.config.model]
        raw.extend(m.strip() for m in getattr(self.config, "fallback_models", "").split(",") if m.strip())
        ordered = []
        for m in raw:
            if m and m not in ordered:
                ordered.append(m)
        return ordered

    def generate(self, prompt):
        if self.usage_unknown:
            raise ModelUnavailable("Previous request usage is unknown; further calls stopped")
        # UTF-8 byte length is a conservative bound on text tokens. Reserve framing too.
        available = self.token_limit - self.prompt_tokens - self.completion_tokens
        max_out = min(self.config.max_tokens, available - len(prompt.encode()) - 128)
        if max_out < 128:
            raise ModelUnavailable("Per-run token budget exhausted before request")

        models = self._model_candidates()
        data = None
        last_exc = None
        for m_idx, model_name in enumerate(models):
            payload = {
                "model": model_name,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": self.config.temperature,
                "max_tokens": max_out,
            }
            if getattr(self.config, "reasoning_effort", ""):
                payload["reasoning_effort"] = self.config.reasoning_effort
            body = json.dumps(payload).encode()
            req = request.Request(
                self.config.base_url.rstrip("/") + "/chat/completions",
                data=body,
                headers={
                    "Authorization": "Bearer " + self.config.api_key,
                    "Content-Type": "application/json",
                },
            )
            retries = 3 if len(models) == 1 else 2
            req_timeout = self.config.timeout_seconds if m_idx == len(models) - 1 else min(self.config.timeout_seconds, 25)
            for retry in range(retries):
                self.attempts += 1
                try:
                    with request.urlopen(req, timeout=req_timeout) as resp:
                        data = json.load(resp)
                    self.active_model = model_name
                    break
                except error.HTTPError as exc:
                    exc.close()
                    last_exc = exc
                    if exc.code in (429, 503) and retry < retries - 1:
                        time.sleep(2 ** retry)
                        continue
                    if exc.code in (404, 429, 500, 503) and m_idx < len(models) - 1:
                        break
                    if exc.code >= 500:
                        self.usage_unknown = True
                    raise ModelUnavailable(f"DeepSeek HTTP {exc.code}") from exc
                except (OSError, ValueError, http.client.HTTPException) as exc:
                    last_exc = exc
                    if retry < retries - 1 and isinstance(exc, http.client.IncompleteRead):
                        time.sleep(2 ** retry)
                        continue
                    if isinstance(exc, TimeoutError) and m_idx < len(models) - 1:
                        break
                    self.usage_unknown = True
                    raise ModelUnavailable("Incomplete model response; request usage unknown") from exc
            if data is not None:
                break
        if data is None:
            raise ModelUnavailable(f"DeepSeek HTTP {getattr(last_exc, 'code', 'unavailable')}") from last_exc
        try:
            usage = data["usage"]
            self.prompt_tokens += int(usage["prompt_tokens"])
            self.completion_tokens += int(usage["completion_tokens"])
            msg = data["choices"][0]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            self.usage_unknown = True
            raise ModelUnavailable("Incomplete DeepSeek response or missing usage") from exc
        if msg.get("finish_reason") != "stop":
            raise ValueError("Model output did not finish (possibly truncated)")
        content = msg.get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty model output")
        return content

    def chat_with_tools(self, messages, tools, *, tool_choice="auto", max_tokens_override=None, reasoning_effort=None):
        """Send multi-turn OpenAI-compatible chat request with function tools."""
        if self.usage_unknown:
            raise ModelUnavailable("Previous request usage is unknown; further calls stopped")
        est_prompt = len(json.dumps(messages, ensure_ascii=False).encode()) + len(json.dumps(tools, ensure_ascii=False).encode())
        # UTF-8 byte length is a conservative upper bound; leave headroom for tool framing.
        available = self.token_limit - self.prompt_tokens - self.completion_tokens
        cap = int(max_tokens_override) if max_tokens_override is not None else self.config.max_tokens
        max_out = min(cap, available - max(1, est_prompt // 3) - 256)
        if max_out < 128:
            raise ModelUnavailable("Per-run token budget exhausted before tool request")

        models = self._model_candidates()
        data = None
        last_exc = None
        eff_reasoning = reasoning_effort if reasoning_effort is not None else getattr(self.config, "reasoning_effort", "")
        for m_idx, model_name in enumerate(models):
            payload = {
                "model": model_name,
                "messages": messages,
                "tools": tools,
                "tool_choice": tool_choice,
                "temperature": self.config.temperature,
                "max_tokens": max_out,
            }
            if eff_reasoning:
                payload["reasoning_effort"] = eff_reasoning
            req = request.Request(
                self.config.base_url.rstrip("/") + "/chat/completions",
                data=json.dumps(payload).encode(),
                headers={
                    "Authorization": "Bearer " + self.config.api_key,
                    "Content-Type": "application/json",
                },
            )
            retries = 3 if len(models) == 1 else 2
            req_timeout = self.config.timeout_seconds if m_idx == len(models) - 1 else min(self.config.timeout_seconds, 25)
            for retry in range(retries):
                self.attempts += 1
                try:
                    with request.urlopen(req, timeout=req_timeout) as resp:
                        data = json.load(resp)
                    self.active_model = model_name
                    break
                except error.HTTPError as exc:
                    exc.close()
                    last_exc = exc
                    if exc.code in (429, 503) and retry < retries - 1:
                        time.sleep(2 ** retry)
                        continue
                    if exc.code in (404, 429, 500, 503) and m_idx < len(models) - 1:
                        break
                    if exc.code >= 500:
                        self.usage_unknown = True
                    raise ModelUnavailable(f"DeepSeek HTTP {exc.code}") from exc
                except (OSError, ValueError, http.client.HTTPException) as exc:
                    last_exc = exc
                    if retry < retries - 1 and isinstance(exc, http.client.IncompleteRead):
                        time.sleep(2 ** retry)
                        continue
                    if isinstance(exc, TimeoutError) and m_idx < len(models) - 1:
                        break
                    self.usage_unknown = True
                    raise ModelUnavailable("Incomplete model response; request usage unknown") from exc
            if data is not None:
                break
        if data is None:
            raise ModelUnavailable(f"DeepSeek HTTP {getattr(last_exc, 'code', 'unavailable')}") from last_exc
        try:
            usage = data["usage"]
            self.prompt_tokens += int(usage["prompt_tokens"])
            self.completion_tokens += int(usage["completion_tokens"])
            choice = data["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            self.usage_unknown = True
            raise ModelUnavailable("Incomplete DeepSeek response or missing usage") from exc
        if choice.get("finish_reason") not in ("stop", "tool_calls"):
            raise ValueError(f"Model tool output stopped with finish_reason={choice.get('finish_reason')}")
        return msg
