"""Studio dashboard: “Watching now” and “Failed payments” open a list of who."""

import datetime as dt

import pytest
from django.utils import timezone

from apps.billing.models import Payment, Plan
from apps.billing.plans import ensure_subscription
from apps.engagement.tracking import active_viewers
from tests.factories import EpisodeFactory, TitleFactory, UserFactory

pytestmark = pytest.mark.django_db


def play(client, **event):
    body = {"events": [{"session_id": "s1", "kind": "heartbeat", "position": 0, **event}]}
    assert client.post("/api/v1/playback/events", body, format="json").status_code == 202


def test_watching_now_lists_who_and_what(auth_api, user, analyst_api):
    movie = TitleFactory(title="Shadow People")
    play(auth_api, kind="start", title_id=movie.pk, position=12)
    play(auth_api, title_id=movie.pk, position=95)

    res = analyst_api.get("/api/v1/admin/dashboard/live")
    assert res.status_code == 200
    [row] = res.json()
    assert row["username"] == user.username
    assert row["title"]["id"] == movie.pk and row["title"]["title"] == "Shadow People"
    assert row["episode"] is None and row["position"] == 95
    assert active_viewers() == 1


def test_watching_an_episode_names_it(auth_api, analyst_api):
    episode = EpisodeFactory(name="Pilot", number=3, season__number=2)
    play(auth_api, title_id=episode.season.title_id, episode_id=episode.pk, position=4)
    [row] = analyst_api.get("/api/v1/admin/dashboard/live").json()
    assert row["title"]["id"] == episode.season.title_id
    assert row["episode"] == "S2 · E3 · Pilot"


def test_progress_saves_keep_the_viewer_live_with_duration(auth_api, analyst_api):
    movie = TitleFactory()
    body = {"updates": [{"title_id": movie.pk, "position": 300, "duration": 6000, "watched": 10}]}
    assert auth_api.post("/api/v1/playback/progress", body, format="json").status_code == 200
    [row] = analyst_api.get("/api/v1/admin/dashboard/live").json()
    assert row["title"]["id"] == movie.pk
    assert (row["position"], row["duration"]) == (300, 6000)


def test_since_holds_while_the_same_title_plays(auth_api, analyst_api, monkeypatch):
    from apps.engagement import tracking

    clock = {"now": 1_800_000_000}
    monkeypatch.setattr(tracking.time, "time", lambda: clock["now"])
    first, second = TitleFactory(), TitleFactory()
    play(auth_api, title_id=first.pk)
    clock["now"] += 30
    play(auth_api, title_id=first.pk, position=30)
    [row] = analyst_api.get("/api/v1/admin/dashboard/live").json()
    started = dt.datetime.fromtimestamp(1_800_000_000, tz=dt.UTC)
    assert dt.datetime.fromisoformat(row["since"]) == started
    clock["now"] += 10
    play(auth_api, title_id=second.pk)
    [row] = analyst_api.get("/api/v1/admin/dashboard/live").json()
    assert row["title"]["id"] == second.pk
    assert dt.datetime.fromisoformat(row["since"]) == started + dt.timedelta(seconds=40)


def test_watching_now_is_staff_only(auth_api):
    assert auth_api.get("/api/v1/admin/dashboard/live").status_code == 403


def _payment(user, status, *, ago=dt.timedelta(hours=1), reason=""):
    payment = Payment.objects.create(
        idempotency_key=f"nf{Payment.objects.count()}",
        user=user,
        subscription=ensure_subscription(user),
        plan=Plan.objects.filter(is_free=False).first(),
        purpose="signup",
        amount=5000,
        phone="255754123456",
        network="vodacom",
        status=status,
        failure_reason=reason,
    )
    Payment.objects.filter(pk=payment.pk).update(created_at=timezone.now() - ago)
    return payment


def test_failed_payments_lists_who_tried_and_why(analyst_api):
    asha, juma = UserFactory(full_name="Asha"), UserFactory(full_name="Juma")
    _payment(asha, "failed", reason="Insufficient balance", ago=dt.timedelta(hours=2))
    _payment(juma, "expired", ago=dt.timedelta(hours=1))
    _payment(asha, "completed")
    _payment(juma, "failed", ago=dt.timedelta(days=8))  # outside the tile's 7 days

    rows = analyst_api.get("/api/v1/admin/billing/failed-payments").json()
    assert [(r["full_name"], r["status"]) for r in rows] == [
        ("Juma", "expired"),
        ("Asha", "failed"),
    ]
    assert rows[1]["failure_reason"] == "Insufficient balance"
    assert {"phone", "plan", "amount", "network", "created_at", "user_id"} <= rows[0].keys()
    stats = analyst_api.get("/api/v1/admin/billing/stats").json()
    assert stats["failed_payments_7d"] == len(rows)


def test_failed_payments_is_staff_only(auth_api):
    assert auth_api.get("/api/v1/admin/billing/failed-payments").status_code == 403
