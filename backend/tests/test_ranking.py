"""Ranking: your ratings, the three rankers, the numbers that compare them, the meaning model and the AI comparison."""

import json
from datetime import timedelta

import httpx
import numpy as np
import pytest

from app.models import JobPosting, ResumeVersion, User, utcnow
from app.services import ranking, semantic
from app.services.matching import display_score
from app.user_settings import preferences_of

from .conftest import register


# ------------------------------------------------------------------ the measures
def test_precision_ndcg_and_auc_on_known_rankings():
    perfect = [(90, 2), (80, 2), (50, 1), (20, 0), (10, 0)]
    backwards = [(10, 2), (20, 2), (50, 1), (80, 0), (90, 0)]
    assert ranking.precision_at(perfect, k=2) == 1.0 and ranking.precision_at(backwards, k=2) == 0.0
    assert ranking.ndcg_at(perfect) == 1.0 and ranking.ndcg_at(backwards) < 0.6
    assert ranking.auc(perfect) == 1.0 and ranking.auc(backwards) == 0.0
    assert ranking.auc([(50, 2), (50, 0)]) == 0.5 and ranking.auc([(50, 2)]) is None


def test_logistic_regression_learns_which_feature_matters():
    rng = np.random.default_rng(0)
    rows, ys = [], []
    for _ in range(200):
        signal, noise = rng.random(), rng.random()
        rows.append([signal, noise])
        ys.append(1.0 if signal + 0.1 * rng.standard_normal() > 0.5 else 0.0)
    model = ranking.fit(rows, ys, [1.0] * len(ys))
    assert abs(model["beta"][0]) > 5 * abs(model["beta"][1])  # the signal, not the noise
    high, low = ranking.predict(model, [[0.9, 0.5], [0.1, 0.5]])
    assert high > 80 > 20 > low


# ------------------------------------------------------------------ rating and choosing a ranker
@pytest.fixture
def jobs(client, db):
    """An account with 30 postings whose keyword scores partly predict how you'd rate them."""
    h = register(client)
    uid = db.query(User).one().id
    db.add(ResumeVersion(user_id=uid, name="Main", content="Python machine learning PyTorch backend APIs"))
    made = []
    for i in range(30):
        good = i % 2 == 0
        p = JobPosting(user_id=uid, source="lever:acme" if good else "adzuna", dedupe_key=f"k{i}",
                       title="Machine Learning Engineer" if good else "Sales Associate", company=f"Co{i}",
                       location="Noida" if good else "Mumbai", description="Python PyTorch" if good else "Cold calling",
                       keyword_score=(60 if good else 40) + (i % 5) * 4, fetched_at=utcnow() - timedelta(days=i % 7))
        db.add(p)
        made.append(p)
    db.commit()
    return h, uid, made


def test_rating_jobs_unlocks_the_numbers_and_the_learned_ranker(client, db, jobs):
    h, uid, made = jobs
    status = client.get("/api/ranking", headers=h).json()
    assert status["evaluation"]["metrics"] == [] and "Rate at least 10" in status["evaluation"]["note"]
    assert status["learned_ready"] is False
    assert client.put("/api/ranking/ranker", json={"ranker": "learned"}, headers=h).status_code == 422
    for i, p in enumerate(made[:20]):
        r = client.post(f"/api/jobs/{p.id}/label", json={"label": 2 if i % 2 == 0 else 0}, headers=h)
        assert r.status_code == 200 and r.json()["label"] in (0, 2)
    status = client.get("/api/ranking", headers=h).json()
    names = {m["name"]: m for m in status["evaluation"]["metrics"]}
    assert {"keywords", "learned"} <= set(names) and status["learned_ready"]
    assert names["keywords"]["auc"] == 1.0 and status["evaluation"]["random_precision"] == 0.5
    chosen = client.put("/api/ranking/ranker", json={"ranker": "learned"}, headers=h).json()
    assert chosen["ranker"] == "learned" and chosen["model_trained_at"]
    db.expire_all()
    good, bad = db.get(JobPosting, made[0].id), db.get(JobPosting, made[1].id)
    assert good.rank_score > 70 > 30 > bad.rank_score  # the learned score, 0-100
    assert display_score(good, preferences_of(db, db.get(User, uid))) == good.rank_score  # shown where there's no AI review
    back = client.put("/api/ranking/ranker", json={"ranker": "keywords"}, headers=h).json()
    db.expire_all()
    assert back["ranker"] == "keywords" and db.get(JobPosting, made[0].id).rank_score is None
    assert client.post(f"/api/jobs/{made[0].id}/label", json={"label": 5}, headers=h).status_code == 422


