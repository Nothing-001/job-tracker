"""How discovered jobs are ranked before (or without) an AI review, and how well each way does on your own ratings.

Three rankers (Preferences.ranker):
  keywords  the keyword score (matching.keyword_scores): how much of a posting's vocabulary your resume covers.
  meaning   60% keyword score + 40% meaning score: how close the posting's meaning is to your resume's
            (services/semantic.py), scaled so your 10th-percentile posting scores 0 and your 90th scores 100.
  learned   a logistic regression trained on your ratings (Discover → Rate: Good / Maybe / No) and on what you did
            (saved or added = good, dismissed = not, counted at half weight), over the features below.

The chosen ranker's score is stored on each posting as rank_score and used wherever a posting has no AI review
(matching.display_score): the order on Discover, what counts as a strong match, which postings the AI reviews.

evaluate() measures each ranker, and the AI's scores, against your ratings:
  precision@10  of your 10 top-scored rated postings, the share you rated Good.
  NDCG@10       the same top 10, with Good worth more than Maybe and a hit near the top worth more (1 = perfect).
  AUC           the chance a Good posting scores above a No posting (0.5 = a coin toss).
The learned ranker is measured by 5-fold cross-validation, so it is never graded on the ratings it learned from.
"""

from __future__ import annotations

import hashlib
import logging
import math
import random
import threading
import time
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .. import ai_models as M
from .. import prompts as P
from ..llm import LLM, LLMChain, LLMError, LLMLimitError
from ..models import JobPosting, User, utcnow
from ..textutil import tokens
from ..user_settings import Preferences, get_user_settings, preferences_of
from . import semantic
from .filters import canon_place, city_match, company_source
from .fit import over_level, stated_years
from .matching import AI_CAP_OVER_LEVEL, job_for_ai, pref_text, resume_text_for

log = logging.getLogger("uvicorn.error")
GOOD, MAYBE, NO = 2, 1, 0
FEATURES = ("keyword score", "meaning score", "has meaning score", "role in title", "company's own board",
            "freshness", "above your level", "in your city")
MIN_EACH = 8  # good and not-good examples the learned ranker needs
CV_MIN_EACH = 5  # what each cross-validation fold's training part needs, so it can be measured early
MEANING_WEIGHT = 0.4
ACTION_WEIGHT = 0.5
COMPARE_SIZE = 6  # rated postings each AI provider scores in a comparison


# ------------------------------------------------------------------ meaning scores
def _resume_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _posting_text(p: JobPosting) -> str:
    return f"{p.title}. {p.title}. {p.description or ''}"


