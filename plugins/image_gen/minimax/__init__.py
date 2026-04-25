"""MiniMax image generation backend.

Exposes MiniMax's ``image-01`` model via the :class:`ImageGenProvider`
interface. MiniMax supports ``MINIMAX_API_KEY`` (international) and
``MINIMAX_CN_API_KEY`` (China region) — the same credentials already used
for text/TTS in Hermes, so no new secrets are needed.

Model selection (precedence):
1. ``MINIMAX_IMAGE_MODEL`` env var
2. ``image_gen.minimax.model`` in ``config.yaml``
3. ``image_gen.model`` in ``config.yaml`` (when it matches one of our IDs)
4. :data:`DEFAULT_MODEL` — ``image-01-standard``

Aspect ratio mapping (MiniMax → internal):
- ``landscape`` → ``16:9``
- ``square``   → ``1:1``
- ``portrait`` → ``9:16``
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from agent.image_gen_provider import (
    DEFAULT_ASPECT_RATIO,
    ImageGenProvider,
    error_response,
    resolve_aspect_ratio,
    save_b64_image,
    success_response,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Model catalog
# ---------------------------------------------------------------------------

API_MODEL = "image-01"

_MODELS: Dict[str, Dict[str, Any]] = {
    "image-01-standard": {
        "display": "Image 01 (Standard)",
        "speed": "~15s",
        "strengths": "Balanced quality and speed — default",
    },
    "image-01-live": {
        "display": "Image 01 (Live)",
        "speed": "~30s",
        "strengths": "Higher fidelity, stronger prompt adherence",
    },
}

DEFAULT_MODEL = "image-01-standard"

_ASPECT_RATIO_MAP: Dict[str, str] = {
    "landscape": "16:9",
    "square": "1:1",
    "portrait": "9:16",
}


def _load_minimax_config() -> Dict[str, Any]:
    """Read ``image_gen`` section from config.yaml (returns {} on any failure)."""
    try:
        from hermes_cli.config import load_config

        cfg = load_config()
        section = cfg.get("image_gen") if isinstance(cfg, dict) else None
        return section if isinstance(section, dict) else {}
    except Exception as exc:
        logger.debug("Could not load image_gen config: %s", exc)
        return {}


def _resolve_api_key() -> Optional[str]:
    """Return the MiniMax API key to use, checking both international and CN env vars."""
    return os.environ.get("MINIMAX_API_KEY") or os.environ.get("MINIMAX_CN_API_KEY")


def _resolve_model() -> Tuple[str, Dict[str, Any]]:
    """Decide which model tier to use and return ``(model_id, meta)``."""
    env_override = os.environ.get("MINIMAX_IMAGE_MODEL")
    if env_override and env_override in _MODELS:
        return env_override, _MODELS[env_override]

    cfg = _load_minimax_config()
    minimax_cfg = cfg.get("minimax") if isinstance(cfg.get("minimax"), dict) else {}
    candidate: Optional[str] = None
    if isinstance(minimax_cfg, dict):
        value = minimax_cfg.get("model")
        if isinstance(value, str) and value in _MODELS:
            candidate = value
    if candidate is None:
        top = cfg.get("model")
        if isinstance(top, str) and top in _MODELS:
            candidate = top

    if candidate is not None:
        return candidate, _MODELS[candidate]

    return DEFAULT_MODEL, _MODELS[DEFAULT_MODEL]


def _resolve_api_base() -> str:
    """Return the MiniMax API base URL, checking env var then falling back."""
    return os.environ.get("MINIMAX_BASE_URL", "https://api.minimax.io")


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------


class MiniMaxImageGenProvider(ImageGenProvider):
    """MiniMax ``image-01`` backend for Hermes image generation."""

    @property
    def name(self) -> str:
        return "minimax"

    @property
    def display_name(self) -> str:
        return "MiniMax"

    def is_available(self) -> bool:
        return _resolve_api_key() is not None

    def list_models(self) -> List[Dict[str, Any]]:
        return [
            {
                "id": model_id,
                "display": meta["display"],
                "speed": meta["speed"],
                "strengths": meta["strengths"],
                "price": "varies",
            }
            for model_id, meta in _MODELS.items()
        ]

    def default_model(self) -> Optional[str]:
        return DEFAULT_MODEL

    def get_setup_schema(self) -> Dict[str, Any]:
        return {
            "name": "MiniMax",
            "badge": "paid",
            "tag": "image-01 model — same API key as text/TTS",
            "env_vars": [
                {
                    "key": "MINIMAX_API_KEY",
                    "prompt": "MiniMax API key (international)",
                    "url": "https://platform.minimaxi.com/user-center/basic-information",
                },
            ],
        }

    def generate(
        self,
        prompt: str,
        aspect_ratio: str = DEFAULT_ASPECT_RATIO,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        prompt = (prompt or "").strip()
        aspect = resolve_aspect_ratio(aspect_ratio)

        if not prompt:
            return error_response(
                error="Prompt is required and must be a non-empty string",
                error_type="invalid_argument",
                provider="minimax",
                aspect_ratio=aspect,
            )

        api_key = _resolve_api_key()
        if not api_key:
            return error_response(
                error=(
                    "MINIMAX_API_KEY (or MINIMAX_CN_API_KEY) not set. "
                    "Run `hermes tools` → Image Generation → MiniMax to configure, "
                    "or add the key to your environment."
                ),
                error_type="auth_required",
                provider="minimax",
                aspect_ratio=aspect,
            )

        tier_id, meta = _resolve_model()
        mini_aspect = _ASPECT_RATIO_MAP.get(aspect, "1:1")

        import base64
        import json
        import urllib.request

        url = f"{_resolve_api_base()}/v1/image_generation"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": API_MODEL,
            "prompt": prompt,
            "aspect_ratio": mini_aspect,
            "response_format": "base64",
            "n": 1,
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            logger.debug("MiniMax HTTP error: %s — body: %s", exc.code, body)
            return error_response(
                error=f"MiniMax API error {exc.code}: {body[:500]}",
                error_type="api_error",
                provider="minimax",
                model=tier_id,
                prompt=prompt,
                aspect_ratio=aspect,
            )
        except Exception as exc:
            logger.debug("MiniMax image generation failed", exc_info=True)
            return error_response(
                error=f"MiniMax image generation failed: {exc}",
                error_type="api_error",
                provider="minimax",
                model=tier_id,
                prompt=prompt,
                aspect_ratio=aspect,
            )

        base_resp = data.get("base_resp", {})
        if base_resp.get("status_code", 0) != 0:
            return error_response(
                error=f"MiniMax API error: {base_resp.get('status_msg', 'unknown error')}",
                error_type="api_error",
                provider="minimax",
                model=tier_id,
                prompt=prompt,
                aspect_ratio=aspect,
            )

        images = data.get("data", {})
        b64_images = images.get("image_base64s") or images.get("image_urls", [])
        if not b64_images:
            return error_response(
                error="MiniMax returned no image data",
                error_type="empty_response",
                provider="minimax",
                model=tier_id,
                prompt=prompt,
                aspect_ratio=aspect,
            )

        b64 = b64_images[0]

        # If it's a URL not base64, save it directly
        if b64.startswith("http"):
            extra = {"image_url": b64, "aspect_ratio": mini_aspect}
            return success_response(
                image=b64,
                model=tier_id,
                prompt=prompt,
                aspect_ratio=aspect,
                provider="minimax",
                extra=extra,
            )

        # Otherwise it's base64 — decode and save to cache
        try:
            saved_path = save_b64_image(b64, prefix=f"minimax_{tier_id}")
        except Exception as exc:
            return error_response(
                error=f"Could not save image to cache: {exc}",
                error_type="io_error",
                provider="minimax",
                model=tier_id,
                prompt=prompt,
                aspect_ratio=aspect,
            )

        extra = {"aspect_ratio": mini_aspect}
        return success_response(
            image=str(saved_path),
            model=tier_id,
            prompt=prompt,
            aspect_ratio=aspect,
            provider="minimax",
            extra=extra,
        )


# ---------------------------------------------------------------------------
# Plugin entry point
# ---------------------------------------------------------------------------


def register(ctx) -> None:
    """Plugin entry point — wire ``MiniMaxImageGenProvider`` into the registry."""
    ctx.register_image_gen_provider(MiniMaxImageGenProvider())
