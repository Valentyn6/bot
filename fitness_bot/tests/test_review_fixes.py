import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from fitness_bot.finance.service import FinanceService


def test_profile_photo_prompts_for_text():
    from fitness_bot import bot

    async def scenario():
        message = MagicMock()
        message.text = None
        message.from_user.id = 1
        message.answer = AsyncMock()
        state = MagicMock()
        state.get_data = AsyncMock(return_value={'field': 'weight'})
        original = bot.account_profile
        try:
            bot.account_profile = AsyncMock(return_value={})
            await bot.profile_value(message, state)
            message.answer.assert_awaited_once()
        finally:
            bot.account_profile = original
    asyncio.run(scenario())


def test_solver_runs_outside_event_loop(monkeypatch):
    import threading
    from fitness_bot import bot

    def solver():
        return threading.get_ident()

    monkeypatch.setattr(bot, 'generate_day_plan', solver)

    async def scenario():
        assert await bot.solve_nutrition_plan() != threading.get_ident()
    asyncio.run(scenario())

from fitness_bot.db import Database


def test_parallel_goal_contributions(tmp_path):
    async def scenario():
        db = Database(str(tmp_path / 'goals.sqlite3'))
        await db.connect()
        try:
            await db.ensure_account(1)
            goal = await db.create_goal(1, {'title': 'Test', 'target_value': 1000})
            results = await asyncio.gather(*(db.add_goal_contribution(1, goal, 1) for _ in range(20)))
            assert all(results)
            assert await db.goal_progress(1, goal) == 20
        finally:
            await db.close()

    asyncio.run(scenario())


def test_sync_preserves_existing_category_and_uses_utc(tmp_path, monkeypatch):
    class FakeClient:
        def __init__(self, token):
            pass

        async def client_info(self):
            return {'accounts': [{'id': 'card', 'currencyCode': 980, 'balance': 0}], 'jars': []}

        async def statement(self, account_id, days):
            return [{'id': 'tx', 'description': 'Переказ на картку', 'amount': -100,
                     'currencyCode': 980, 'time': 0}]

    monkeypatch.setattr('fitness_bot.finance.service.MonobankClient', FakeClient)
    monkeypatch.setattr('fitness_bot.finance.service.decrypt_token', lambda _: 'fake')

    async def scenario():
        db = Database(str(tmp_path / 'finance.sqlite3'))
        await db.connect()
        try:
            await db.ensure_account(1)
            await db.save_monobank_account(1, 'fake', 'fake')
            service = FinanceService(db)
            assert await service.sync(1) == 1
            row = (await db.finance_transactions(1))[0]
            assert row['occurred_at'] == datetime.fromtimestamp(0, timezone.utc).replace(tzinfo=None).isoformat()
            other = next(c['id'] for c in await db.finance_categories(1) if 'Інше' in c['name'])
            assert await db.update_transaction_category(1, row['id'], other)
            assert await service.sync(1) == 0
            assert (await db.finance_transactions(1))[0]['category_id'] == other
        finally:
            await db.close()
    asyncio.run(scenario())