def refresh_meaning(db: Session, user: User, postings: list[JobPosting] | None = None) -> int:
    """Compute meaning similarity for these postings (default: every posting lacking one, or all of them when the
    resume changed), and update the scale. Returns how many were computed; 0 when the model isn't ready."""
    if semantic.status()["state"] != "ready":
        return 0
    resume = resume_text_for(db, user)
    if not resume.strip():
        return 0
    us = get_user_settings(db, user)
    state = dict(us.ranking or {})
    changed = state.get("resume") != _resume_hash(resume)
    if postings is None or changed:
        q = select(JobPosting).where(JobPosting.user_id == user.id)
        if not changed:
            q = q.where(JobPosting.semantic_sim.is_(None))
        postings = list(db.scalars(q))
    done = 0
    for i in range(0, len(postings), 256):
        batch = postings[i:i + 256]
        for p, sim in zip(batch, semantic.similarities(resume, [_posting_text(p) for p in batch]), strict=True):
            p.semantic_sim = round(sim, 4)
        done += len(batch)
    db.flush()  # sessions here don't flush on their own before a query
    sims = sorted(s for s in db.scalars(select(JobPosting.semantic_sim).where(
        JobPosting.user_id == user.id, JobPosting.semantic_sim.is_not(None))) if s is not None)
    if len(sims) >= 10:
        state["scale"] = [sims[len(sims) // 10], sims[(len(sims) * 9) // 10]]
    state["resume"] = _resume_hash(resume)
    us.ranking = state
    db.flush()
    return done


def meaning_score(p: JobPosting, scale: list[float] | None) -> float | None:
    if p.semantic_sim is None or not scale or scale[1] <= scale[0]:
        return None
    return round(100 * min(1.0, max(0.0, (p.semantic_sim - scale[0]) / (scale[1] - scale[0]))), 1)


# ------------------------------------------------------------------ features and the learned model
class Context:
    """What features need from your settings, computed once per batch."""

    def __init__(self, prefs: Preferences, state: dict | None):
        self.prefs = prefs
        self.roles = [set(tokens(r)) for r in prefs.roles]
        self.places = [canon_place(x) for x in prefs.locations]
        self.scale = (state or {}).get("scale")
        self.now = utcnow()


def features(p: JobPosting, ctx: Context) -> list[float]:
    meaning = meaning_score(p, ctx.scale)
    title = set(tokens(p.title))
    seen = p.posted_at or p.fetched_at or ctx.now
    age = max(0.0, (ctx.now - seen).total_seconds() / 86400)
    return [
        p.keyword_score / 100,
        (meaning or 0.0) / 100,
        1.0 if meaning is not None else 0.0,
        1.0 if any(r and r <= title for r in ctx.roles) else 0.0,
        1.0 if company_source(p.source) else 0.0,
        math.exp(-age / 21),
        1.0 if over_level(stated_years(p.description), ctx.prefs.level) else 0.0,
        1.0 if city_match(p.location, ctx.places) else 0.0,
    ]


def _sigmoid(z):
    import numpy as np

    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def fit(rows: list[list[float]], ys: list[float], weights: list[float], l2: float = 1.0) -> dict:
    """L2-regularised logistic regression by Newton's method, on standardised features, with the two classes
    weighted equally overall. Returns the model as plain numbers (JSON-safe)."""
    import numpy as np

    x = np.asarray(rows, dtype=float)
    y = np.asarray(ys, dtype=float)
    w = np.asarray(weights, dtype=float)
    pos = w[y == 1].sum()
    neg = w[y == 0].sum()
    w = w * np.where(y == 1, (pos + neg) / (2 * pos), (pos + neg) / (2 * neg))
    mean = x.mean(axis=0)
    std = x.std(axis=0)
    std[std == 0] = 1
    xs = np.hstack([(x - mean) / std, np.ones((len(x), 1))])
    beta = np.zeros(xs.shape[1])
    reg = np.eye(xs.shape[1]) * l2
    reg[-1, -1] = 0  # the intercept isn't shrunk
    for _ in range(25):
        p = _sigmoid(xs @ beta)
        grad = xs.T @ (w * (p - y)) + reg @ beta
        hess = xs.T @ (xs * (w * p * (1 - p))[:, None]) + reg
        step = np.linalg.solve(hess + np.eye(len(beta)) * 1e-9, grad)
        beta -= step
        if np.abs(step).max() < 1e-6:
            break
    return {"mean": mean.tolist(), "std": std.tolist(), "beta": beta.tolist()}


def predict(model: dict, rows: list[list[float]]) -> list[float]:
    import numpy as np

    x = (np.asarray(rows, dtype=float) - np.asarray(model["mean"])) / np.asarray(model["std"])
    z = x @ np.asarray(model["beta"][:-1]) + model["beta"][-1]
    return [round(float(v) * 100, 1) for v in _sigmoid(z)]


def examples(db: Session, user: User) -> list[tuple[JobPosting, float, float, bool]]:
    """(posting, 1 good / 0 not, weight, from your rating) for training: your ratings (Maybe skipped), then your
    actions on postings you didn't rate."""
    out: list[tuple[JobPosting, float, float, bool]] = []
    rows = db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id,
        (JobPosting.label.is_not(None)) | (JobPosting.status.in_(["saved", "added", "dismissed"]))))
    for p in rows:
        if p.label is not None:
            if p.label != MAYBE:
                out.append((p, 1.0 if p.label == GOOD else 0.0, 1.0, True))
        elif p.status in ("saved", "added"):
            out.append((p, 1.0, ACTION_WEIGHT, False))
        elif p.status == "dismissed":
            out.append((p, 0.0, ACTION_WEIGHT, False))
    return out


def readiness(ex: list, need: int = MIN_EACH) -> tuple[bool, str]:
    good = sum(1 for _, y, _, _ in ex if y == 1)
    bad = len(ex) - good
    if good >= need and bad >= need:
        return True, f"Learns from {good} good and {bad} not-good examples."
    return False, (f"Needs at least {MIN_EACH} good and {MIN_EACH} not-good examples (rate jobs, or save and dismiss "
                   f"them); it has {good} and {bad}.")


def train(db: Session, user: User, prefs: Preferences | None = None) -> dict | None:
    """Fit the learned ranker on all your examples and keep it in your settings. None if there aren't enough."""
    prefs = prefs or preferences_of(db, user)
    us = get_user_settings(db, user)
    ex = examples(db, user)
    if not readiness(ex)[0]:
        return None
    ctx = Context(prefs, us.ranking)
    model = fit([features(p, ctx) for p, *_ in ex], [y for _, y, _, _ in ex], [w for _, _, w, _ in ex])
    model.update(trained_at=utcnow().isoformat(timespec="seconds"), examples=len(ex))
    us.ranking = {**(us.ranking or {}), "model": model}
    db.flush()
    return model


