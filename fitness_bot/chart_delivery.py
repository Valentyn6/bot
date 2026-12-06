from __future__ import annotations

import logging
from pathlib import Path

from aiogram.types import BufferedInputFile, CallbackQuery


logger = logging.getLogger(__name__)
_LAST_GRAPH_BY_CHAT: dict[tuple[int, int], tuple[int, int]] = {}


async def remove_last_graph(bot, chat_id: int) -> None:
    """Delete the active graph when the user navigates away from chart screens."""
    key = (bot.id, chat_id)
    previous = _LAST_GRAPH_BY_CHAT.pop(key, None)
    if not previous:
        return
    old_chat_id, old_message_id = previous
    try:
        await bot.delete_message(chat_id=old_chat_id, message_id=old_message_id)
    except Exception:
        logger.info("Could not remove chart message %s on navigation", old_message_id, exc_info=True)


async def send_graph(
    callback: CallbackQuery,
    path: Path,
    filename: str,
    caption: str,
    *,
    as_photo: bool = False,
) -> None:
    """Send a chart and remove the last chart in this chat, even across FSM resets."""
    key = (callback.bot.id, callback.message.chat.id)
    old_chat_id, old_message_id = _LAST_GRAPH_BY_CHAT.get(key, (None, None))
    file = BufferedInputFile(path.read_bytes(), filename=filename)
    if as_photo:
        sent = await callback.message.answer_photo(file, caption=caption)
    else:
        sent = await callback.message.answer_document(file, caption=caption)

    _LAST_GRAPH_BY_CHAT[key] = (sent.chat.id, sent.message_id)
    if old_chat_id and old_message_id:
        try:
            await callback.bot.delete_message(chat_id=old_chat_id, message_id=old_message_id)
        except Exception:
            # The new chart has already been delivered; cleanup should not fail the action.
            logger.info("Could not remove previous chart message %s", old_message_id, exc_info=True)
