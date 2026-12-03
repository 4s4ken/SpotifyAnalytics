"""Подготовка данных для Telegram без зависимости от aiogram."""
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import re

import httpx

from music_analyzer.domain.models import Playlist
from music_analyzer.infra.genres import MusicBrainzGenres, normalize_name
from music_analyzer.infra.reports import write_report
from music_analyzer.infra.storage import InvalidPlaylistError, load_playlist, save_playlist
from music_analyzer.services.analytics import analyze

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_TRACKS = 10000


def playlist_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if (parsed.scheme != "https" or parsed.netloc != "open.spotify.com"
            or not re.fullmatch(r"/playlist/[A-Za-z0-9]{22}/?", parsed.path)):
        raise ValueError("Нужна ссылка https://open.spotify.com/playlist/… на публичный плейлист.")
    # Убираем параметры расшаривания и любые фрагменты.
    return f"https://open.spotify.com{parsed.path.rstrip('/')}"


def load_uploaded_playlist(path: Path) -> Playlist:
    """Применяет ограничения Telegram при чтении плейлиста."""
    if path.stat().st_size > MAX_FILE_SIZE:
        raise InvalidPlaylistError("Максимальный размер JSON — 10 МБ.")
    return load_playlist(path, max_tracks=MAX_TRACKS)


def enrich_for_bot(playlist: Playlist) -> tuple[Playlist, dict[str, str]]:
    """Сбой музыкального сервиса не должен лишать пользователя всей аналитики."""
    tracks = []
    with MusicBrainzGenres() as service:
        for track in playlist.tracks:
            labels = set(track.genres)
            for artist in track.artists():
                key = normalize_name(artist)
                try:
                    labels.update(service.lookup(artist))
                except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
                    service.cache[key] = ()
                    service.reasons[key] = (
                        f"http_{exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError)
                        else "network_error" if isinstance(exc, httpx.HTTPError) else "invalid_response"
                    )
            tracks.append(replace(track, genres=tuple(sorted(labels))))
        return replace(playlist, tracks=tracks), dict(service.reasons)


@dataclass
class AnalysisResult:
    playlist: Playlist
    report: dict[str, Any]
    directory: Path
    notes: list[str]


def save_result(playlist: Playlist, directory: Path, notes: list[str]) -> AnalysisResult:
    from charts import render_chart

    directory.mkdir(parents=True, exist_ok=True)
    save_playlist(playlist, directory / "enriched.json")
    report = analyze(playlist)
    write_report(report, directory / "report.json")
    render_chart(report, directory / "charts.png")
    return AnalysisResult(playlist, report, directory, notes)
