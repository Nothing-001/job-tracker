import json
import struct
from datetime import timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app import scheduler
from app.llm import get_llm
from app.models import JobPosting, PushSubscription, User, utcnow
from app.services import discovery, notify, webpush
from app.services.discovery import DiscoveryResult
from app.services.fetching import SourceResult
from app.services.pay import make_pay
from app.services.sources import RawPosting

from .conftest import JobsAI
from .test_discovery import _prefs
from .test_efficiency import _me, _posting


def _browser():
    """A browser's side of a subscription: its key pair and auth secret."""
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return key, webpush.b64e(pub), webpush.b64e(b"sixteen byte key")


def _decrypt(body: bytes, key, p256dh: str, auth: str) -> bytes:
    """What the browser does with a message (RFC 8291), written out independently of the app's code."""
    salt, (rs, idlen) = body[:16], struct.unpack("!IB", body[16:21])
    sender = body[21:21 + idlen]
    secret = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))
    ikm = webpush._hkdf(webpush.b64d(auth), secret, b"WebPush: info\x00" + webpush.b64d(p256dh) + sender, 32)
    cek = webpush._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = webpush._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, body[21 + idlen:], None)
    assert rs == 4096 and plain.endswith(b"\x02")
    return plain[:-1]


def _subscribe(client, h, n=1, label="Android · Chrome"):
    _, p256dh, auth = _browser()
    endpoint = f"https://fcm.googleapis.com/fcm/send/device-{n}"
    r = client.post("/api/notifications/subscribe", json={"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth},
                                                         "label": label}, headers=h)
    assert r.status_code == 200, r.text
    return endpoint, r.json()


# ------------------------------------------------------------------ encryption and signing
def test_encryption_matches_the_rfc_8291_example():
    def key(d):
        return ec.derive_private_key(int.from_bytes(webpush.b64d(d), "big"), ec.SECP256R1())

    body = webpush.encrypt(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg",
        salt=webpush.b64d("DGv6ra1nlYgDCS1FRnbzlw"),
        local_key=key("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"),
    )
    assert webpush.b64e(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A"
        "_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_only_the_browser_can_read_a_message():
    key, p256dh, auth = _browser()
    text = json.dumps({"title": "2 new strong matches", "body": "Adobe — MTS (78)"}, ensure_ascii=False).encode()
    body = webpush.encrypt(text, p256dh, auth)
    assert text not in body and _decrypt(body, key, p256dh, auth) == text


def test_requests_are_signed_with_this_servers_key():
    header = webpush.vapid_header("https://fcm.googleapis.com/fcm/send/x", "https://example.com/")
    token, k = header.removeprefix("vapid t=").split(", k=")
    assert k == webpush.public_key()  # kept in data/, so subscriptions survive a restart
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.b64d(k))
    claims = jwt.decode(token, pub, algorithms=["ES256"], audience="https://fcm.googleapis.com")
    assert claims["sub"] == "https://example.com/"


def test_only_browser_push_services_are_contacted():
    assert webpush.allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc")
    assert webpush.allowed_endpoint("https://web.push.apple.com/QGx")
    assert webpush.allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/x")
    assert webpush.allowed_endpoint("https://wns2-pn1p.notify.windows.com/w/?token=x")
    for bad in ("http://fcm.googleapis.com/x", "https://127.0.0.1:8000/api/jobs", "https://evil-googleapis.com/x",
                "https://fcm.googleapis.com.evil.net/x", "not a url"):
        assert not webpush.allowed_endpoint(bad), bad
    assert webpush.send("https://10.0.0.1/x", "k", "a", b"{}").error == "Not a browser push service."


# ------------------------------------------------------------------ turning it on and off
def test_devices_can_turn_notifications_on_and_off(client, h):
    start = client.get("/api/notifications", headers=h).json()
    assert start["devices"] == [] and len(webpush.b64d(start["public_key"])) == 65
    endpoint, out = _subscribe(client, h)
    assert [d["label"] for d in out["devices"]] == ["Android · Chrome"] and out["devices"][0]["endpoint"] == endpoint
    _, again = _subscribe(client, h, label="Android · Chrome (renewed)")  # same browser: updated, not doubled
    assert [d["label"] for d in again["devices"]] == ["Android · Chrome (renewed)"]
    _, two = _subscribe(client, h, n=2, label="Laptop · Edge")
    assert len(two["devices"]) == 2
    left = client.post("/api/notifications/unsubscribe", json={"endpoint": endpoint}, headers=h).json()
    assert [d["label"] for d in left["devices"]] == ["Laptop · Edge"]
    assert client.delete(f"/api/notifications/devices/{left['devices'][0]['id']}", headers=h).json()["devices"] == []


def test_unusable_subscriptions_are_refused(client, h):
    _, p256dh, auth = _browser()
    bad_host = {"endpoint": "https://192.168.1.5/push", "keys": {"p256dh": p256dh, "auth": auth}}
    assert client.post("/api/notifications/subscribe", json=bad_host, headers=h).status_code == 400
    bad_keys = {"endpoint": "https://fcm.googleapis.com/fcm/send/x", "keys": {"p256dh": "AAAA", "auth": auth}}
    assert client.post("/api/notifications/subscribe", json=bad_keys, headers=h).status_code == 400
    assert client.post("/api/notifications/test", json={}, headers=h).status_code == 400  # nothing to test yet


