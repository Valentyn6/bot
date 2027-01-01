import asyncio
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fitness_bot.db import Database
from fitness_bot.bot import week_adaptation_needed


def test_adaptation_detects_target_and_manual_changes():
    day = {'date': '2026-12-10', 'diet_type': 'rest', 'settings_hash': 'settings',
           'targets': {'calories': 2200, 'protein': 150}}
    context = {'2026-12-10': {'diet_type': 'rest', 'targets': dict(day['targets']), 'manual': []}}
    assert not week_adaptation_needed([day], context, 'settings')
    context[day['date']]['targets']['calories'] = 2250
    assert week_adaptation_needed([day], context, 'settings')
    context[day['date']]['targets']['calories'] = 2200
    context[day['date']]['manual'] = [{'meal': 'Сніданок'}]
    assert week_adaptation_needed([day], context, 'settings')
    day['manual_hash'] = hashlib.sha256(json.dumps(context[day['date']]['manual'], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    assert not week_adaptation_needed([day], context, 'settings')
    context[day['date']]['manual'] = []
    assert week_adaptation_needed([day], context, 'settings')


def test_adaptation_is_scoped_and_rejects_stale_or_applied_plans(tmp_path):
    async def scenario():
        db = Database(str(tmp_path / 'adaptation.sqlite3'))
        await db.connect()
        try:
            await db.ensure_account(1)
            profile = await db.create_profile(1)
            days = [{'date': '2026-12-09', 'applied': True},
                    {'date': '2026-12-10', 'applied': False, 'value': 1},
                    {'date': '2026-12-11', 'applied': False, 'value': 1}]
            plan_id = await db.save_nutrition_auto_week_plan(profile, '2026-12-09', '2026-12-11', days)
            plan = await db.nutrition_auto_week_plan(profile, plan_id)
            base_hash = hashlib.sha256(plan['days_json'].encode()).hexdigest()
            updates = [dict(d, value=2) for d in days[1:]]
            aid = await db.save_week_adaptation(profile, plan_id, base_hash, 'inputs', updates)
            assert not await db.apply_week_adaptation(profile, aid, base_hash, 'changed', '2026-12-10')
            assert await db.apply_week_adaptation(profile, aid, base_hash, 'inputs', '2026-12-10', 'future')
            actual = json.loads((await db.nutrition_auto_week_plan(profile, plan_id))['days_json'])
            assert actual[0] == days[0] and actual[1] == days[1] and actual[2]['value'] == 2
            assert not await db.apply_week_adaptation(profile, aid, base_hash, 'inputs', '2026-12-10')
            stale = await db.save_week_adaptation(profile, plan_id, base_hash, 'inputs', updates)
            assert not await db.apply_week_adaptation(profile, stale, base_hash, 'inputs', '2026-12-10')
            current = await db.nutrition_auto_week_plan(profile, plan_id)
            current_hash = hashlib.sha256(current['days_json'].encode()).hexdigest()
            forbidden = await db.save_week_adaptation(profile, plan_id, current_hash, 'inputs', [days[0]])
            assert not await db.apply_week_adaptation(profile, forbidden, current_hash, 'inputs', '2026-12-10')
            assert await db.claim_adaptation_check(profile, '2026-12-10')
            assert not await db.claim_adaptation_check(profile, '2026-12-10')
        finally:
            await db.close()
    asyncio.run(scenario())


def test_adaptation_only_generates_unlogged_meals(monkeypatch):
    from fitness_bot import bot

    today = bot.local_today()
    manual = [{'meal': 'Сніданок', 'quantity': 100, 'unit': 'г',
               'calories': 300, 'protein': 10, 'fat': 5, 'carbs': 50}]
    targets = {'calories': 2200, 'protein': 150, 'fat': 75, 'carbs': 230}
    item = SimpleNamespace(product_id=1, name='Рис', meal='meal_2', meal_label='Обід',
                           quantity=100, unit='г', weight_basis='dry')
    result = SimpleNamespace(status='optimal', items=[item],
                             totals={'calories': 1900, 'protein': 140, 'fat': 70, 'carbs': 180})
    fake_db = SimpleNamespace(nutrition_auto_meals=AsyncMock(return_value=[
        {'name': 'Сніданок', 'meal_key': 'meal_1'}, {'name': 'Обід', 'meal_key': 'meal_2'}]))
    generate = AsyncMock(return_value=(result, None, '', None, 'rest'))
    monkeypatch.setattr(bot, 'db', fake_db)
    monkeypatch.setattr(bot, 'generate_custom_nutrition_day', generate)
    day = {'date': today.isoformat(), 'diet_type': 'rest', 'settings_hash': 'old', 'targets': targets}
    contexts = {today.isoformat(): {'diet_type': 'rest', 'targets': targets, 'manual': manual}}
    updates, skipped = asyncio.run(bot.build_week_adaptation({'id': 1}, 1, {'days_json': json.dumps([day])}, contexts, 'new'))
    assert not skipped
    assert generate.await_args.kwargs['completed_meals'] == {'meal_1'}
    assert generate.await_args.kwargs['remaining_targets']['calories'] == 1900
    assert updates[0]['remaining_only']
    assert updates[0]['totals']['calories'] == 2200
    assert updates[0]['remaining_totals']['calories'] == 1900
