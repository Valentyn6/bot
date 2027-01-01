"""Health Auto Export JSON ingestion and optional local HTTP receiver."""
from __future__ import annotations

import hashlib
import json
import math
import secrets
from datetime import datetime, timezone

from aiohttp import web


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def utc_stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def export_day(value: str) -> str:
    # Keep the export's local calendar date, including its timezone offset.
    if not isinstance(value, str) or len(value) < 10:
        raise ValueError("Некоректна дата.")
    return datetime.fromisoformat(value[:10]).date().isoformat()


def number(value, limit: float) -> float:
    if isinstance(value, bool):
        raise ValueError("Некоректне число.")
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= limit:
        raise ValueError("Число поза допустимими межами.")
    return result


def parse_auto_export(payload: dict) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError("Очікується JSON Health Auto Export.")
    data = payload["data"]
    if not isinstance(data.get("metrics", []), list) or not isinstance(data.get("workouts", []), list):
        raise ValueError("Некоректна структура експорту.")
    # Keep per-source sums separate, so phone and watch totals are not added together.
    series = {}
    weights = {}
    sleeps = {}
    workouts = {}
    recognized = False
    for metric in data.get("metrics", []):
        if not isinstance(metric, dict):
            raise ValueError("Некоректна метрика.")
        name, unit, points = metric.get("name"), metric.get("units"), metric.get("data")
        if name not in {"step_count", "active_energy", "walking_running_distance", "flights_climbed",
                        "body_mass", "sleep_analysis"}:
            continue
        recognized = True
        if not isinstance(points, list):
            raise ValueError("Некоректні записи метрики.")
        unit = str(unit).lower()
        for point in points:
            if not isinstance(point, dict):
                raise ValueError("Некоректний запис метрики.")
            day = export_day(point.get("date"))
            source = str(point.get("source") or "unknown")
            if name == "body_mass":
                if unit not in {"kg", "lb", "lbs"}:
                    raise ValueError("Одиниця ваги має бути kg або lb.")
                weight = number(point.get("qty"), 1000) * (0.45359237 if unit != "kg" else 1)
                if not 10 <= weight <= 500:
                    raise ValueError("Некоректна вага.")
                weights[day] = (str(point.get("date")), weight) if day not in weights else max(weights[day], (str(point.get("date")), weight))
            elif name == "sleep_analysis":
                if unit not in {"hr", "h", "hours", "hour"} or "totalSleep" not in point:
                    raise ValueError("Для сну увімкніть Summarize Data, групування за день, одиниці hr.")
                asleep = number(point["totalSleep"], 24) * 3600
                awake = number(point.get("awake", 0), 24) * 3600
                old = sleeps.get(day, (0, 0))
                sleeps[day] = (max(old[0], asleep), max(old[1], awake))
            else:
                factors = {
                    "step_count": {"count": 1, "steps": 1},
                    "active_energy": {"kcal": 1, "kj": 1 / 4.184, "cal": 0.001},
                    "walking_running_distance": {"km": 1, "mi": 1.609344, "m": .001},
                    "flights_climbed": {"count": 1, "flights": 1},
                }[name]
                if unit not in factors:
                    raise ValueError(f"Непідтримувана одиниця {name}.")
                qty = number(point.get("qty"), 10000000) * factors[unit]
                key = (day, name, source)
                series[key] = series.get(key, 0) + qty
    activities = {}
    for (day, name, _source), qty in series.items():
        row = activities.setdefault(day, {"log_date": day})
        field = {"step_count": "steps", "active_energy": "active_calories",
                 "walking_running_distance": "distance", "flights_climbed": "floors"}[name]
        row[field] = max(row.get(field, 0), qty)
    for workout in data.get("workouts", []):
        if not isinstance(workout, dict):
            raise ValueError("Некоректне тренування.")
        day = export_day(workout.get("start"))
        identifier = workout.get("id") or f"{workout.get('start')}|{workout.get('end')}|{workout.get('name')}"
        energy = workout.get("activeEnergyBurned") or workout.get("activeEnergy") or {}
        if not isinstance(energy, dict):
            raise ValueError("Некоректна енергія тренування.")
        unit = str(energy.get("units", "kcal")).lower()
        if unit not in {"kcal", "kj", "cal"}:
            raise ValueError("Непідтримувана одиниця енергії тренування.")
        kcal = number(energy.get("qty", 0), 100000) * {"kcal": 1, "kj": 1 / 4.184, "cal": .001}[unit]
        workouts[str(identifier)] = (day, kcal)
    if not recognized and not workouts:
        raise ValueError("У файлі немає підтримуваних метрик.")
    return {"activities": list(activities.values()), "weights": [(d, v[1]) for d, v in weights.items()],
            "sleeps": [(d, *v) for d, v in sleeps.items()], "workouts": workouts}


async def ingest(db, profile_id: int, parsed: dict) -> None:
    for activity in parsed["activities"]:
        await db.upsert_activity(profile_id, {"steps": 0, "active_calories": 0, "distance": 0,
                                              "floors": 0, "workout_count": 0, **activity})
    for day, weight in parsed["weights"]:
        await db.upsert_health_sync_weight(profile_id, day, weight)
    for day, asleep, awake in parsed["sleeps"]:
        await db.upsert_sleep(profile_id, {"log_date": day, "asleep_sec": asleep, "awake_sec": awake,
                                        "duration_sec": asleep + awake, "avg_heart": None,
                                        "max_heart": None, "min_heart": None})
    days = set()
    for identifier, (day, kcal) in parsed["workouts"].items():
        await db.upsert_health_sync_workout(profile_id, identifier, day, kcal)
        days.add(day)
    for day in days:
        await db.refresh_health_sync_workouts(profile_id, day)
    await db.finish_health_sync(profile_id, utc_stamp())


def create_app(db) -> web.Application:
    app = web.Application(client_max_size=5 * 1024 * 1024)

    async def receive(request):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 200:
            raise web.HTTPUnauthorized()
        profile = await db.health_sync_profile(token_digest(header[7:]))
        if not profile:
            raise web.HTTPUnauthorized()
        try:
            payload = await request.json()
            parsed = parse_auto_export(payload)
        except (ValueError, TypeError, KeyError, UnicodeError) as exc:
            return web.json_response({"error": str(exc)[:180]}, status=400)
        await ingest(db, profile["profile_id"], parsed)
        return web.json_response({"ok": True, "activity_days": len(parsed["activities"]),
                                  "weight_days": len(parsed["weights"]), "sleep_days": len(parsed["sleeps"]),
                                  "workouts": len(parsed["workouts"])})

    app.router.add_post("/health/auto-export", receive)
    return app