# ------------------------------------------------------------------ scoring postings with your ranker
def score(postings: list[JobPosting], prefs: Preferences, state: dict | None) -> None:
    """Set rank_score on these postings for your chosen ranker (None = the keyword score)."""
    ranker = prefs.ranker
    model = (state or {}).get("model")
    if ranker == "learned" and model:
        ctx = Context(prefs, state)
        for p, s in zip(postings, predict(model, [features(p, ctx) for p in postings]) if postings else [], strict=True):
            p.rank_score = s
        return
    scale = (state or {}).get("scale")
    for p in postings:
        meaning = meaning_score(p, scale) if ranker == "meaning" else None
        p.rank_score = None if meaning is None else round((1 - MEANING_WEIGHT) * p.keyword_score + MEANING_WEIGHT * meaning, 1)


def score_new(db: Session, user: User, prefs: Preferences, postings: list[JobPosting]) -> None:
    """Called for postings a check (or an alert email, or an import) just stored. Never fails the caller."""
    if not postings:
        return
    try:
        refresh_meaning(db, user, postings)
    except Exception:  # noqa: BLE001 - meaning scores are an extra; the check goes on without them
        log.exception("Meaning scores failed; continuing without them")
    score(postings, prefs, get_user_settings(db, user).ranking)
    db.flush()


def rescore_all(db: Session, user: User, prefs: Preferences | None = None) -> None:
    prefs = prefs or preferences_of(db, user)
    if prefs.ranker == "learned":
        train(db, user, prefs)
    postings = list(db.scalars(select(JobPosting).where(JobPosting.user_id == user.id)))
    score(postings, prefs, get_user_settings(db, user).ranking)
    db.flush()


# ------------------------------------------------------------------ measuring
def _lab(p: JobPosting) -> int:
    """The rating of a posting known to be rated."""
    return p.label if p.label is not None else MAYBE


def precision_at(scored: list[tuple[float, int]], k: int = 10) -> float:
    top = sorted(scored, key=lambda x: -x[0])[:k]
    return round(sum(1 for _, lab in top if lab == GOOD) / len(top), 3) if top else 0.0


def ndcg_at(scored: list[tuple[float, int]], k: int = 10) -> float:
    def dcg(labels):
        return sum((2 ** lab - 1) / math.log2(i + 2) for i, lab in enumerate(labels))

    ideal = dcg(sorted((lab for _, lab in scored), reverse=True)[:k])
    got = dcg([lab for _, lab in sorted(scored, key=lambda x: -x[0])[:k]])
    return round(got / ideal, 3) if ideal else 0.0


def auc(scored: list[tuple[float, int]]) -> float | None:
    good = [s for s, lab in scored if lab == GOOD]
    bad = [s for s, lab in scored if lab == NO]
    if not good or not bad:
        return None
    wins = sum(1.0 if g > b else 0.5 if g == b else 0.0 for g in good for b in bad)
    return round(wins / (len(good) * len(bad)), 3)


def _metrics(name: str, label: str, scored: list[tuple[float, int]]) -> dict:
    return {"name": name, "label": label, "n": len(scored), "precision_at_10": precision_at(scored),
            "ndcg_at_10": ndcg_at(scored), "auc": auc(scored)}


def cross_validated(db: Session, user: User, prefs: Preferences, ctx: Context, folds: int = 5,
                    rated: list[JobPosting] | None = None) -> list[tuple[float, int]]:
    """Learned-ranker scores for your rated postings, each predicted by a model trained without that posting's
    rating (its fold held out)."""
    ex = examples(db, user)
    rated = rated if rated is not None else [p for p, _, _, own in ex if own]
    if not rated:
        return []
    order = sorted(rated, key=lambda p: hashlib.sha256(str(p.id).encode()).digest())  # fixed but shuffled
    out = []
    for f in range(folds):
        held = {p.id for i, p in enumerate(order) if i % folds == f}
        train_ex = [e for e in ex if e[0].id not in held]
        if not readiness(train_ex, need=CV_MIN_EACH)[0] or not held:
            continue
        model = fit([features(p, ctx) for p, *_ in train_ex], [y for _, y, _, _ in train_ex], [w for _, _, w, _ in train_ex])
        test = [p for p in order if p.id in held]
        out += list(zip(predict(model, [features(p, ctx) for p in test]), [_lab(p) for p in test], strict=True))
    return out


