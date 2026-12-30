import asyncio
from datetime import date

from fitness_bot.charts import daily_expenses_chart
from fitness_bot.db import Database


def test_daily_expenses_kyiv_currency_and_transfers(tmp_path):
    async def run():
        db = Database(str(tmp_path / 'daily.sqlite3'))
        await db.connect()
        try:
            for uid in (1, 2):
                await db.ensure_account(uid)
            for uid, amount, code, stamp, transfer in [
                (1, -10000, 980, '2026-12-01T22:30:00', 0),
                (1, -2500, 980, '2026-12-02T10:00:00', 0),
                (1, -500, 840, '2026-12-02T11:00:00', 0),
                (1, -9000, 980, '2026-12-02T12:00:00', 1),
                (1, 3000, 980, '2026-12-02T13:00:00', 0),
                (2, -9999, 980, '2026-12-02T14:00:00', 0),
            ]:
                await db.add_finance_transaction(uid, {'amount_minor': amount, 'currency_code': code,
                    'occurred_at': stamp, 'is_internal_transfer': transfer, 'source': 'cash', 'description': 'test'})
            assert await db.daily_finance_expenses(1, '2026-12-01', '2026-12-02') == [
                {'log_date': '2026-12-02', 'currency_code': 840, 'amount_minor': 500},
                {'log_date': '2026-12-02', 'currency_code': 980, 'amount_minor': 12500},
            ]
        finally:
            await db.close()
    asyncio.run(run())


def test_daily_chart_renders_photo():
    path = daily_expenses_chart([{'log_date': '2026-12-02', 'amount_minor': 12500}], 980,
                                date(2026, 12, 1), date(2026, 12, 3))
    try:
        assert path.read_bytes().startswith(b'\x89PNG')
    finally:
        path.unlink(missing_ok=True)
