"""Unified stdlib-only Gemini & OpenAI-compatible REST LLM/VLM client for scripts."""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

_DEFAULT_USER_AGENT = "cktir-flow-scripts/0.28"


from cktir_flow.sketch.live_synth import extract_json_object  # noqa: E402, F401


def _resolve_provider(
    *,
    provider: str = "auto",
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> tuple[bool, str, str, str]:
    key = api_key or os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
    if not key:
        raise RuntimeError(
            "Missing LLM API key. Set LLM_API_KEY (OpenAI-compatible) or GEMINI_API_KEY in the environment."
        )
    resolved_base = (base_url or os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
    resolved_model = (model or os.environ.get("LLM_MODEL") or "").strip()
    prov = provider.strip().lower()
    use_gemini = prov == "gemini" or (
        prov == "auto"
        and (
            (not resolved_base and bool(os.environ.get("GEMINI_API_KEY")) and not os.environ.get("LLM_API_KEY"))
            or (not resolved_base and resolved_model.lower().startswith("gemini"))
            or ("generativelanguage.googleapis.com" in resolved_base)
        )
    )
    return use_gemini, key, resolved_base, resolved_model


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout_s: float) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    for attempt in range(5):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return dict(json.loads(resp.read().decode("utf-8")))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(min(60.0, 10.0 * (2**attempt)))
                continue
            raise
    raise RuntimeError("Exhausted retries")


def make_multimodal_transport(
    *,
    provider: str = "auto",
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    default_gemini_model: str = "gemini-2.5-pro",
    default_openai_model: str = "gpt-4o",
    temperature: float = 0.0,
    json_mode: bool = True,
    thinking_level: str | None = None,
    timeout_s: float = 120.0,
    user_agent: str = _DEFAULT_USER_AGENT,
) -> Callable[[list[dict[str, Any]]], str]:
    """Create a stdlib-only text/multimodal REST transport for Gemini or OpenAI-compatible APIs."""
    use_gemini, key, resolved_base, resolved_model = _resolve_provider(
        provider=provider, api_key=api_key, base_url=base_url, model=model
    )

    if use_gemini:
        gem_model = resolved_model or default_gemini_model
        gem_base = resolved_base or "https://generativelanguage.googleapis.com/v1beta"

        def _call_gemini(messages: list[dict[str, Any]]) -> str:
            sys_parts: list[str] = []
            contents: list[dict[str, Any]] = []
            for msg in messages:
                role = str(msg.get("role", "user"))
                if role == "system":
                    sys_parts.append(str(msg.get("content", "")))
                    continue
                parts: list[dict[str, Any]] = []
                content = msg.get("content", "")
                if isinstance(content, str):
                    parts.append({"text": content})
                elif isinstance(content, list):
                    for item in content:
                        if item.get("type") == "text":
                            parts.append({"text": str(item.get("text", ""))})
                        elif item.get("type") == "image_b64":
                            parts.append(
                                {
                                    "inlineData": {
                                        "mimeType": str(item.get("mime_type", "image/png")),
                                        "data": str(item.get("data", "")),
                                    }
                                }
                            )
                contents.append({"role": "model" if role == "assistant" else "user", "parts": parts})
            gen_cfg: dict[str, Any] = {"temperature": temperature}
            if json_mode:
                gen_cfg["responseMimeType"] = "application/json"
            t_lvl = (thinking_level or os.environ.get("LLM_THINKING_LEVEL") or "").strip().upper()
            if t_lvl:
                gen_cfg["thinkingConfig"] = {"thinkingLevel": t_lvl}
            payload: dict[str, Any] = {"contents": contents, "generationConfig": gen_cfg}
            if sys_parts:
                payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(sys_parts)}]}
            url = f"{gem_base}/models/{gem_model}:generateContent?key={key}"
            data = _post_json(url, payload, {"Content-Type": "application/json", "User-Agent": user_agent}, timeout_s)
            parts = data["candidates"][0]["content"]["parts"]
            non_thought = [str(p["text"]) for p in parts if not p.get("thought") and "text" in p]
            return "\n".join(non_thought) if non_thought else str(parts[0]["text"])

        return _call_gemini

    oai_base = resolved_base or "https://api.openai.com/v1"
    oai_model = resolved_model or default_openai_model

    def _call_openai(messages: list[dict[str, Any]]) -> str:
        oai_msgs: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role", "user"))
            content = msg.get("content", "")
            if isinstance(content, list):
                parts: list[dict[str, Any]] = []
                for item in content:
                    if item.get("type") == "text":
                        parts.append({"type": "text", "text": str(item.get("text", ""))})
                    elif item.get("type") == "image_b64":
                        mime = str(item.get("mime_type", "image/png"))
                        parts.append(
                            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{item.get('data', '')}"}}
                        )
                oai_msgs.append({"role": role, "content": parts})
            else:
                oai_msgs.append({"role": role, "content": str(content)})
        payload: dict[str, Any] = {"model": oai_model, "temperature": temperature, "messages": oai_msgs}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": user_agent}
        data = _post_json(f"{oai_base}/chat/completions", payload, headers, timeout_s)
        return str(data["choices"][0]["message"]["content"])

    return _call_openai


def make_text_transport(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout_s: float = 90.0,
    user_agent: str = _DEFAULT_USER_AGENT,
) -> Callable[[list[dict[str, str]]], str]:
    """Create a text-only JSON-mode REST transport backed by ``make_multimodal_transport``."""
    transport = make_multimodal_transport(
        api_key=api_key,
        base_url=base_url,
        model=model,
        default_gemini_model="gemini-2.5-pro",
        default_openai_model="gpt-4o-mini",
        temperature=0.0,
        json_mode=True,
        timeout_s=timeout_s,
        user_agent=user_agent,
    )
    return transport  # type: ignore[return-value]


def make_vlm_image_transport(
    *,
    system_prompt: str,
    api_key: str,
    model: str,
    base_url: str | None = None,
    timeout: int = 90,
    user_agent: str = _DEFAULT_USER_AGENT,
) -> Callable[[bytes, str, dict[str, Any]], str]:
    """Create an image+JSON multimodal transport backed by ``make_multimodal_transport``."""
    transport = make_multimodal_transport(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=0.1,
        json_mode=False,
        timeout_s=float(timeout),
        user_agent=user_agent,
    )

    def _call(image_bytes: bytes, image_mime: str, payload_ctx: dict[str, Any]) -> str:
        prompt_text = json.dumps(payload_ctx, ensure_ascii=False)
        user_parts: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]
        if image_mime == "image/png":
            user_parts.append(
                {
                    "type": "image_b64",
                    "mime_type": image_mime,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            )
        else:
            user_parts.append(
                {"type": "text", "text": f"Rendered SVG:\n{image_bytes.decode('utf-8', errors='replace')[:12000]}"}
            )
        return transport(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_parts},
            ]
        )

    return _call