def test_actions_count_as_half_weight_examples(db, jobs):
    _, uid, made = jobs
    user = db.get(User, uid)
    for p in made[:6]:
        p.status = "saved" if p.keyword_score >= 60 else "dismissed"
    made[6].label = ranking.MAYBE  # maybe is left out
    db.commit()
    ex = ranking.examples(db, user)
    assert len(ex) == 6 and all(w == ranking.ACTION_WEIGHT for _, _, w, _ in ex)


def test_jobs_to_rate_cover_high_middle_and_low_scores(client, db, jobs):
    h, _, made = jobs
    for p in made:
        p.keyword_score = {0: 80.0, 1: 45.0, 2: 10.0}[p.id % 3]
    db.commit()
    seen, skip = [], []
    for _ in range(6):
        nxt = client.get("/api/ranking/next", params={"skip": ",".join(map(str, skip))}, headers=h).json()
        seen.append(nxt["keyword_score"])
        client.post(f"/api/jobs/{nxt['id']}/label", json={"label": 1}, headers=h)
    assert sorted(set(seen)) == [10.0, 45.0, 80.0]


# ------------------------------------------------------------------ the meaning model
def _tiny_model(where):
    """A Model2Vec-shaped model with a few word pieces: python and pytorch close together, sales far away. Its
    tokenizer.json has the same layout as the real model's: BERT's normalizer and pre-tokenizer, and WordPiece."""
    vocab = {"[UNK]": 0, "python": 1, "py": 2, "##torch": 3, "machine": 4, "sales": 5, "calling": 6}
    tokenizer = {"version": "1.0", "normalizer": {"type": "BertNormalizer", "clean_text": True, "handle_chinese_chars": True,
                                                  "strip_accents": None, "lowercase": True},
                 "pre_tokenizer": {"type": "BertPreTokenizer"},
                 "model": {"type": "WordPiece", "unk_token": "[UNK]", "continuing_subword_prefix": "##",
                           "max_input_chars_per_word": 100, "vocab": vocab}}
    where.mkdir(parents=True, exist_ok=True)
    (where / "tokenizer.json").write_text(json.dumps(tokenizer))
    vectors = np.array([[0, 0, 0], [1, 0.1, 0], [0.9, 0.2, 0], [0.9, 0.2, 0], [0.8, 0.3, 0.1], [0, 0, 1], [0, 0.1, 0.9]],
                       dtype=np.float32)
    data = vectors.tobytes()
    header = json.dumps({"embeddings": {"dtype": "F32", "shape": list(vectors.shape), "data_offsets": [0, len(data)]}}).encode()
    (where / "model.safetensors").write_bytes(len(header).to_bytes(8, "little") + header + data)
    (where / "config.json").write_text(json.dumps({"normalize": True}))
    return {f: (where / f).read_bytes() for f in semantic.FILES}


@pytest.fixture
def meaning(tmp_path, monkeypatch):
    files = _tiny_model(tmp_path / "model")
    monkeypatch.setattr(semantic, "folder", lambda: tmp_path / "model")
    monkeypatch.setattr(semantic, "_model", None)
    return files


def test_the_meaning_model_reads_safetensors_and_ranks_by_meaning(meaning):
    assert semantic.status()["state"] == "ready"
    sims = semantic.similarities("Python developer", ["PyTorch machine learning", "Sales calling", "Nothing known"])
    assert sims[0] > 0.9 and sims[1] < 0.2 and sims[2] == 0.0


