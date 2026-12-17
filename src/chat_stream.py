"""
Vigyan Pro Workstation — Conversation Planner (v6.0.0)
Split from launch_desktop.py: cascade model routing, conversation-history
compression, and message text normalisation.
"""

import re
import sys
import logging
from typing import Dict, Any, List

logger = logging.getLogger("vigyan.desktop")


def select_cascade_model(requested_model: str, query: str = "", has_image: bool = False) -> Dict[str, Any]:
    """Sovereign Vigyan AI pure STEM execution router (v6.0.0 — 3-Model 4-bit Fleet).
    Routes between:
    - jigyassa:2b (Jigyassa 2B 4-bit): Ultra-fast low-RAM STEM & symbolic CAS (default text/STEM)
    - gemma:e4b (Gemma 4 E4B 4-bit): Daily engineering & multimodal STEM
    - vigyan:7b (Vigyan 7B STEM 4-bit): Doctoral proofs & physical engineering
    """
    req = (requested_model or "").strip().lower()

    if any(k in req for k in ("7b", "vigyan")):
        return {
            "tier": 3,
            "model": "vigyan:7b",
            "filename": "vigyan-7b-stem-q4_k_m.gguf",
            "downgraded": False,
            "reason": "Vigyan Gen 4 STEM (7B 4-bit) — Doctoral Proofs & Physical Engineering"
        }

    if has_image or any(k in req for k in ("e4b", "4b", "gemma4")):
        return {
            "tier": 2,
            "model": "gemma:e4b",
            "filename": "gemma-4-E4B-it-IQ4_XS.gguf",
            "downgraded": False,
            "reason": "Gemma 4 E4B (Unsloth 4-bit IQ4_XS, 4.72 GB) — Multimodal STEM"
        }

    if any(k in req for k in ("e2b",)):
        return {
            "tier": 1,
            "model": "gemma:e2b",
            "filename": "gemma-4-E2B-it-IQ4_XS.gguf",
            "downgraded": False,
            "reason": "Gemma 4 E2B (Unsloth 4-bit IQ4_XS, 2.98 GB) — Lightweight STEM"
        }

    return {
        "tier": 1,
        "model": "gemma:e2b",
        "filename": "gemma-4-E2B-it-IQ4_XS.gguf",
        "downgraded": False,
        "reason": "Gemma 4 E2B (Unsloth 4-bit IQ4_XS, 2.98 GB) — Lightweight STEM"
    }
def _extract_text_content(content: Any) -> str:
    """Extract string text from string or multimodal list content."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, str):
                parts.append(item)
        return " ".join(parts)
    return str(content or "")
def compress_conversation_history(messages: List[Dict[str, Any]], max_tokens_est: int = 2048) -> List[Dict[str, Any]]:
    """
    Sliding Window + Micro-Summary Compressor.
    Preserves system axioms & original user goal, condenses intermediate turns into
    a compact bulleted memory summary, and streams the latest 4 turns verbatim.
    Prevents overflowing the context budget on long sessions while retaining depth.
    Safely handles multimodal messages with image attachments.
    """
    if not messages or len(messages) <= 5:
        return messages

    total_chars = sum(len(_extract_text_content(m.get("content", ""))) for m in messages)
    if total_chars < max_tokens_est * 4:
        return messages

    system_msg = messages[0] if messages[0].get("role") == "system" else None
    rest = messages[1:] if system_msg else messages

    if len(rest) <= 4:
        return messages

    initial_turn = rest[0]
    latest_turns = rest[-4:]
    middle_turns = rest[1:-4]

    bullets = []
    for m in middle_turns:
        role = m.get("role", "user")
        snippet = _extract_text_content(m.get("content", "")).strip()[:70].replace("\n", " ")
        if snippet:
            bullets.append(f"{role.capitalize()}: {snippet}...")

    summary_text = "[Conversation Memory Summary]: " + "; ".join(bullets[:5])
    summary_msg = {"role": "system", "content": summary_text}

    compressed = []
    if system_msg:
        compressed.append(system_msg)
    compressed.append(initial_turn)
    compressed.append(summary_msg)
    compressed.extend(latest_turns)
    return compressed