def evaluate(db: Session, user: User, prefs: Preferences | None = None) -> dict:
    prefs = prefs or preferences_of(db, user)
    us = get_user_settings(db, user)
    rated = list(db.scalars(select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.label.is_not(None))))
    counts = {"good": sum(p.label == GOOD for p in rated), "maybe": sum(p.label == MAYBE for p in rated),
              "no": sum(p.label == NO for p in rated)}
    out: dict[str, Any] = {"labels": counts, "metrics": [], "random_precision": None}
    if len(rated) < 10 or counts["good"] < 2 or counts["no"] < 2:
        out["note"] = "Rate at least 10 jobs, with 2 or more Good and 2 or more No, to see the numbers."
        return out
    ctx = Context(prefs, us.ranking)
    out["random_precision"] = round(counts["good"] / len(rated), 3)
    out["metrics"].append(_metrics("keywords", "Keywords", [(p.keyword_score, _lab(p)) for p in rated]))
    scale = (us.ranking or {}).get("scale")
    with_meaning = [(p, meaning_score(p, scale)) for p in rated]
    if all(m is not None for _, m in with_meaning):
        out["metrics"].append(_metrics("meaning", "Keywords + meaning", [
            ((1 - MEANING_WEIGHT) * p.keyword_score + MEANING_WEIGHT * (m or 0.0), _lab(p)) for p, m in with_meaning]))
        out["metrics"].append(_metrics("meaning-only", "Meaning alone", [(m or 0.0, _lab(p)) for p, m in with_meaning]))
    learned = cross_validated(db, user, prefs, ctx, rated=[p for p in rated if p.label != MAYBE])
    if learned:
        out["metrics"].append(_metrics("learned", "Learned from you (cross-validated)", learned))
    with_ai = [(float(p.ai_score), _lab(p)) for p in rated if p.ai_score is not None]
    if len(with_ai) >= 5:
        out["metrics"].append(_metrics("ai", f"AI review ({len(with_ai)} of {len(rated)} rated were reviewed)", with_ai))
    return out


def next_to_rate(db: Session, user: User, skip: set[int]) -> JobPosting | None:
    """An unrated posting, alternating between high, middle and low scores so your ratings cover the whole range
    (rating only the top would make every ranker look alike)."""
    done = db.scalar(select(func.count()).where(JobPosting.user_id == user.id, JobPosting.label.is_not(None))) or 0
    rows = db.execute(select(JobPosting.id, JobPosting.keyword_score, JobPosting.rank_score).where(
        JobPosting.user_id == user.id, JobPosting.label.is_(None), JobPosting.status != "expired")).all()
    rows = [r for r in rows if r.id not in skip]
    if not rows:
        return None
    bands = ([r for r in rows if (r.rank_score or r.keyword_score) >= 60],
             [r for r in rows if 30 <= (r.rank_score or r.keyword_score) < 60],
             [r for r in rows if (r.rank_score or r.keyword_score) < 30])
    for b in (bands[done % 3], *bands):
        if b:
            return db.get(JobPosting, random.choice(b).id)
    return None


# ------------------------------------------------------------------ comparing AI providers
_compare: dict[int, dict] = {}
_compare_guard = threading.Lock()


def compare_status(user_id: int) -> dict | None:
    with _compare_guard:
        return dict(_compare[user_id]) if user_id in _compare else None


def _members(llm: LLM) -> list:
    return list(llm.members) if isinstance(llm, LLMChain) else [llm]


def _spearman(a: list[float], b: list[float]) -> float | None:
    import numpy as np

    if len(a) < 3:
        return None

    def ranks(v):
        order = np.argsort(v, kind="stable")
        r = np.empty(len(v))
        r[order] = np.arange(len(v))
        vals = np.asarray(v)
        for x in set(v):  # ties share their average rank
            r[vals == x] = r[vals == x].mean()
        return r

    ra, rb = ranks(a), ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return None
    return round(float(np.corrcoef(ra, rb)[0, 1]), 3)


def _score_with(provider, jobs: list[JobPosting], resume: str, prefs: Preferences, batch: int) -> dict[int, int]:
    out = {}
    for i in range(0, len(jobs), batch):
        part = jobs[i:i + batch]
        prompt = P.match_prompt(resume, pref_text(prefs), [job_for_ai(p) for p in part])
        for attempt in range(2):
            try:
                raw = provider.complete_json(P.BASE_SYSTEM, prompt, P.MATCH_SCHEMA, task="compare")
                break
            except LLMLimitError as e:
                if attempt or e.until - time.time() > 90:
                    raise
                time.sleep(max(1.0, e.until - time.time()))
        items = M.MatchOut.model_validate(raw).jobs
        for item in items:
            if item.id.isdigit() and int(item.id) in {p.id for p in part}:
                p = next(x for x in part if x.id == int(item.id))
                capped = over_level(stated_years(p.description), prefs.level)
                out[p.id] = min(item.score, AI_CAP_OVER_LEVEL) if capped else item.score
    return out


