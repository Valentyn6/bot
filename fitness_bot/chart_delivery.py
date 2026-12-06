from __future__ import annotations

import logging
from pathlib import Path

from aiogram.types import BufferedInputFile, CallbackQuery

from .db import Database


logger = logging.getLogger(__name__)
LAST_GRAPH_PURPOSE = "last_graph"


async def remove_last_graph(bot, db: Database, telegram_id: int) -> None:
    """Delete the active graph when the user navigates away from chart screens."""
    previous = await db.chat_message_ref(telegram_id, LAST_GRAPH_PURPOSE)
    if not previous:
        return
    try:
        await bot.delete_message(chat_id=previous["chat_id"], message_id=previous["message_id"])
    except Exception:
        logger.info("Could not remove chart message %s on navigation", previous["message_id"], exc_info=True)
    finally:
        await db.delete_chat_message_ref(telegram_id, LAST_GRAPH_PURPOSE)


async def send_graph(
    callback: CallbackQuery,
    db: Database,
    path: Path,
    filename: str,
    caption: str,
    *,
    as_photo: bool = False,
) -> None:
    """Send a chart and remove the last chart in this chat, even across FSM resets."""
    previous = await db.chat_message_ref(callback.from_user.id, LAST_GRAPH_PURPOSE)
    file = BufferedInputFile(path.read_bytes(), filename=filename)
    if as_photo:
        sent = await callback.message.answer_photo(file, caption=caption)
    else:
        sent = await callback.message.answer_document(file, caption=caption)

    await db.save_chat_message_ref(callback.from_user.id, LAST_GRAPH_PURPOSE, sent.chat.id, sent.message_id)
    if previous:
        try:
            await callback.bot.delete_message(chat_id=previous["chat_id"], message_id=previous["message_id"])
        except Exception:
            # The new chart has already been delivered; cleanup should not fail the action.
            logger.info("Could not remove previous chart message %s", previous["message_id"], exc_info=True)
