"""Запуск: python bot/app.py. Токен берётся из TELEGRAM_BOT_TOKEN."""
import asyncio
from contextlib import suppress
from dataclasses import dataclass
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.filters import Command, CommandStart
from aiogram.utils.token import TokenValidationError
from dotenv import load_dotenv
from aiogram.types import (
    BotCommand, CallbackQuery, Document, FSInputFile, InlineKeyboardButton,
    InlineKeyboardMarkup, Message,
)

from music_analyzer.infra.reports import write_report
from music_analyzer.infra.scraper import scrape_playlist
from music_analyzer.infra.storage import InvalidPlaylistError, save_playlist
from pipeline import (
    AnalysisResult, MAX_FILE_SIZE, enrich_for_bot, load_uploaded_playlist,
    playlist_url, save_result,
)

DATA_ROOT = Path(__file__).resolve().parents[1] / "data" / "bot"
HELP = (
    "Отправьте ссылку на публичный плейлист Spotify или JSON с треками.\n\n"
    "Я покажу статистику и графики, а затем предложу скачать результат. "
    "Анализ большого плейлиста может занять несколько минут.\n\n"
    "JSON до 10 МБ анализируется без Spotify и MusicBrainz. "
    "Готовый report.json не подходит: нужны playlist.json или enriched.json.\n\n"
    "/status — состояние вашего задания\n/help — эта инструкция"
)


@dataclass
class Job:
    id: str
    owner: int
    status: Message
    url: str | None = None
    document: Document | None = None
    stage: str = "В очереди"


def buttons(job_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Скачать JSON", callback_data=f"json:{job_id}")],
        [InlineKeyboardButton(text="Список треков", callback_data=f"tracks:{job_id}:0")],
        [InlineKeyboardButton(text="Новый анализ", callback_data="new")],
    ])


def summary(result: AnalysisResult) -> str:
    report = result.report
    top = "\n".join(f"• {str(item['artist'])[:100]} — {item['count']}" for item in report["top_artists"][:5])
    notes = "\n\n" + "\n".join(result.notes) if result.notes else ""
    return (
        f"{result.playlist.name[:180]}\n\n"
        f"Треков: {report['track_count']}\n"
        f"Уникальных исполнителей: {report['unique_artists']}\n"
        f"Разнообразие: {report['artist_diversity']:.1%}\n"
        f"Без жанров: {report['unknown_genre_tracks']} из {report['track_count']}\n\n"
        f"Топ исполнителей:\n{top or 'Нет треков'}"
        f"{notes}\n\nЖанры — метки исполнителей, а не точные жанры каждого трека."
    )


