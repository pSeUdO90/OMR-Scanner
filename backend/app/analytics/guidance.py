"""Approved guidance library and deterministic fallback.

The analytics engine calculates marks. This module only recommends an
intervention label and a short instruction. Unapproved AI text never
enters a published report.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

INTERVENTIONS = ("Consolidate", "Revise", "Correct", "Teacher support", "Timed Practice")
STATUSES = ("pending", "approved", "rejected")

# Phrases taken from the approved Student Report Template V1.0 visual master.
# They are reused whenever the same topic is flagged. Anything else uses rules.
SEED: dict[str, tuple[str, str]] = {
    "speed of travelling wave": ("Revise", "Wave-speed formulas; redo flagged numericals."),
    "cockroach": ("Revise", "NCERT anatomy, diagrams and organ systems."),
    "transverse and longitudinal waves": ("Teacher support", "Compare particle motion and wave direction."),
    "aldol condensation": ("Teacher support", "Alpha-hydrogen, mechanism and products."),
    "ph hydrolysis and buffers": ("Consolidate", "Redo skipped buffer and pH questions; time the retry."),
    "ph hydrolysis and buffers ": ("Consolidate", "Redo skipped buffer and pH questions; time the retry."),
    "fundamental mode and harmonics": ("Teacher support", "Practise fundamental frequencies and harmonics."),
    "standing waves in strings and organ pipes": ("Consolidate", "Review boundary conditions and frequency formulas."),
    "wave motion and superposition": ("Revise", "Retry {skips}; identify the concept needing review."),
    "vsepr theory": ("Teacher support", "Review shapes, lone pairs and bond angles."),
    "bod": ("Teacher support", "Review BOD and its link to water pollution."),
    "amines": ("Revise", "Retry {skips} and related NCERT questions."),
    "principle of superposition of waves": ("Teacher support", "Practise resultant displacement and interference."),
    "reflection of waves": ("Revise", "Compare fixed/free ends and phase changes."),
    "valence bond theory and hybridization": ("Correct", "Review orbital overlap, hybridization and geometry."),
    "molecular orbital theory mot": ("Teacher support", "Practise bond order and magnetic behaviour."),
    "molecular orbital theory": ("Teacher support", "Practise bond order and magnetic behaviour."),
    "aldehydes and ketones": ("Correct", "Review {wrongs} and the relevant reaction or property."),
    "diazonium salts": ("Correct", "Revise preparation, substitution and coupling."),
    "sewage treatment and biogas": ("Correct", "Review treatment stages and microbial roles."),
    "reduction clemmensen wolff kishner": ("Teacher support", "Compare reagents, conditions and products."),
    "porifera": ("Correct", "Review NCERT features, canal systems and examples."),
}


class GuidanceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=1, max_length=80)
    topic: str = Field(min_length=1, max_length=180)
    chapter: str = ""
    category: str = ""
    intervention: str
    guidance: str = Field(min_length=8, max_length=220)
    questions: list[str] = Field(default_factory=list)
    marks_gap: float | None = None

    @field_validator("intervention")
    @classmethod
    def known_intervention(cls, value: str) -> str:
        cleaned = value.strip()
        allowed = {item.lower(): item for item in INTERVENTIONS}
        if cleaned.lower() not in allowed:
            raise ValueError(f"Intervention must be one of: {', '.join(INTERVENTIONS)}.")
        return allowed[cleaned.lower()]

    @field_validator("guidance")
    @classmethod
    def no_identity(cls, value: str) -> str:
        text = " ".join(value.split())
        if _looks_like_identity(text):
            raise ValueError("Guidance must not contain a student name, roll number or exam identifier.")
        return text


class GuidancePacket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = 1
    source: str = "chatgpt"
    entries: list[GuidanceItem] = Field(min_length=1, max_length=200)


def topic_key(value: str) -> str:
    leaf = value.split("·")[-1].split("/")[-1]
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in leaf)
    return " ".join(cleaned.split())


def _looks_like_identity(text: str) -> bool:
    lowered = text.lower()
    if re.search(r"\broll\s*(no|number)?\s*[:#]?\s*\d{4,}\b", lowered):
        return True
    if re.search(r"\b\d{8,}\b", text):
        return True
    return False


def choose_label(category: str, *, correct_share: float | None, partial_strength: bool) -> str:
    """Rule-only label. Peer share below 40% asks for a teacher; it is not a diagnosis."""
    weak_peers = correct_share is not None and correct_share < 40
    if category == "wrong_only":
        return "Teacher support" if weak_peers else "Correct"
    if category == "skip_only" and partial_strength:
        return "Consolidate"
    if category == "skip_only":
        return "Teacher support" if weak_peers else "Revise"
    if weak_peers:
        return "Teacher support"
    return "Revise"


def rule_text(label: str, topic: str) -> str:
    name = topic.split("·")[-1].strip() or "this topic"
    if label == "Consolidate":
        return f"Redo skipped {name} questions; time the retry."
    if label == "Correct":
        return f"Review the wrong {name} answer and the relevant property."
    if label == "Teacher support":
        return f"Compare {name} with a teacher before the next test."
    if label == "Timed Practice":
        return f"Timed practice on {name} using the flagged questions."
    return f"Retry the flagged {name} questions and the related concept."


def resolve_guidance(
    *,
    topic: str,
    category: str,
    correct_share: float | None = None,
    partial_strength: bool = False,
    library: dict[str, tuple[str, str]] | None = None,
) -> tuple[str, str, str]:
    """Return label, instruction, source. Approved library, then the seed, then rules."""
    key = topic_key(topic)
    for source, table in (("approved", library or {}), ("library", SEED)):
        hit = table.get(key)
        if hit is None:
            for seed_key, value in table.items():
                if seed_key and (seed_key in key or key in seed_key):
                    hit = value
                    break
        if hit:
            return hit[0], hit[1], source
    label = choose_label(category, correct_share=correct_share, partial_strength=partial_strength)
    return label, rule_text(label, topic), "rule"


def export_missing(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Structured prompt packet. Student identifiers are not accepted as fields."""
    topics = []
    for row in rows:
        item = {
            "subject": str(row.get("subject") or ""),
            "chapter": str(row.get("chapter") or ""),
            "topic": str(row.get("topic") or ""),
            "category": str(row.get("category") or ""),
            "questions": list(row.get("questions") or []),
            "marks_gap": row.get("marks_gap"),
        }
        if not item["topic"]:
            continue
        topics.append(item)
    prompt = (
        "Write concise NEET revision guidance for each topic. "
        "Return JSON {\"version\":1,\"source\":\"chatgpt\",\"entries\":[{"
        "\"subject\",\"topic\",\"chapter\",\"category\",\"intervention\",\"guidance\"}]}. "
        "intervention must be one of Consolidate, Revise, Correct, Teacher support, Timed Practice. "
        "guidance is one sentence under 180 characters. Do not include student names, roll numbers, "
        "ranks or scores. Do not diagnose reasoning or confidence."
    )
    return {"version": 1, "topics": topics, "prompt": prompt}


