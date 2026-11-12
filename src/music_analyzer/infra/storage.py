import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator
from typing import Any
from music_analyzer.domain.models import Playlist, Track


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


def load_playlist(path: Path) -> Playlist:
    data = json.loads(path.read_text(encoding="utf-8"))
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