def test_sending_handles_delivered_expired_and_failing_devices(client, h, db, monkeypatch):
    for n, label in ((1, "Phone"), (2, "Old tablet"), (3, "Laptop")):
        _subscribe(client, h, n=n, label=label)

    class Answer:
        def __init__(self, code):
            self.status_code, self.text = code, "" if code < 300 else "nope"

    seen = []

    def post(url, content, headers, timeout):
        seen.append(headers)
        return Answer({"1": 201, "2": 410, "3": 500}[url[-1]])

    monkeypatch.setattr(webpush.httpx, "post", post)
    r = client.post("/api/notifications/test", json={}, headers=h).json()
    assert r["sent"] == 1 and r["failed"] == 2
    assert any("Old tablet no longer accepts" in e for e in r["errors"]) and any(e.startswith("Laptop: ") for e in r["errors"])
    left = {s.label: s for s in db.query(PushSubscription).all()}
    assert set(left) == {"Phone", "Laptop"}  # the expired one is forgotten
    assert left["Phone"].last_sent_at and left["Laptop"].last_error.startswith("Push service answered 500")
    assert seen[0]["Content-Encoding"] == "aes128gcm" and seen[0]["Authorization"].startswith("vapid t=")
    # A test for one device reaches only that device.
    seen.clear()
    phone = client.post("/api/notifications/test", json={"endpoint": "https://fcm.googleapis.com/fcm/send/device-1"},
                        headers=h).json()
    assert phone == {"sent": 1, "failed": 0, "errors": []} and len(seen) == 1
    assert db.get(User, left["Phone"].user_id).email == "kush@example.com"


# ------------------------------------------------------------------ after a scheduled check
def test_a_scheduled_check_names_its_new_strong_matches(client, db, monkeypatch):
    h, me = _me(client)
    _subscribe(client, h)
    fit = "Python, SQL. 0-1 years of experience."
    strong = [_posting(db, me, "Software Engineer, Payments", fit, 82), _posting(db, me, "Software Engineer, Search", fit, 64)]
    weak = _posting(db, me, "Software Engineer, Tools", fit, 30)
    senior = _posting(db, me, "Senior Software Engineer", "5+ years of experience.", 95)
    strong[0].pay = make_pay(1_200_000, 1_800_000, "INR", "year")
    db.commit()
    sent = []
    monkeypatch.setattr(webpush, "send", lambda *a, **kw: sent.append((json.loads(a[3]), kw)) or webpush.Sent(True, 201))
    user = db.get(User, me)
    assert notify.notify_new_matches(db, user) == 1
    message, kw = sent[0]
    assert message["title"] == "2 new strong matches" and message["url"] == "/discover" and kw["topic"] == "matches"
    assert message["body"].splitlines() == ["₹12–18 LPA · Acme — Software Engineer, Payments (82)", "Pay not stated · Acme — Software Engineer, Search (64)"]
    assert notify.notify_new_matches(db, user) == 0 and len(sent) == 1  # nothing else is strong, and each is named once: no notification
    assert (weak.matched_at, senior.matched_at) == (None, None)


def test_many_matches_are_summed_up():
    message = notify.matches_message([(JobPosting(company="Acme", title=f"Engineer {i}"), 90 - i) for i in range(5)])
    assert message["body"].splitlines()[-1] == "and 2 more" and message["title"] == "5 new strong matches"
    assert notify.matches_message([(JobPosting(company="Acme", title="Engineer"), 70)])["title"] == "1 new strong match"


def test_a_match_has_its_pay_and_an_estimate_says_that_it_is_one():
    """Kush, 31 Dec 2026: "can you add the pay in notifications too". It comes first: folded up, a notification is one line on a phone,
    and behind a long company and title it would be cut off."""
    def body(title, *pay):
        return notify.matches_message([(JobPosting(company="Acme", title=title, pay=make_pay(*pay)), 84)])["body"]

    assert body("ML Engineer", 400_000, 600_000, "INR", "year", "ai", "low") == "≈ ₹4–6 LPA AI est. · Acme — ML Engineer (84)"
    title = "Acme Hiring Data Science Trainee (Bangalore, Noida) | Freshers Eligible"
    assert body(title, 300_000, 600_000, "INR", "year") == "₹3–6 LPA · Acme — Acme Hiring Data Science Trainee (Bangalore, Noida) | Fresh… (84)"


def test_the_scheduler_notifies_after_its_own_checks(client, h, session_factory, monkeypatch, db):
    uid = db.query(User).one().id
    client.put("/api/settings/preferences", json={"career_sites": ["greenhouse:acme"]}, headers=h)
    told = []
    monkeypatch.setattr(scheduler, "run_discovery", lambda db, user, llm: DiscoveryResult(3, 2, 0, []))
    monkeypatch.setattr(scheduler, "notify_new_matches", lambda db, user: told.append(user.id))
    scheduler.run_due_jobs()
    assert told == [uid]


