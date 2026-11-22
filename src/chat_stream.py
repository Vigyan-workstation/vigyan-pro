"""
Vigyan Pro Workstation — Conversation Planner (v5.0.8)
Split from launch_desktop.py: cascade model routing, conversation-history
compression, and message text normalisation.
"""

import re
import sys
import logging
from typing import Dict, Any, List

logger = logging.getLogger("vigyan.desktop")


def select_cascade_model(requested_model: str, query: str = "", has_image: bool = False) -> Dict[str, Any]:
    """Sovereign Vigyan AI pure STEM execution router (v6.0.0).
    Routes between:
    - OLMoE 1-7B: Ultra-fast sparse compute (80+ tok/s)
    - 4B Daily: Gemma 4 E4B dense (Fast STEM & Symbolic Calculus)
    - 7B Production: Vigyan Gen 4 Flagship (Doctoral Proofs & Physical Science)
    - 12B Advanced: Gemma 4 12B dense (Deep Reasoning)
    - BioMed 7B: BioMistral Clinical
    - OLMo 2 7B: Open Science
    - 26B Frontier: Gemma 4 MoE (256k context)
    """
    req = (requested_model or "").strip().lower()

    if any(k in req for k in ("26b", "moe-26b")):
        return {
            "tier": 4,
            "model": "gemma:26b",
            "downgraded": False,
            "reason": "Gemma 4 26B-A4B Frontier MoE (256k Context & Full Textbooks)"
        }

    if any(k in req for k in ("12b", "advanced")):
        return {
            "tier": 3,
            "model": "gemma:12b",
            "downgraded": False,
            "reason": "Gemma 4 12B Advanced Engine (Deep Chain-of-Thought & Frontier Reasoning)"
        }

    if any(k in req for k in ("biomistral", "biomed")):
        return {
            "tier": 2,
            "model": "biomistral:7b",
            "downgraded": False,
            "reason": "BioMistral Medical & Clinical Reasoning Engine (7B)"
        }

    if any(k in req for k in ("olmo:7b", "olmo2:7b", "olmo-2")):
        return {
            "tier": 2,
            "model": "olmo:7b",
            "downgraded": False,
            "reason": "OLMo 2 Transparent Open Science Engine (7B)"
        }

    if any(k in req for k in ("olmoe", "1-7b")):
        return {
            "tier": 1,
            "model": "olmoe:1-7b",
            "downgraded": False,
            "reason": "OLMoE Ultra Speed MoE Engine (1B Active Compute, 80+ tok/s)"
        }

    if any(k in req for k in ("7b", "production", "vigyan")):
        return {
            "tier": 2,
            "model": "vigyan:7b",
            "downgraded": False,
            "reason": "Vigyan-7B Quad-Master Production Engine (Advanced Derivations & Engineering)"
        }

    return {
        "tier": 1,
        "model": "gemma:4b",
        "downgraded": False,
        "reason": "Gemma 4 E4B Daily Engine (Fast STEM & Symbolic Calculus)"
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
