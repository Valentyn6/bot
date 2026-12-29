import asyncio

from aiogram.fsm.storage.base import StorageKey

from fitness_bot.dialog_storage import DialogStorage
from fitness_bot.nutrition_planner import _maximum_steps


def test_dialog_survives_new_storage_instance(tmp_path):
    async def scenario():
        path = str(tmp_path / 'dialogs.sqlite3')
        key = StorageKey(bot_id=123, chat_id=1, user_id=1)
        first = DialogStorage(path)
        await first.set_state(key, 'InputFlow:weight')
        await first.set_data(key, {'field': 'weight'})
        second = DialogStorage(path)
        assert await second.get_state(key) == 'InputFlow:weight'
        assert await second.get_data(key) == {'field': 'weight'}
        await second.set_state(key, None)
        await second.set_data(key, {})
        await first.set_state(key, 'InputFlow:backup_restore_confirm')
        await first.set_data(key, {'restore_database': b'test', 'restore_details': {}})
        assert (await first.get_data(key))['restore_database'] == b'test'
        assert await first.get_state(key) == 'InputFlow:backup_restore_confirm'
        assert await second.get_state(key) is None
        assert 'restore_database' not in await second.get_data(key)
    asyncio.run(scenario())


def test_fractional_maximum_steps():
    assert _maximum_steps(0.3, 0.1) == 3
    assert _maximum_steps(0.29, 0.1) == 2