def parse_import(payload: dict[str, Any]) -> GuidancePacket:
    if any(key in payload for key in ("student", "student_name", "roll_no", "sheet_id")):
        raise ValueError("Import packets must not contain student identifiers.")
    return GuidancePacket.model_validate(payload)


def load_approved(db) -> dict[str, tuple[str, str]]:
    """Approved rows only. Missing table or database errors fall back to the seed."""
    try:
        from ..analytics_models import AnalyticsGuidanceEntry

        rows = (
            db.query(AnalyticsGuidanceEntry)
            .filter(AnalyticsGuidanceEntry.status == "approved")
            .order_by(AnalyticsGuidanceEntry.id.asc())
            .all()
        )
    except Exception:
        return {}
    library: dict[str, tuple[str, str]] = {}
    for row in rows:
        library[topic_key(row.topic)] = (row.intervention, row.guidance)
    return library


def queue_entry(db, item: GuidanceItem, *, source: str, user_id: int | None, duplicate_of: int | None = None):
    from ..analytics_models import AnalyticsGuidanceEntry

    row = AnalyticsGuidanceEntry(
        subject_name=item.subject,
        chapter=item.chapter,
        topic=item.topic,
        topic_key=topic_key(item.topic),
        category=item.category,
        intervention=item.intervention,
        guidance=item.guidance,
        source=source,
        status="pending",
        provider=source,
        model="",
        duplicate_of=duplicate_of,
        author_user_id=user_id,
        created_at=datetime.now(),
    )
    db.add(row)
    return row


def suggest_with_ollama(topic: str, *, base_url: str = "http://127.0.0.1:11434", model: str = "qwen3.5:4b", timeout: float = 8.0) -> tuple[str, str] | None:
    """Optional local model. Returns None when Ollama is down or the reply is unusable."""
    import httpx

    prompt = (
        "Reply with one intervention word (Consolidate, Revise, Correct, Teacher support, Timed Practice) "
        f"then a semicolon and one short revision instruction for the NEET topic '{topic}'. "
        "No student names. No diagnosis."
    )
    try:
        response = httpx.post(
            f"{base_url.rstrip('/')}/api/generate",
            json={"model": model, "prompt": prompt, "stream": False},
            timeout=timeout,
        )
        response.raise_for_status()
        text = str(response.json().get("response") or "")
    except Exception:
        return None
    if ";" not in text:
        return None
    label, instruction = text.split(";", 1)
    label = label.strip()
    instruction = " ".join(instruction.split())[:220]
    allowed = {item.lower(): item for item in INTERVENTIONS}
    if label.lower() not in allowed or len(instruction) < 8 or _looks_like_identity(instruction):
        return None
    return allowed[label.lower()], instruction
