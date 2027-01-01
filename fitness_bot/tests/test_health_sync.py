import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from fitness_bot.db import Database
from fitness_bot.health_sync import canonical_metric, create_app, new_token, parse_auto_export, token_digest
from fitness_bot.time_utils import local_today


def sample():
    return {"data": {"metrics": [
        {"name": "step_count", "units": "count", "data": [
            {"date": "2026-12-10 12:00:00 +0200", "qty": 5000, "source": "Watch"},
            {"date": "2026-12-10 12:00:00 +0200", "qty": 4800, "source": "Phone"}]},
        {"name": "active_energy", "units": "kcal", "data": [
            {"date": "2026-12-10 12:00:00 +0200", "qty": 300}]},
        {"name": "body_mass", "units": "kg", "data": [
            {"date": "2026-12-10 08:00:00 +0200", "qty": 75}]},
        {"name": "sleep_analysis", "units": "hr", "data": [
            {"date": "2026-12-10 00:00:00 +0200", "totalSleep": 7, "awake": .5}]},
    ], "workouts": [{"id": "w1", "start": "2026-12-10 09:00:00 +0200",
                      "activeEnergyBurned": {"qty": 120, "units": "kcal"}}]}}


def test_parse_auto_export():
    result = parse_auto_export(sample())
    assert result["activities"][0]["steps"] == 5000
    assert result["activities"][0]["active_calories"] == 300
    assert result["weights"] == [("2026-12-10", 75)]
    assert result["sleeps"] == [("2026-12-10", 25200, 1800)]
    assert result["workouts"]["w1"][1] == 120
    with pytest.raises(ValueError):
        parse_auto_export({"data": {"metrics": [{"name": "step_count", "units": "count",
                                                 "data": [{"date": "invalid", "qty": 1}]}]}})


def test_real_metric_names_and_deduplicated_totals():
    day = "2026-12-10 00:00:00 +0200"
    result = parse_auto_export({"data": {"metrics": [
        {"name": "weight_body_mass", "units": "lb", "data": [{"date": day, "qty": 165}]},
        {"name": "walk_run_distance", "units": "mi", "data": [{"date": day, "qty": 2}]},
        {"name": "flights_climbed", "units": "count", "data": [{"date": day, "qty": 4}]},
        {"name": "step_count", "units": "count", "data": [
            {"date": day, "qty": 7000, "source": "Watch"},
            {"date": day, "qty": 6500, "source": "Total (deduplicated)"}]},
        {"name": "heart_rate", "units": "count/min", "data": [{"date": day, "Avg": 70}]},
    ]}})
    assert result["weights"][0][1] == pytest.approx(74.8427, abs=.001)
    assert result["activities"][0]["distance"] == pytest.approx(3.218688)
    assert result["activities"][0]["floors"] == 4
    assert result["activities"][0]["steps"] == 6500
    assert result["ignored"] == ["heart_rate"]
    with pytest.raises(ValueError):
        parse_auto_export({"data": {"metrics": [{"name": "body_mass", "units": "kg", "data": []}]}})


def test_automation_display_names_and_height():
    assert canonical_metric("Weight & Body Mass") == "body_mass"
    assert canonical_metric("Walking + Running Distance") == "walking_running_distance"
    result = parse_auto_export({"data": {"metrics": [
        {"name": "Weight & Body Mass", "units": "kg", "data": [{"date": "2026-12-10", "qty": 75}]},
        {"name": "Height", "units": "cm", "data": [{"date": "2026-12-10", "qty": 177}]},
    ]}})
    assert result["weights"] == [("2026-12-10", 75)]
    assert result["heights"] == [("2026-12-10", 177)]


def test_synced_weight_updates_today_but_preserves_manual_history(tmp_path):
    async def scenario():
        db = Database(str(tmp_path / "weight.sqlite3"))
        await db.connect()
        try:
            await db.ensure_account(1)
            profile = await db.create_profile(1)
            today = local_today().isoformat()
            await db.upsert_weight(profile, today, 75, "manual")
            await db.upsert_weight(profile, "2020-01-01", 70, "manual")
            assert await db.upsert_health_sync_weight(profile, today, 74)
            assert not await db.upsert_health_sync_weight(profile, "2020-01-01", 80)
            assert [(r["log_date"], r["weight"]) for r in await db.weights(profile)] == [
                ("2020-01-01", 70), (today, 74)]
        finally:
            await db.close()
    asyncio.run(scenario())


def test_receiver_repeats_and_disconnect(tmp_path):
    async def scenario():
        db = Database(str(tmp_path / "health.sqlite3"))
        await db.connect()
        try:
            await db.ensure_account(1)
            await db.set_access(1, "approved")
            profile = await db.create_profile(1)
            token = new_token()
            await db.set_health_sync_token(profile, token_digest(token), "now")
            async with TestClient(TestServer(create_app(db))) as client:
                assert (await client.post("/health/auto-export", json=sample())).status == 401
                headers = {"Authorization": "Bearer " + token}
                for _ in range(2):
                    response = await client.post("/health/auto-export", json=sample(), headers=headers)
                    assert response.status == 200
                activity = await db.activity_on_date(profile, "2026-12-10")
                assert activity["steps"] == 5000
                assert activity["active_calories"] == 300
                assert activity["workout_calories"] == 120
                assert activity["workout_count"] == 1
                assert (await db.health_sync_connection(profile))["last_sync_at"]
                await db.disconnect_health_sync(profile)
                assert (await client.post("/health/auto-export", json=sample(), headers=headers)).status == 401
        finally:
            await db.close()
    asyncio.run(scenario())
