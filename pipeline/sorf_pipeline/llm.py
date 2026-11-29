"""Cliente mínimo de LLM com saída estruturada (JSON validado por Pydantic).

Provedores:
  * anthropic  -> API da Anthropic (Claude), saída forçada via tool use.
  * openai     -> qualquer API compatível com OpenAI (OpenRouter, Ollama, vLLM...).
  * fake       -> respostas fixas, usado nos testes (sem rede).

Toda resposta fica em cache no disco (hash de modelo + prompt), então rodar o
pipeline de novo sobre os mesmos artigos não gasta nada.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Callable, Type, TypeVar

import requests
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def inline_refs(schema: dict) -> dict:
    """Troca $ref/$defs por definições inline (alguns provedores não aceitam $ref)."""
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return walk(copy.deepcopy(defs[name]))
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


class LLM:
    provider = "base"

    def __init__(self, model: str, cache_dir: Path | None = None, temperature: float = 0.0,
                 max_tokens: int = 16000):
        self.model = model
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.usage = {"calls": 0, "cached": 0, "input_tokens": 0, "output_tokens": 0}

    # ---- API pública -------------------------------------------------------
    def structured(self, task: str, system: str, user: str, model_cls: Type[T]) -> T:
        schema = inline_refs(model_cls.model_json_schema())
        key = hashlib.sha256(
            json.dumps([self.provider, self.model, task, system, user, schema],
                       sort_keys=True).encode()
        ).hexdigest()[:32]
        cached = self._cache_get(key)
        if cached is not None:
            self.usage["cached"] += 1
            return model_cls.model_validate(cached)

        last_err = None
        prompt = user
        for _ in range(2):  # uma nova tentativa se o JSON vier inválido
            data = self._call(task, system, prompt, schema)
            try:
                obj = model_cls.model_validate(data)
                self._cache_put(key, obj.model_dump(mode="json"))
                return obj
            except ValidationError as exc:
                last_err = exc
                prompt = (user + "\n\nSua resposta anterior não passou na validação do esquema:\n"
                          f"{exc}\nResponda de novo seguindo exatamente o esquema.")
        raise RuntimeError(f"Resposta inválida do modelo para '{task}': {last_err}")

    # ---- a implementar -----------------------------------------------------
    def _call(self, task: str, system: str, user: str, schema: dict) -> dict:
        raise NotImplementedError

    # ---- cache -------------------------------------------------------------
    def _cache_get(self, key: str):
        if not self.cache_dir:
            return None
        p = self.cache_dir / f"{key}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def _cache_put(self, key: str, data: dict):
        if not self.cache_dir:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{key}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _post_with_retry(url: str, headers: dict, payload: dict, timeout: int = 600) -> dict:
    delay = 5
    for attempt in range(6):
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if r.status_code in (429, 500, 502, 503, 529) and attempt < 5:
            time.sleep(int(r.headers.get("retry-after", delay)))
            delay = min(delay * 2, 120)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"Erro {r.status_code} da API: {r.text[:500]}")
        return r.json()
    raise RuntimeError("API indisponível após várias tentativas")


class AnthropicLLM(LLM):
    provider = "anthropic"

    def __init__(self, *a, api_key: str | None = None, **kw):
        super().__init__(*a, **kw)
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise RuntimeError("Defina ANTHROPIC_API_KEY (no GitHub: Settings > Secrets > Actions).")

    def _call(self, task, system, user, schema):
        tool = {"name": "salvar_resultado", "description": f"Registra o resultado de: {task}",
                "input_schema": schema}
        payload = {
            "model": self.model, "max_tokens": self.max_tokens, "temperature": self.temperature,
            "system": system, "tools": [tool],
            "tool_choice": {"type": "tool", "name": "salvar_resultado"},
            "messages": [{"role": "user", "content": user}],
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        data = _post_with_retry("https://api.anthropic.com/v1/messages", headers, payload)
        self.usage["calls"] += 1
        u = data.get("usage", {})
        self.usage["input_tokens"] += u.get("input_tokens", 0)
        self.usage["output_tokens"] += u.get("output_tokens", 0)
        for block in data.get("content", []):
            if block.get("type") == "tool_use":
                return block["input"]
        raise RuntimeError(f"Modelo não devolveu JSON estruturado: {data}")


class OpenAICompatLLM(LLM):
    provider = "openai"

    def __init__(self, *a, base_url: str | None = None, api_key: str | None = None, **kw):
        super().__init__(*a, **kw)
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL")
                         or "https://openrouter.ai/api/v1").rstrip("/")
        self.api_key = api_key or os.environ.get("LLM_API_KEY") or os.environ.get("OPENROUTER_API_KEY")

    def _call(self, task, system, user, schema):
        sys = (system + "\n\nResponda SOMENTE com um objeto JSON válido que siga este JSON Schema:\n"
               + json.dumps(schema, ensure_ascii=False))
        payload = {
            "model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": sys}, {"role": "user", "content": user}],
        }
        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"
        data = _post_with_retry(f"{self.base_url}/chat/completions", headers, payload)
        self.usage["calls"] += 1
        u = data.get("usage", {}) or {}
        self.usage["input_tokens"] += u.get("prompt_tokens", 0)
        self.usage["output_tokens"] += u.get("completion_tokens", 0)
        text = data["choices"][0]["message"]["content"].strip()
        if text.startswith("```"):
            text = text.strip("`").split("\n", 1)[1]
        return json.loads(text)


class GeminiLLM(LLM):
    """API do Google Gemini (tem nível gratuito, com limite de pedidos por minuto/dia).
    Pede resposta em JSON e valida com Pydantic; se vier fora do esquema, tenta de novo."""

    provider = "gemini"

    def __init__(self, *a, api_key: str | None = None, **kw):
        super().__init__(*a, **kw)
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.api_key:
            raise RuntimeError("Defina GEMINI_API_KEY (no GitHub: Settings > Secrets > Actions).")

    def _call(self, task, system, user, schema):
        sys = (system + "\n\nResponda SOMENTE com um objeto JSON válido que siga este JSON Schema "
               "(sem texto antes ou depois):\n" + json.dumps(schema, ensure_ascii=False))
        payload = {
            "systemInstruction": {"parts": [{"text": sys}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": self.temperature, "maxOutputTokens": self.max_tokens,
                                 "responseMimeType": "application/json"},
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self.api_key, "content-type": "application/json"}
        data = _post_with_retry(url, headers, payload)
        self.usage["calls"] += 1
        u = data.get("usageMetadata", {}) or {}
        self.usage["input_tokens"] += u.get("promptTokenCount", 0)
        self.usage["output_tokens"] += u.get("candidatesTokenCount", 0)
        try:
            parts = data["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError):
            raise RuntimeError(f"Gemini não devolveu resposta: {str(data)[:500]}")
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        if text.startswith("```"):
            text = text.strip("`").split("\n", 1)[1]
        return json.loads(text)


class FakeLLM(LLM):
    """Para testes: `responses` mapeia o nome da tarefa (ou prefixo) -> dict ou função."""

    provider = "fake"

    def __init__(self, responses: dict[str, dict | Callable[[str], dict]], **kw):
        super().__init__(model="fake", **kw)
        self.responses = responses
        self.calls: list[str] = []

    def _call(self, task, system, user, schema):
        self.calls.append(task)
        for k, v in self.responses.items():
            if task == k or task.startswith(k):
                return v(user) if callable(v) else v
        raise KeyError(f"FakeLLM sem resposta para '{task}'")


DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5-5",
    "gemini": "gemini-3.8-flash",
    "openai": "openai/gpt-4.1-mini",
}


def pick_provider(provider: str | None = None) -> str:
    """'auto' (padrão): usa a chave que estiver cadastrada.
    Anthropic tem prioridade; sem ela, Gemini; sem as duas, API compatível com OpenAI."""
    provider = (provider or "auto").lower()
    if provider != "auto":
        return provider
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    if os.environ.get("LLM_API_KEY") or os.environ.get("OPENROUTER_API_KEY"):
        return "openai"
    raise RuntimeError("Nenhuma chave de IA encontrada. Cadastre ANTHROPIC_API_KEY ou GEMINI_API_KEY "
                       "em Settings > Secrets and variables > Actions.")


def make_llm(provider: str | None, model: str | None, cache_dir: Path | None, **kw) -> LLM:
    provider = pick_provider(provider)
    model = model or DEFAULT_MODELS.get(provider)
    if provider == "gemini":
        return GeminiLLM(model, cache_dir=cache_dir, **kw)
    if provider == "anthropic":
        return AnthropicLLM(model, cache_dir=cache_dir, **kw)
    if provider in ("openai", "openrouter", "ollama"):
        if provider == "ollama":
            kw.setdefault("base_url", os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1"))
        return OpenAICompatLLM(model, cache_dir=cache_dir, **kw)
    raise ValueError(f"Provedor desconhecido: {provider}")
