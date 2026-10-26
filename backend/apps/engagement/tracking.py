"""Batched watch-progress and playback analytics ingestion."""

import datetime as dt
import json
import time

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsViewer
from apps.accounts.viewer import viewer_for
from apps.catalog.models import Episode, Title
from apps.core.config import config
from apps.core.redis import get_redis
from apps.core.throttling import throttle
from apps.recommendations.cache import invalidate_viewer

from .models import ViewEvent, WatchProgress

EVENT_BUFFER = "events:buffer"
PRESENCE_PREFIX = "presence:"


class ProgressUpdateSerializer(serializers.Serializer):
    title_id = serializers.IntegerField()
    episode_id = serializers.IntegerField(required=False, allow_null=True)
    position = serializers.FloatField(min_value=0)
    duration = serializers.FloatField(min_value=0)
    watched = serializers.FloatField(
        min_value=0, max_value=3600, default=0, help_text="Seconds watched since the last update."
    )


class ProgressBatchSerializer(serializers.Serializer):
    updates = ProgressUpdateSerializer(many=True, max_length=50)


class ProgressResultSerializer(serializers.Serializer):
    saved = serializers.IntegerField()
    completed = serializers.ListField(child=serializers.IntegerField())


class EventSerializer(serializers.Serializer):
    session_id = serializers.CharField(max_length=40)
    kind = serializers.ChoiceField(choices=ViewEvent.Kind.choices)
    title_id = serializers.IntegerField(required=False, allow_null=True)
    episode_id = serializers.IntegerField(required=False, allow_null=True)
    position = serializers.FloatField(default=0)
    value = serializers.FloatField(required=False, allow_null=True)
    data = serializers.DictField(required=False)
    ts = serializers.DateTimeField(required=False)


class EventBatchSerializer(serializers.Serializer):
    events = EventSerializer(many=True, max_length=200)


class ProgressView(APIView):
    """Saves position for one or more items (the player calls this every N seconds and on pause/exit)."""

    permission_classes = [IsViewer]

    @extend_schema(
        request=ProgressBatchSerializer,
        responses=ProgressResultSerializer,
        operation_id="playback_progress",
    )
    def post(self, request):
        data = ProgressBatchSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        ratio = config.get_float("playback.completed_ratio", 0.92)
        completed_now: list[int] = []
        saved = 0
        who = viewer_for(request)
        for update in data.validated_data["updates"]:
            title = Title.objects.filter(pk=update["title_id"]).only("pk", "type").first()
            if title is None:
                continue
            episode = None
            if update.get("episode_id"):
                episode = Episode.objects.filter(
                    pk=update["episode_id"], season__title=title
                ).first()
                if episode is None:
                    continue
            duration = update["duration"]
            position = min(update["position"], duration) if duration else update["position"]
            watched = _server_bounded_watch(who, title.pk, episode.pk if episode else 0, update)
            done = bool(duration) and position / duration >= ratio
            with transaction.atomic():
                progress, _ = WatchProgress.objects.select_for_update().get_or_create(
                    **who.scope, title=title, episode=episode
                )
                was_completed = progress.completed
                progress.position_seconds = 0 if done else position
                progress.duration_seconds = duration
                progress.watch_seconds += watched
                # Completion follows the latest position: rewatching a finished title reopens it.
                progress.completed = done
                # Watching again brings a title removed from Continue Watching back.
                progress.hidden = False
                progress.save()
            saved += 1
            mark_present(
                request.user.pk,
                title.pk,
                episode.pk if episode else None,
                position,
                duration,
                profile_id=who.profile_id if who else None,
            )
            if done and not was_completed:
                completed_now.append(title.pk)
        if completed_now:
            invalidate_viewer(who)
        return Response({"saved": saved, "completed": completed_now})


def _server_bounded_watch(who, title_id: int, episode_id: int, update: dict) -> float:
    """Never trust the client's `watched`: it can't exceed the time that really passed since the
    previous save for this item (plus slack); a first save counts at most two save intervals."""
    key = f"progress:last:{who.cache_id}:{title_id}:{episode_id}"
    now = time.time()
    last = get_redis().set(key, now, ex=6 * 3600, get=True)
    slack = 5.0
    if last is None:
        allowance = config.get_int("playback.progress_save_seconds", 10) * 2 + slack
    else:
        allowance = max(0.0, now - float(last)) + slack
    return max(0.0, min(float(update["watched"]), allowance))


