from datetime import date, timedelta

from fitness_bot.insights import payment_candidates, project_payments, recurring_payments, shift_month, sleep_patterns, training_progress


def test_sleep_pairs_with_next_day_and_requires_enough_observations():
    start = date(2026, 12, 1)
    sleeps = [{'log_date': (start + timedelta(days=i)).isoformat(), 'asleep_sec': (6 if i < 3 else 8) * 3600}
              for i in range(6)]
    steps = [{'log_date': (start + timedelta(days=i + 1)).isoformat(), 'steps': 4000 if i < 3 else 8000}
             for i in range(6)]
    assert not sleep_patterns(sleeps[:2], steps, [], [])
    result = sleep_patterns(sleeps, steps, [], [])
    assert len(result) == 1 and '4000.0' in result[0] and '8000.0' in result[0]


def test_food_piece_units_and_missing_data():
    start = date(2026, 12, 1)
    sleeps = [{'log_date': (start + timedelta(days=i)).isoformat(), 'asleep_sec': (6 if i < 3 else 8) * 3600}
              for i in range(6)]
    food = [{'log_date': (start + timedelta(days=i + 1)).isoformat(), 'quantity': 2, 'unit': 'шт', 'calories': 87}
            for i in range(6)]
    assert '174.0' in sleep_patterns(sleeps, [], [], [], food)[0]


def test_training_records_and_plateau():
    rows = [{'exercise_name': 'Жим', 'session_date': f'2026-12-{day:02}', 'weight': weight}
            for day, weight in [(1, 50), (8, 50), (16, 50)]]
    result = training_progress(rows)[0]
    assert result['plateau'] and not result['new_record']
    rows.append({'exercise_name': 'Жим', 'session_date': '2026-12-20', 'weight': 55})
    assert training_progress(rows)[0]['new_record']
    assert not training_progress(rows)[0]['plateau']


def test_recurring_monthly_and_weekly_and_currency():
    def payment(day, amount=-10000, currency=980, name='Підписка'):
        return {'local_date': day, 'amount_minor': amount, 'currency_code': currency, 'description': name}
    rows = [payment('2026-10-31'), payment('2026-11-30'),
            payment('2026-12-01', -500, 840, 'Сервіс'), payment('2026-12-08', -500, 840, 'Сервіс'),
            payment('2026-12-15', -500, 840, 'Сервіс')]
    result = recurring_payments(rows, date(2026, 12, 16))
    assert any(p['date'] == date(2026, 12, 30) and p['currency'] == 980 for p in result)
    assert sum(p['currency'] == 840 for p in result) == 4
    assert shift_month(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert not recurring_payments([payment('2026-10-01'), payment('2026-10-02')], date(2026, 10, 3))


def test_candidates_with_variable_amounts_other_purchases_and_missing_month():
    def payment(day, amount):
        return {'local_date': day, 'amount_minor': -amount, 'currency_code': 980, 'description': 'Інтернет'}
    rows = [payment('2026-08-05', 30000), payment('2026-09-06', 42000),
            payment('2026-09-17', 1500), payment('2026-11-05', 39000)]
    found = payment_candidates(rows, date(2026, 11, 7))
    assert len(found) == 1 and found[0]['count'] == 3 and found[0]['cadence'] == 'month'
    assert found[0]['min_amount'] == 30000 and found[0]['max_amount'] == 42000
    assert project_payments(found, date(2026, 11, 7))[0]['date'] == date(2026, 12, 5)


def test_candidates_do_not_project_overdue_or_same_day_noise():
    rows = [{'local_date': day, 'amount_minor': -1000, 'currency_code': 980, 'description': 'Сервіс'}
            for day in ('2026-10-01', '2026-11-01', '2026-11-01')]
    found = payment_candidates(rows, date(2026, 12, 20))
    assert len(found) == 1 and found[0]['overdue']
    assert not project_payments(found, date(2026, 12, 20))
    assert not payment_candidates(rows[1:], date(2026, 11, 2))


def test_processor_prefix_does_not_split_merchant():
    rows = [{'local_date': day, 'amount_minor': -10000, 'currency_code': 980, 'description': name}
            for day, name in [('2026-10-05', 'LIQPAY*Internet'), ('2026-11-05', 'Internet')]]
    found = payment_candidates(rows, date(2026, 11, 6))
    assert len(found) == 1 and found[0]['count'] == 2


def test_recurring_decisions_persist_per_user(tmp_path):
    import asyncio
    from fitness_bot.db import Database

    async def scenario():
        db = Database(str(tmp_path / 'decisions.sqlite3'))
        await db.connect()
        try:
            await db.ensure_account(1)
            await db.ensure_account(2)
            await db.set_recurring_decision(1, 'key', 'confirmed')
            assert await db.recurring_decisions(1) == {'key': 'confirmed'}
            assert not await db.recurring_decisions(2)
            await db.set_recurring_decision(1, 'key', 'ignored')
            await db.set_recurring_decision(1, 'key', None)
            assert not await db.recurring_decisions(1)
        finally:
            await db.close()
    asyncio.run(scenario())


def test_insight_queries_are_scoped_and_exclude_transfers(tmp_path):
    import asyncio
    from fitness_bot.db import Database

    async def scenario():
        db = Database(str(tmp_path / 'test.sqlite3'))
        await db.connect()
        try:
            for user in (1, 2):
                await db.ensure_account(user)
            for user, transfer in ((1, 0), (1, 1), (2, 0)):
                await db.add_finance_transaction(user, {'amount_minor': -1000, 'currency_code': 980,
                    'description': 'Платіж', 'occurred_at': '2026-12-10T12:00:00',
                    'is_internal_transfer': transfer, 'source': 'cash'})
            rows = await db.insight_expenses(1, '2026-12-01', '2026-12-31')
            assert len(rows) == 1
            pid = await db.create_profile(1)
            assert not await db.insight_training_rows(pid, '2026-12-01', '2026-12-31')
            assert not await db.insight_habit_logs(1, '2026-12-01', '2026-12-31')
        finally:
            await db.close()
    asyncio.run(scenario())
