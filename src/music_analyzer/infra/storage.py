import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator
from typing import Any
from music_analyzer.domain.models import Playlist, Track


class InvalidPlaylistError(ValueError):
    """The input file does not contain a valid playlist."""


@contextmanager
def atomic_text_writer(path: Path) -> Iterator[Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".playlist-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            yield stream
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def save_playlist(playlist: Playlist, path: Path) -> None:
    data = {"name": playlist.name, "source": playlist.source, "collection_complete": playlist.collection_complete,
            "tracks": [{"title": t.title, "artist": t.artist, "genres": list(t.genres),
                        "spotify_id": t.spotify_id, "additional_artists": list(t.additional_artists),
                        "cover_url": t.cover_url} for t in playlist.tracks]}
    with atomic_text_writer(path) as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)


def load_playlist(path: Path, *, max_tracks: int | None = None) -> Playlist:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as exc:
        raise InvalidPlaylistError("Сохраните JSON плейлиста в кодировке UTF-8.") from exc
    except json.JSONDecodeError as exc:
        raise InvalidPlaylistError(
            f"Некорректный JSON: строка {exc.lineno}, столбец {exc.colno}."
        ) from exc
    except RecursionError as exc:
        raise InvalidPlaylistError("Слишком глубокая вложенность JSON.") from exc

    if not isinstance(data, dict) or not isinstance(data.get("tracks"), list):
        raise InvalidPlaylistError("Нужен JSON плейлиста с массивом tracks.")
    if max_tracks is not None and len(data["tracks"]) > max_tracks:
        raise InvalidPlaylistError(f"В одном JSON допускается не больше {max_tracks} треков.")
    if not isinstance(data.get("name", "Playlist"), str):
        raise InvalidPlaylistError("Название плейлиста должно быть строкой.")
    for index, track in enumerate(data["tracks"], 1):
        if not isinstance(track, dict):
            raise InvalidPlaylistError(f"Трек {index}: нужна запись с title и artist.")
        if any(not isinstance(track.get(key), str) or not track[key].strip() for key in ("title", "artist")):
            raise InvalidPlaylistError(f"Трек {index}: title и artist должны быть непустыми строками.")
        for key in ("genres", "additional_artists"):
            items = track.get(key, [])
            if not isinstance(items, list) or any(not isinstance(item, str) or not item.strip() for item in items):
                raise InvalidPlaylistError(f"Трек {index}: {key} должен быть списком непустых строк.")

    tracks = [
        Track(
            title=item["title"],
            artist=item["artist"],
            genres=tuple(item.get("genres", [])),
            spotify_id=item.get("spotify_id"),
            additional_artists=tuple(item.get("additional_artists", [])),
            cover_url=item.get("cover_url"),
        )
        for item in data["tracks"]
    ]
    return Playlist(
        name=data.get("name", "Playlist"),
        tracks=tracks,
        source=data.get("source", ""),
        collection_complete=data.get("collection_complete"),
    )