class PlaylistBot:
    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self.router = Router()
        self.queue: asyncio.Queue[Job] = asyncio.Queue(maxsize=20)
        self.pending: dict[int, Job] = {}
        self.results: dict[str, tuple[int, int, AnalysisResult]] = {}
        # Первая версия работает только в личном чате.
        self.router.message.filter(F.chat.type == "private")
        self.router.callback_query.filter(F.message.chat.type == "private")
        self.router.message.register(self.start, CommandStart())
        self.router.message.register(self.start, Command("help"))
        self.router.message.register(self.status, Command("status"))
        self.router.message.register(self.upload, F.document)
        self.router.message.register(self.link, F.text)
        self.router.callback_query.register(self.callback)

    async def start(self, message: Message) -> None:
        await message.answer(HELP)

    async def status(self, message: Message) -> None:
        if message.from_user is None:
            return
        job = self.pending.get(message.from_user.id)
        await message.answer(f"Ваше задание: {job.stage}." if job else "Активных заданий нет. Отправьте ссылку или JSON.")

    async def enqueue(self, message: Message, url: str | None = None, document: Document | None = None) -> None:
        if message.from_user is None:
            return
        owner = message.from_user.id
        if owner in self.pending:
            await message.answer("Ваш плейлист уже в обработке или очереди. Состояние: /status")
            return
        if self.queue.full():
            await message.answer("Очередь заполнена. Попробуйте немного позже.")
            return
        # Резервируем пользователя до первого await, чтобы два сообщения не создали два задания.
        job = Job(uuid4().hex, owner, message, url, document)
        self.pending[owner] = job
        try:
            job.status = await message.answer("В очереди. Когда начнётся обработка, я обновлю это сообщение.")
            self.queue.put_nowait(job)
        except asyncio.QueueFull:
            self.pending.pop(owner, None)
            await job.status.edit_text("Очередь заполнена. Попробуйте позже.")
        except Exception:
            self.pending.pop(owner, None)
            raise

    async def link(self, message: Message) -> None:
        try:
            url = playlist_url(message.text or "")
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await self.enqueue(message, url=url)

    async def upload(self, message: Message) -> None:
        document = message.document
        if document is None or not document.file_name or not document.file_name.lower().endswith(".json"):
            await message.answer("Отправьте файл с расширением .json.")
            return
        if document.file_size and document.file_size > MAX_FILE_SIZE:
            await message.answer("Максимальный размер JSON — 10 МБ.")
            return
        await self.enqueue(message, document=document)

    async def stage(self, job: Job, text: str) -> None:
        job.stage = text
        # Ошибка обновления сообщения не должна уничтожать выполненные расчёты.
        with suppress(TelegramAPIError):
            await job.status.edit_text(text)

    async def process(self, job: Job) -> None:
        directory = DATA_ROOT / job.id
        directory.mkdir(parents=True, exist_ok=True)
        notes: list[str] = []
        if job.document:
            await self.stage(job, "Читаю JSON…")
            stream = BytesIO()
            await self.bot.download(job.document, destination=stream)
            if stream.getbuffer().nbytes > MAX_FILE_SIZE:
                raise InvalidPlaylistError("Максимальный размер JSON — 10 МБ.")
            source = directory / "input.json"
            source.write_bytes(stream.getvalue())
            playlist = await asyncio.to_thread(load_uploaded_playlist, source)
        elif job.url is not None:
            await self.stage(job, "Собираю треки Spotify…")
            playlist = await asyncio.to_thread(scrape_playlist, job.url)
            if not playlist.tracks:
                raise ValueError("Spotify не показал ни одного трека. Проверьте публичность плейлиста.")
            await asyncio.to_thread(save_playlist, playlist, directory / "playlist.json")
            notes.append("Полнота сбора Spotify не проверена; возможна частичная загрузка.")
            await self.stage(job, f"Собрано {len(playlist.tracks)} треков. Определяю жанры…")
            playlist, reasons = await asyncio.to_thread(enrich_for_bot, playlist)
            await asyncio.to_thread(write_report, {"artists": reasons}, directory / "genre_diagnostics.json")
            failures = sum(reason.startswith("http_") or reason in {"network_error", "invalid_response"} for reason in reasons.values())
            if failures:
                notes.append(f"MusicBrainz был недоступен для {failures} исполнителей. Отчёт частичный по жанрам.")
        else:
            raise ValueError("Отправьте ссылку Spotify или JSON плейлиста.")
        await self.stage(job, "Считаю статистику и строю графики…")
        result = await asyncio.to_thread(save_result, playlist, directory, notes)
        self.results[job.id] = (job.owner, job.status.chat.id, result)
        # Ограничиваем число результатов в памяти; файлы остаются на диске.
        if len(self.results) > 100:
            del self.results[next(iter(self.results))]
        await job.status.answer_photo(FSInputFile(directory / "charts.png"))
        await job.status.answer(summary(result), reply_markup=buttons(job.id))
        await self.stage(job, "Готово. Графики и результат — ниже.")

    async def worker(self) -> None:
        while True:
            job = await self.queue.get()
            try:
                await self.process(job)
            except InvalidPlaylistError as exc:
                await self.stage(job, f"Не удалось прочитать плейлист. {exc}")
            except (ValueError, KeyError, TypeError, UnicodeError) as exc:
                # Не показываем содержимое загруженных файлов и внутренних путей.
                text = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, (UnicodeError, json.JSONDecodeError)) else "Неверный формат JSON плейлиста."
                await self.stage(job, f"Не удалось выполнить анализ. {text[:300]}")
            except TelegramAPIError:
                await self.stage(job, "Не удалось отправить результат в Telegram. Попробуйте ещё раз позже.")
            except Exception as exc:
                logging.warning("Analysis failed: %s", type(exc).__name__)
                await self.stage(job, "Не удалось получить или обработать плейлист. Проверьте ссылку и публичность Spotify или отправьте сохранённый JSON.")
            finally:
                self.pending.pop(job.owner, None)
                self.queue.task_done()

    async def callback(self, query: CallbackQuery) -> None:
        message = query.message
        if not isinstance(message, Message):
            await query.answer("Результат недоступен. Запустите новый анализ.", show_alert=True)
            return
        if query.data == "new":
            await query.answer()
            await message.answer("Отправьте ссылку Spotify или JSON. Если есть активное задание, дождитесь его завершения.")
            return
        parts = (query.data or "").split(":")
        saved = self.results.get(parts[1]) if len(parts) >= 2 else None
        if not saved or saved[0] != query.from_user.id or saved[1] != message.chat.id:
            await query.answer("Результат недоступен. Запустите новый анализ.", show_alert=True)
            return
        await query.answer()
        result = saved[2]
        try:
            if parts[0] == "json":
                await message.answer_document(FSInputFile(result.directory / "report.json"), caption="Статистика")
                await message.answer_document(FSInputFile(result.directory / "enriched.json"), caption="Плейлист с треками; подходит для веб-интерфейса")
                diagnostics = result.directory / "genre_diagnostics.json"
                if diagnostics.exists():
                    await message.answer_document(FSInputFile(diagnostics), caption="Причины отсутствия жанров")
            elif parts[0] == "result":
                await message.edit_text(summary(result), reply_markup=buttons(parts[1]))
            elif parts[0] == "tracks" and len(parts) == 3:
                page = int(parts[2])
                total_pages = max(1, (len(result.playlist.tracks) + 9) // 10)
                if not 0 <= page < total_pages:
                    return
                lines = [f"Треки · страница {page + 1}/{total_pages}"]
                for index, track in enumerate(result.playlist.tracks[page * 10:(page + 1) * 10], page * 10 + 1):
                    lines.append(f"{index}. {track.title[:100]} — {', '.join(track.artists())[:120]}")
                if not result.playlist.tracks:
                    lines.append("Плейлист пуст.")
                navigation = []
                if page:
                    navigation.append(InlineKeyboardButton(text="← Назад", callback_data=f"tracks:{parts[1]}:{page - 1}"))
                if page + 1 < total_pages:
                    navigation.append(InlineKeyboardButton(text="Далее →", callback_data=f"tracks:{parts[1]}:{page + 1}"))
                rows = [navigation] if navigation else []
                rows.append([InlineKeyboardButton(text="К результату", callback_data=f"result:{parts[1]}")])
                await message.edit_text("\n\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        except (TelegramAPIError, ValueError):
            logging.warning("Could not complete result action")


async def main() -> None:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", encoding="utf-8-sig")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Укажите TELEGRAM_BOT_TOKEN в .env в корне проекта. Инструкция: bot/README.md")
    try:
        bot = Bot(token=token)
    except TokenValidationError:
        raise SystemExit("Неверный формат TELEGRAM_BOT_TOKEN. Проверьте токен из BotFather.") from None
    app = PlaylistBot(bot)
    dispatcher = Dispatcher()
    dispatcher.include_router(app.router)
    worker = None
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Начать анализ"),
            BotCommand(command="status", description="Состояние задания"),
            BotCommand(command="help", description="Инструкция"),
        ])
        worker = asyncio.create_task(app.worker())
        print("Бот запущен. Для остановки нажмите Ctrl+C.")
        await dispatcher.start_polling(bot, close_bot_session=False, allowed_updates=dispatcher.resolve_used_update_types())
    except TelegramUnauthorizedError:
        raise SystemExit("Telegram не принял токен. Проверьте TELEGRAM_BOT_TOKEN.") from None
    finally:
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    asyncio.run(main())