class EventsView(APIView):
    """Playback analytics in batches. Buffered in Redis, bulk-inserted by a periodic task."""

    permission_classes = [IsViewer]
    throttle_classes = [throttle("security.rate_events", per_user=True)]

    @extend_schema(
        request=EventBatchSerializer, responses={202: None}, operation_id="playback_events"
    )
    def post(self, request):
        data = EventBatchSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        now = timezone.now()
        rows = []
        for e in data.validated_data["events"]:
            rows.append(
                json.dumps(
                    {
                        "u": request.user.pk,
                        "t": e.get("title_id"),
                        "e": e.get("episode_id"),
                        "s": e["session_id"],
                        "k": e["kind"],
                        "p": e["position"],
                        "v": e.get("value"),
                        "d": e.get("data") or {},
                        "ts": (e.get("ts") or now).isoformat(),
                        "at": now.isoformat(),
                    }
                )
            )
        if rows:
            get_redis().rpush(EVENT_BUFFER, *rows)
        # Presence for "active viewers now" (expires on its own): the latest event that names a
        # title says what they're watching; a batch without one keeps what we already knew.
        latest = next(
            (e for e in reversed(data.validated_data["events"]) if e.get("title_id")), None
        )
        who = viewer_for(request)
        if latest and latest["kind"] != ViewEvent.Kind.COMPLETE:
            mark_present(
                request.user.pk,
                latest["title_id"],
                latest.get("episode_id"),
                latest.get("position") or 0,
                profile_id=who.profile_id if who else None,
            )
        else:
            touch_presence(request.user.pk)
        return Response(status=202)


def flush_buffer(max_rows: int = 5000) -> int:
    redis = get_redis()
    pipe = redis.pipeline()
    pipe.lrange(EVENT_BUFFER, 0, max_rows - 1)
    pipe.ltrim(EVENT_BUFFER, max_rows, -1)
    raw, _ = pipe.execute()
    objs = []
    for item in raw:
        try:
            e = json.loads(item)
            objs.append(
                ViewEvent(
                    user_id=e["u"],
                    title_id=e["t"],
                    episode_id=e["e"],
                    session_id=e["s"][:40],
                    kind=e["k"],
                    position=e["p"] or 0,
                    value=e["v"],
                    data=e["d"],
                    client_ts=dt.datetime.fromisoformat(e["ts"]),
                    created_at=dt.datetime.fromisoformat(e["at"]),
                )
            )
        except (ValueError, KeyError, TypeError):
            continue
    ViewEvent.objects.bulk_create(objs, batch_size=1000)
    return len(objs)


PRESENCE_TTL = 90


def mark_present(
    user_id: int,
    title_id: int,
    episode_id: int | None,
    position: float,
    duration: float | None = None,
    *,
    profile_id: int | None = None,
) -> None:
    """Record that a viewer is watching right now, and what (read by Studio's “Watching now”)."""
    key = f"{PRESENCE_PREFIX}{user_id}"
    now = int(time.time())
    previous = cache.get(key)
    same = isinstance(previous, dict) and (previous.get("t"), previous.get("e")) == (
        title_id,
        episode_id,
    )
    entry = {
        "t": title_id,
        "e": episode_id,
        "p": round(float(position), 1),
        "d": round(float(duration), 1) if duration else (previous["d"] if same else None),
        "pf": profile_id,
        "since": previous["since"] if same else now,
        "at": now,
    }
    cache.set(key, entry, PRESENCE_TTL)


def touch_presence(user_id: int) -> None:
    """Keep a viewer present without changing what they're watching."""
    key = f"{PRESENCE_PREFIX}{user_id}"
    previous = cache.get(key)
    if isinstance(previous, dict):
        cache.set(key, {**previous, "at": int(time.time())}, PRESENCE_TTL)
    else:
        cache.set(key, int(time.time()), PRESENCE_TTL)


def _present_user_ids() -> list[int]:
    ids = []
    for raw in get_redis().scan_iter(match=f"*{PRESENCE_PREFIX}*", count=1000):
        tail = (raw.decode() if isinstance(raw, bytes) else raw).rsplit(PRESENCE_PREFIX, 1)[-1]
        if tail.isdigit():
            ids.append(int(tail))
    return ids


def active_viewers() -> int:
    return len(_present_user_ids())


def present_viewers() -> list[dict]:
    """Everyone watching now: {user_id, title_id, episode_id, position, duration, since, at}.
    Title is None for a viewer seen before presence carried it (or between titles)."""
    ids = _present_user_ids()
    entries = cache.get_many([f"{PRESENCE_PREFIX}{i}" for i in ids])
    out = []
    for user_id in ids:
        raw = entries.get(f"{PRESENCE_PREFIX}{user_id}")
        if raw is None:
            continue  # expired between the scan and the read
        entry = raw if isinstance(raw, dict) else {"at": raw}
        out.append(
            {
                "user_id": user_id,
                "profile_id": entry.get("pf"),
                "title_id": entry.get("t"),
                "episode_id": entry.get("e"),
                "position": entry.get("p"),
                "duration": entry.get("d"),
                "since": entry.get("since") or entry.get("at"),
                "at": entry.get("at"),
            }
        )
    return sorted(out, key=lambda e: -(e["at"] or 0))
