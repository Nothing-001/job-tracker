"""Discover → Rate: rate jobs Good / Maybe / No, see how well each way of ranking matches your ratings, and choose
the ranker (services/ranking.py)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..llm import LLM, get_llm
from ..models import JobPosting, User, utcnow
from ..ratelimit import limiter
from ..security import get_current_user
from ..services import ranking, semantic
from ..user_settings import get_user_settings, preferences_of
from .ai import ai_for
from .jobs import PostingOut, _out

router = APIRouter(prefix="/api", tags=["ranking"])
RANKERS = {"keywords": "Keywords", "meaning": "Keywords + meaning", "learned": "Learned from you"}


class RankingOut(BaseModel):
    ranker: Literal["keywords", "meaning", "learned"]
    labels: dict
    evaluation: dict
    learned_ready: bool
    learned_note: str
    model_trained_at: str | None
    meaning: dict  # {state, detail, busy}
    providers: dict | None  # the last comparison of AI providers
    compare: dict | None  # a comparison in progress


class LabelIn(BaseModel):
    label: int | None  # 2 good, 1 maybe, 0 no, None to clear


class RankerIn(BaseModel):
    ranker: Literal["keywords", "meaning", "learned"]


def _status(db: Session, user: User) -> RankingOut:
    prefs = preferences_of(db, user)
    us = get_user_settings(db, user)
    ready, note = ranking.readiness(ranking.examples(db, user))
    ev = ranking.evaluate(db, user, prefs)
    state = us.ranking or {}
    return RankingOut(
        ranker=prefs.ranker, labels=ev["labels"], evaluation=ev, learned_ready=ready, learned_note=note,
        model_trained_at=(state.get("model") or {}).get("trained_at"),
        meaning={**semantic.status(), "busy": ranking.meaning_busy(user.id)},
        providers=state.get("providers"), compare=ranking.compare_status(user.id),
    )


@router.get("/ranking", response_model=RankingOut)
def ranking_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    out = _status(db, user)
    db.commit()
    return out


@router.get("/ranking/next", response_model=PostingOut | None)
def next_to_rate(skip: str = Query("", max_length=4000), db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """A posting to rate next, or nothing when every posting is rated. skip: ids you passed over (comma-separated)."""
    ids = {int(x) for x in skip.split(",") if x.strip().isdigit()}
    p = ranking.next_to_rate(db, user, ids)
    return _out(p, preferences_of(db, user).level) if p else None


@router.post("/jobs/{posting_id}/label", response_model=PostingOut)
def label_posting(posting_id: int, body: LabelIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if body.label not in (None, ranking.GOOD, ranking.MAYBE, ranking.NO):
        raise HTTPException(422, "A rating is 2 (good), 1 (maybe), 0 (no) or empty.")
    p = db.get(JobPosting, posting_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "Posting not found")
    p.label, p.labeled_at = body.label, (utcnow() if body.label is not None else None)
    db.flush()
    prefs = preferences_of(db, user)
    if prefs.ranker == "learned":
        ranking.rescore_all(db, user, prefs)  # your newest rating counts straight away
    db.commit()
    return _out(p, prefs.level)


@router.put("/ranking/ranker", response_model=RankingOut)
def choose_ranker(body: RankerIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if body.ranker == "learned" and not ranking.readiness(ranking.examples(db, user))[0]:
        raise HTTPException(422, ranking.readiness(ranking.examples(db, user))[1])
    if body.ranker == "meaning" and semantic.status()["state"] != "ready":
        raise HTTPException(422, "The meaning model isn't ready yet: press Get the model first.")
    us = get_user_settings(db, user)
    prefs = preferences_of(db, user).model_copy(update={"ranker": body.ranker})
    us.preferences = prefs.model_dump()
    if body.ranker == "meaning":
        ranking.refresh_meaning(db, user)
    ranking.rescore_all(db, user, prefs)
    db.commit()
    return _status(db, user)


@router.post("/ranking/meaning", response_model=RankingOut)
def prepare_meaning(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Download the meaning model (once) and compute meaning scores for every posting, in the background."""
    if not semantic.packages_ok():
        raise HTTPException(422, semantic.status()["detail"])
    ranking.start_meaning(SessionLocal, user.id)
    return _status(db, user)


@router.post("/ranking/compare", response_model=RankingOut)
def compare_providers(db: Session = Depends(get_db), user: User = Depends(get_current_user), llm: LLM = Depends(get_llm)):
    """Score a few rated jobs with every AI provider, in the background (uses AI: limited to 6 a day)."""
    mine = ai_for(db, user, llm)
    if mine is None:
        raise HTTPException(403, "No AI is available to this account.")
    limiter.check(f"compare:{user.id}", 6, 86400)
    ranking.start_compare(SessionLocal, user.id, mine)
    return _status(db, user)