def test_meaning_scores_feed_the_meaning_ranker(client, db, jobs, meaning):
    h, uid, made = jobs
    user = db.get(User, uid)
    assert ranking.refresh_meaning(db, user) == 30
    db.commit()
    state = ranking.get_user_settings(db, user).ranking
    assert state["scale"][0] < state["scale"][1] and state["resume"]
    assert client.put("/api/ranking/ranker", json={"ranker": "meaning"}, headers=h).status_code == 200
    db.expire_all()
    ml, sales = db.get(JobPosting, made[0].id), db.get(JobPosting, made[1].id)
    assert ml.semantic_sim > sales.semantic_sim and ml.rank_score > sales.rank_score
    assert ranking.refresh_meaning(db, user) == 0  # nothing new, same resume


def test_downloading_the_model_is_all_or_nothing(tmp_path, monkeypatch):
    files = _tiny_model(tmp_path / "source")
    monkeypatch.setattr(semantic, "folder", lambda: tmp_path / "dl")
    monkeypatch.setattr(semantic, "_model", None)
    monkeypatch.setattr(semantic, "_state", {"state": "idle", "detail": ""})

    def serve(broken: set[str]):
        def handler(request: httpx.Request) -> httpx.Response:
            name = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(404 if name in broken else 200, content=files.get(name, b""))
        return httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(semantic.Unavailable):
        semantic.download(serve({"model.safetensors"}))
    assert semantic.status()["state"] == "error" and not list((tmp_path / "dl").glob("*.part"))
    semantic.download(serve(set()))
    assert semantic.status()["state"] == "ready"


# ------------------------------------------------------------------ comparing AI providers
class FakeProvider:
    def __init__(self, name, offset):
        self.name, self.label, self.offset = name, name.title(), offset

    def status(self):
        return True, self.label

    def complete_json(self, system, prompt, schema, **kw):
        jobs = json.loads(prompt[prompt.index("[{"):prompt.rindex("}]") + 2]) if "[{" in prompt else []
        return {"jobs": [{"id": j["id"], "score": min(100, (80 if "Machine" in j["title"] else 30) + self.offset),
                          "summary": "s", "reasons": [], "gaps": []} for j in jobs]}


def test_comparing_providers_reports_gaps_and_agreement(db, jobs, monkeypatch):
    from app.llm import LLMChain

    _, uid, made = jobs
    for i, p in enumerate(made[:8]):
        p.label = 2 if i % 2 == 0 else 0
    db.commit()
    monkeypatch.setattr(ranking.P, "match_prompt", lambda resume, prefs, jobs: json.dumps(jobs))
    report = ranking.compare_providers(db, db.get(User, uid), LLMChain([FakeProvider("claude_code", 0), FakeProvider("groq", 6)]))
    main, backup = report["providers"]
    assert report["postings"] == 6 and main["scored"] == 6 and main["precision"] == 1.0 and main["auc"] == 1.0
    assert backup["mean_gap"] == 6.0 and backup["rank_agreement"] == 1.0
    assert preferences_of(db, db.get(User, uid)) and ranking.get_user_settings(db, db.get(User, uid)).ranking["providers"]


def test_a_job_the_ranker_scores_zero_is_not_offered_as_a_top_match(client, db):
    """Nothing is rated yet, so the first job to rate comes from the high scorers. A rank score of 0 is a score."""
    register(client)
    user = db.query(User).one()
    for i, (kw, rank) in enumerate([(90.0, 0.0), (70.0, 70.0)]):
        db.add(JobPosting(user_id=user.id, source="lever:acme", dedupe_key=f"z{i}", title=f"Engineer {i}", company="Acme",
                          keyword_score=kw, rank_score=rank, fetched_at=utcnow()))
    db.commit()
    assert {ranking.next_to_rate(db, user, set()).title for _ in range(30)} == {"Engineer 1"}
