"""SQLite-backed storage for ordinary dialog states."""
import json
from dataclasses import astuple

import aiosqlite
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey


class DialogStorage(BaseStorage):
    def __init__(self, path: str):
        self.path = path
        self._temporary_states = {}
        self._temporary_data = {}

    def _key(self, key: StorageKey) -> str:
        return json.dumps(astuple(key), separators=(",", ":"))

    async def _read(self, key, column):
        async with aiosqlite.connect(self.path) as db:
            await db.execute("CREATE TABLE IF NOT EXISTS dialogs (key TEXT PRIMARY KEY, state TEXT, data TEXT)")
            async with db.execute(f"SELECT {column} FROM dialogs WHERE key=?", (self._key(key),)) as cursor:
                row = await cursor.fetchone()
            await db.commit()
            return row[0] if row else None

    async def _write(self, key, column, value):
        async with aiosqlite.connect(self.path) as db:
            await db.execute("CREATE TABLE IF NOT EXISTS dialogs (key TEXT PRIMARY KEY, state TEXT, data TEXT)")
            await db.execute(f"INSERT INTO dialogs(key,{column}) VALUES (?,?) "
                             f"ON CONFLICT(key) DO UPDATE SET {column}=excluded.{column}", (self._key(key), value))
            await db.commit()

    async def set_state(self, key: StorageKey, state: StateType = None):
        value = state.state if hasattr(state, "state") else state
        # Restore uploads contain a complete database and must be uploaded again.
        if value and "backup_restore" in value:
            self._temporary_states[key] = value
            await self._write(key, "state", None)
            return
        self._temporary_states.pop(key, None)
        await self._write(key, "state", value)

    async def get_state(self, key: StorageKey):
        if key in self._temporary_states:
            return self._temporary_states[key]
        return await self._read(key, "state")

    async def set_data(self, key: StorageKey, data):
        clean = dict((k, v) for k, v in data.items() if k not in ("restore_database", "restore_details"))
        temporary = dict((k, v) for k, v in data.items() if k in ("restore_database", "restore_details"))
        if temporary:
            self._temporary_data[key] = temporary
        else:
            self._temporary_data.pop(key, None)
        await self._write(key, "data", json.dumps(clean, ensure_ascii=False))

    async def get_data(self, key: StorageKey):
        data = json.loads(await self._read(key, "data") or "{}")
        return {**data, **self._temporary_data.get(key, {})}

    async def close(self):
        self._temporary_states.clear()
        self._temporary_data.clear()
