import asyncio

from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter


async def deliver_reminder(send, *, sleep=asyncio.sleep, attempts=3):
    """Retry explicit rate limits only. An ambiguous timeout may have delivered."""
    for attempt in range(attempts):
        try:
            await send()
            return "sent"
        except TelegramRetryAfter as exc:
            if attempt + 1 == attempts:
                return "retry_exhausted"
            await sleep(max(1, exc.retry_after))
        except TelegramForbiddenError:
            return "blocked"
        except TelegramNetworkError:
            return "unknown"
    return "retry_exhausted"