# ------------------------------------------------------------------ which jobs it names: each once, when it first gets onto your list
GH, FIT = "greenhouse:acme", "Python, SQL. 0-1 years of experience."


@pytest.fixture
def phone(client, db, session_factory, monkeypatch):
    """Runs the automatic check, in which the company lists these jobs, and returns what your phone then says, line by line."""
    h, uid = _me(client)
    _subscribe(client, h)
    sent = []
    monkeypatch.setattr(webpush, "send", lambda *a, **kw: sent.append(json.loads(a[3])) or webpush.Sent(True, 201))

    def check(*listed, llm=None, run=scheduler._check_for):
        monkeypatch.setattr(discovery, "fetch_all", lambda *a: [(SourceResult(GH, "Acme", None, ok=True, fetched=len(listed)), list(listed))])
        sent.clear()
        with session_factory() as s:
            assert run(s, s.get(User, uid), llm or get_llm())
        return [line for message in sent for line in message["body"].splitlines()]

    check.account = h
    return check


def _opening(n, title="Platform Engineer"):
    return RawPosting(GH, title, "Acme", "Noida, India", url=f"https://job-boards.greenhouse.io/acme/jobs/{n}", description="Terraform. 0-1 years of experience.")


def test_a_job_found_earlier_is_named_when_its_review_puts_it_on_your_list(phone):
    """At noon on 2 Jan 2027 four jobs got onto Kush's list that way, one of them with 83. The phone named the only one that the check had just
    found, and that one was closed."""
    old, new = _opening(1), _opening(2, "Data Engineer")
    assert phone(old) == []  # no AI looks at it, and by its words it's no match
    assert phone(old, new, llm=JobsAI()) == [f"≈ ₹8–12 LPA AI est. · Acme — {title} (70)" for title in ("Platform Engineer", "Data Engineer")]
    assert phone(old, new, llm=JobsAI()) == []


def test_what_you_have_brought_onto_your_list_yourself_is_no_news(phone, client):
    def your_own_check(db, user, llm):
        return discovery.run_discovery(db, user, llm)

    _prefs(client, phone.account, locations=["Noida"], level="fresher", career_sites=[], use_adzuna=False, min_score=80)
    assert phone(_opening(1), llm=JobsAI()) == []  # it has 70
    _prefs(client, phone.account, locations=["Noida"], level="fresher", career_sites=[], use_adzuna=False, min_score=60)
    assert phone(_opening(1), llm=JobsAI()) == []  # a change of your settings has put it there
    assert phone(_opening(1), _opening(2, "Data Engineer"), llm=JobsAI(), run=your_own_check) == []
    assert phone(_opening(1), _opening(2, "Data Engineer"), _opening(3, "ML Engineer"), llm=JobsAI()) == ["≈ ₹8–12 LPA AI est. · Acme — ML Engineer (70)"]


@pytest.fixture
def job(client, db):
    h, me = _me(client)
    _prefs(client, h, locations=["Noida"], level="fresher", career_sites=[], use_adzuna=False, min_pay=9)
    return _posting(db, me, "Software Engineer", FIT, 82)


def _named(db, job):
    return [p.id for p, _ in notify.note_matches(db, db.get(User, job.user_id))]


OFF_YOUR_LIST = {
    "it has no review yet": {"keyword_score": 30},
    "its text asks for more": {"description": "6+ years of experience."},
    "by an estimate it pays less than your slider starts at": {"pay": make_pay(400_000, 800_000, "INR", "year", "ai", "low")},
    "no check has found it for two weeks": {"fetched_at": utcnow() - timedelta(days=14)},
    "it's closed": {"closed_at": utcnow(), "closed_by": "check"},
}


@pytest.mark.parametrize("why", [*OFF_YOUR_LIST, "its own site says that it's gone"])
def test_a_job_is_named_when_it_first_gets_onto_your_list_and_never_again(db, job, why):
    off = OFF_YOUR_LIST.get(why, {"gone": 1})
    on = {name: getattr(job, name) for name in off}

    def set_to(values):
        for name, value in values.items():
            setattr(job, name, value)
        db.commit()
        return _named(db, job)

    assert set_to(off) == [] and job.matched_at is None
    assert set_to(on) == [job.id]
    assert set_to(off) == set_to(on) == []


def test_another_listing_of_a_job_that_you_were_told_of_is_no_news(db, job):
    assert _named(db, job) == [job.id]
    theirs, third = (_posting(db, job.user_id, f"Software Engineer {n}", FIT, 90 + n) for n in (1, 2))
    for p, card in ((job, theirs), (third, theirs)):  # the company's own posting turns up, and is the card now
        p.status, p.same_as = "copy", card.id
    db.commit()
    assert _named(db, job) == []
    theirs.closed_at, third.status, third.same_as = utcnow(), "new", None  # and when that one closes, another has a card of its own
    db.commit()
    assert _named(db, job) == []
