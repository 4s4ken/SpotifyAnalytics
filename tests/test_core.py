import json
from pathlib import Path

import pytest

from music_analyzer.cmd.cli import main
from music_analyzer.domain.models import Playlist, Track
from music_analyzer.infra.storage import (
    InvalidPlaylistError,
    atomic_text_writer,
    load_playlist,
    save_playlist,
)
from music_analyzer.services.analytics import analyze


def test_playlist_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "playlist.json"
    playlist = Playlist("Плейлист", [Track("Song", "Artist", ("rock",), additional_artists=("Guest",))])
    save_playlist(playlist, path)
    assert load_playlist(path) == playlist


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{", "строка 1"),
        ('{"tracks": [{"title": "Song"}]}', "Трек 1"),
        ('{"track_count": 1}', "массивом tracks"),
    ],
)
def test_invalid_playlist(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "playlist.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(InvalidPlaylistError, match=message):
        load_playlist(path)


def test_cli_rejects_invalid_playlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "playlist.json"
    path.write_text("{", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["music-analyzer", str(path)])

    assert main() == 2
    assert "строка 1" in capsys.readouterr().err
    assert not (tmp_path / "data" / "report.json").exists()


def test_cli_analyzes_saved_playlist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "playlist.json"
    save_playlist(Playlist("Example", [Track("Song", "Artist")]), path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["music-analyzer", str(path)])

    assert main() == 0
    report = json.loads((tmp_path / "data" / "report.json").read_text(encoding="utf-8"))
    assert report["track_count"] == 1


def test_analyze_collaboration_and_genres() -> None:
    playlist = Playlist("Example", [
        Track("First", "Artist", ("rock", "rock"), additional_artists=("Guest",)),
        Track("Second", "artist"),
    ])

    report = analyze(playlist)

    assert report["top_artists"] == [{"artist": "Artist", "count": 2}, {"artist": "Guest", "count": 1}]
    assert report["genres"] == [{"genre": "rock", "count": 1}]
    assert report["unknown_genre_tracks"] == 1
    assert report["artist_diversity"] == pytest.approx(2 / 3)


def test_atomic_writer_preserves_previous_file(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_text("previous", encoding="utf-8")

    with pytest.raises(RuntimeError, match="write interrupted"):
        with atomic_text_writer(path) as stream:
            stream.write("partial")
            raise RuntimeError("write interrupted")

    assert path.read_text(encoding="utf-8") == "previous"
    assert list(tmp_path.iterdir()) == [path]
