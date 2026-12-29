import asyncio
from unittest.mock import AsyncMock

from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter

from fitness_bot.reminder_delivery import deliver_reminder


def test_delivery_does_not_retry_ambiguous_or_blocked():
    async def scenario():
        for error in (TelegramNetworkError(method=None, message="timeout"),
                      TelegramForbiddenError(method=None, message="blocked")):
            send = AsyncMock(side_effect=error)
            await deliver_reminder(send, sleep=AsyncMock())
            assert send.await_count == 1
    asyncio.run(scenario())


def test_delivery_retries_rate_limit_with_delay():
    async def scenario():
        send = AsyncMock(side_effect=[TelegramRetryAfter(method=None, message="limit", retry_after=2), None])
        sleep = AsyncMock()
        assert await deliver_reminder(send, sleep=sleep) == "sent"
        sleep.assert_awaited_once_with(2)
    asyncio.run(scenario())
