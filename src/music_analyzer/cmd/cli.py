import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from music_analyzer.infra.genres import MusicBrainzGenres, enrich_playlist
from music_analyzer.infra.reports import write_report
from music_analyzer.infra.scraper import scrape_playlist
from music_analyzer.infra.storage import InvalidPlaylistError, load_playlist, save_playlist
from music_analyzer.services.analytics import analyze


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Analyze one Spotify playlist or a saved JSON")
    parser.add_argument("source", help="Spotify playlist URL or path to playlist JSON")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.source.startswith(("https://", "http://")):
        print("Collecting Spotify tracks...", file=sys.stderr)
        playlist = scrape_playlist(args.source)
        save_playlist(playlist, Path("data/playlist.json"))
        print("Looking up artist genres...", file=sys.stderr)
        with MusicBrainzGenres() as service:
            playlist = enrich_playlist(playlist, service)
            write_report({"artists": service.reasons}, Path("data/genre_diagnostics.json"))
        save_playlist(playlist, Path("data/enriched.json"))
    else:
        try:
            playlist = load_playlist(Path(args.source))
        except InvalidPlaylistError as exc:
            print(f"Не удалось прочитать плейлист. {exc}", file=sys.stderr)
            return 2
        except OSError as exc:
            print(f"Не удалось открыть файл плейлиста: {exc}", file=sys.stderr)
            return 1
    report = analyze(playlist)
    write_report(report, Path("data/report.json"))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
