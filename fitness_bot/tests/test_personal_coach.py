import asyncio
from datetime import date

from fitness_bot.db import Database
from fitness_bot.personal_coach import experiment_result, recommendation


def test_experiment_needs_both_groups_and_pairs_next_day():
    exp = {'kind': 'early', 'start_date': '2026-12-01', 'end_date': '2026-12-14'}
    checks = [{'log_date': '2026-12-01', 'completed': 1}, {'log_date': '2026-12-02', 'completed': 0}]
    moods = [{'entry_date': '2026-12-02', 'mood': 5}, {'entry_date': '2026-12-03', 'mood': 2}]
    text = experiment_result(exp, checks, moods, [])
    assert '1 дн.' in text and '3 дні' in text


def test_recommendations_respect_mutes_and_missing_data():
    sleep = [{'asleep_sec': 6 * 3600}] * 3
    assert recommendation(date(2026, 12, 1), sleep, [], {}, [], [])[0] == 'sleep'
    assert recommendation(date(2026, 12, 1), sleep, [], {}, [], [], {'sleep'}) is None
    assert recommendation(date(2026, 12, 1), [], [], {}, [], []) is None


def test_coach_records_are_scoped_and_schedule_claimed_once(tmp_path):
    async def run():
        db = Database(str(tmp_path / 'coach.sqlite3'))
        await db.connect()
        try:
            for user in (1, 2):
                await db.ensure_account(user)
            pid = await db.create_profile(1)
            assert await db.create_experiment(1, pid, 'walk', '2026-12-01', '2026-12-14')
            assert not await db.create_experiment(1, pid, 'walk', '2026-12-01', '2026-12-14')
            eid = (await db.personal_experiments(1))[0]['id']
            assert not await db.experiment_check(2, eid, '2026-12-02', 1)
            assert await db.experiment_check(1, eid, '2026-12-02', 1)
            assert await db.experiment_check(1, eid, '2026-12-02', 0)
            assert len(await db.experiment_checks(1, eid)) == 1
            await db.set_recommendation_time(1, '09:00')
            assert await db.claim_recommendation(1, '09:00', '2026-12-02')
            assert not await db.claim_recommendation(1, '09:00', '2026-12-02')
            await db.mute_recommendation(1, 'sleep', '2026-12-31')
            assert await db.recommendation_mutes(1, '2026-12-02') == {'sleep'}
            assert not await db.recommendation_mutes(2, '2026-12-02')
        finally:
            await db.close()
    asyncio.run(run())