def compare_providers(db: Session, user: User, llm: LLM, size: int = COMPARE_SIZE) -> dict:
    """Score the same rated postings with every AI provider that can answer now, and report how far each lands
    from the main one and from your ratings."""
    prefs = preferences_of(db, user)
    resume = resume_text_for(db, user)
    rated = list(db.scalars(select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.label.is_not(None))))
    good = [p for p in rated if p.label == GOOD]
    rest = [p for p in rated if p.label != GOOD]
    random.Random(user.id).shuffle(good)
    random.Random(user.id + 1).shuffle(rest)
    jobs = (good[: size // 2] + rest)[:size]
    jobs = jobs if len(jobs) >= 3 else []
    report: dict[str, Any] = {"at": utcnow().isoformat(timespec="seconds"), "postings": len(jobs), "providers": []}
    if not jobs:
        report["note"] = "Rate at least 3 jobs first."
        return report
    first: dict[int, int] | None = None
    for i, m in enumerate(_members(llm)):
        row: dict[str, Any] = {"name": m.name, "label": getattr(m, "label", m.name)}
        started = time.monotonic()
        try:
            if not m.status()[0]:
                raise LLMError(m.status()[1])
            scores = _score_with(m, jobs, resume, prefs, batch=6 if i == 0 else 2)
        except (LLMError, ValueError) as e:
            row["error"] = str(e)[:300]
            report["providers"].append(row)
            continue
        row["seconds"] = round(time.monotonic() - started, 1)
        row["scored"] = len(scores)
        labeled = [(float(scores[p.id]), _lab(p)) for p in jobs if p.id in scores]
        row.update(precision=precision_at(labeled, k=max(1, len(labeled) // 2)) if labeled else None, auc=auc(labeled))
        if first is None:
            first = scores
        else:
            both = [pid for pid in scores if pid in first]
            row["mean_gap"] = round(sum(abs(scores[x] - first[x]) for x in both) / len(both), 1) if both else None
            row["rank_agreement"] = _spearman([first[x] for x in both], [scores[x] for x in both])
        report["providers"].append(row)
        _set_compare(user.id, state="running", detail=f"Scored with {m.label}")
    us = get_user_settings(db, user)
    us.ranking = {**(us.ranking or {}), "providers": report}
    db.commit()
    return report


def _set_compare(user_id: int, **kw) -> None:
    with _compare_guard:
        _compare.setdefault(user_id, {}).update(kw)


def start_compare(factory: sessionmaker, user_id: int, llm: LLM) -> dict:
    with _compare_guard:
        if _compare.get(user_id, {}).get("state") == "running":
            return dict(_compare[user_id])
        _compare[user_id] = {"state": "running", "detail": "Starting", "started": datetime.now().isoformat()}

    def job():
        with factory() as db:
            try:
                compare_providers(db, db.get(User, user_id), llm)
                _set_compare(user_id, state="done", detail="")
            except Exception as e:  # noqa: BLE001 - reported to the page
                log.exception("Comparing AI providers failed")
                _set_compare(user_id, state="error", detail=str(e)[:300])

    threading.Thread(target=job, name=f"compare-{user_id}", daemon=True).start()
    return compare_status(user_id) or {}


# ------------------------------------------------------------------ getting the model
_meaning_job: dict[int, threading.Thread] = {}


def start_meaning(factory: sessionmaker, user_id: int) -> None:
    """Download the model if needed, then compute meaning scores for every posting, in the background."""
    t = _meaning_job.get(user_id)
    if t and t.is_alive():
        return

    def job():
        try:
            if semantic.status()["state"] in ("missing", "error"):
                semantic.download()
            with factory() as db:
                user = db.get(User, user_id)
                refresh_meaning(db, user)
                rescore_all(db, user)
                db.commit()
        except Exception:  # noqa: BLE001 - shown through semantic.status()
            log.exception("Preparing meaning scores failed")

    _meaning_job[user_id] = threading.Thread(target=job, name=f"meaning-{user_id}", daemon=True)
    _meaning_job[user_id].start()


def meaning_busy(user_id: int) -> bool:
    t = _meaning_job.get(user_id)
    return bool(t and t.is_alive())
