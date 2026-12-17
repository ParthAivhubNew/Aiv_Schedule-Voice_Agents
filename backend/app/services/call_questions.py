"""The questions people asked on calls, grouped across calls: what prospects keep asking, so scripts and emails can answer it first.
Only the other person's own words are used; nothing is guessed or summarised by AI."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import CallLog
from app.services.connections import their_lines

_SENTENCE = re.compile(r"[^.?!]*\?")
_FILLER = re.compile(r"^(?:(?:so|and|but|well|okay|ok|right|um+|uh+|yeah|yes|no|sorry|hi|hello)[\s,]+)+", re.I)
_SKIP = {"hello?", "sorry?", "what?", "pardon?", "who is this?", "who's this?", "hello, who is this?", "can you hear me?"}
TOPICS = [
    ("Price", r"\b(price|cost|how much|fee|charge|expensive|cheap|quote)\b"),
    ("How it works", r"\b(how does|how do|how would|work with|set ?up|integrate)\b"),
    ("Who you are", r"\b(who are you|which company|where are you|how did you get)\b"),
    ("Timing", r"\b(when|how long|start|deadline|contract length)\b"),
    ("Proof", r"\b(reference|case stud|customers|clients|reviews|example)\b"),
]


def questions_in(text: str) -> List[str]:
    out = []
    for q in _SENTENCE.findall(text or ""):
        q = _FILLER.sub("", " ".join(q.split())).strip(" ,")
        if len(q.split()) >= 3 and q.lower() not in _SKIP:
            out.append(q[0].upper() + q[1:])
    return out


def key_of(q: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", "", q.lower()).split())


def topic_of(q: str) -> str:
    return next((name for name, rx in TOPICS if re.search(rx, q, re.I)), "Other")


def group(transcripts: List[List[Any]]) -> List[Dict[str, Any]]:
    seen: Dict[str, Dict[str, Any]] = {}
    for t in transcripts:
        for q in {key_of(x): x for line in their_lines(t) for x in questions_in(line)}.items():
            item = seen.setdefault(q[0], {"question": q[1], "calls": 0, "topic": topic_of(q[1])})
            item["calls"] += 1
    return sorted(seen.values(), key=lambda x: (-x["calls"], x["question"]))


async def asked(db: AsyncSession, days: int = 90, limit: int = 50) -> Dict[str, Any]:
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 365)))
    rows = (await db.execute(select(CallLog.transcript).where(CallLog.created_at >= since).order_by(CallLog.created_at.desc()).limit(2000))).scalars().all()
    items = group([r or [] for r in rows])
    topics: Dict[str, int] = {}
    for x in items:
        topics[x["topic"]] = topics.get(x["topic"], 0) + x["calls"]
    return {"calls": len(rows), "questions": items[:limit], "topics": sorted(({"topic": k, "calls": v} for k, v in topics.items()), key=lambda x: -x["calls"]), "days": days}
