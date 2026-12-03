import time
import os
import sys
import httpx
from music_analyzer.domain.models import Playlist, Track

GENRE_HINTS = {"rock", "pop", "hip hop", "hip-hop", "rap", "electronic", "indie", "metal", "jazz", "classical", "folk", "punk", "alternative", "r&b", "soul", "blues", "dance", "ambient", "techno", "house", "country", "reggae", "funk", "disco", "ost"}


def normalize_name(name: str) -> str:
    return " ".join(name.split()).casefold()


class MusicBrainzGenres:
    def __init__(self, *, delay: float = 1.1) -> None:
        self.delay = delay
        self.cache: dict[str, tuple[str, ...]] = {}
        self.reasons: dict[str, str] = {}
        self.client = httpx.Client(timeout=15, headers={"User-Agent": os.environ.get("MUSICBRAINZ_USER_AGENT", "PlaylistMusicAnalyzer/0.1 (educational project)"), "Accept": "application/json"})
        self._last_request = 0.0

    def __enter__(self) -> "MusicBrainzGenres":
        return self

    def __exit__(self, *_args: object) -> None:
        self.client.close()

    def _get(self, url: str, params: dict[str, str] | None = None) -> dict[str, object]:
        elapsed = time.monotonic() - self._last_request
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        try:
            response = self.client.get(url, params=params)
            response.raise_for_status()
            return response.json()
        finally:
            self._last_request = time.monotonic()

    def lookup(self, artist: str) -> tuple[str, ...]:
        key = normalize_name(artist)
        if key in self.cache:
            return self.cache[key]
        escaped = " ".join(artist.split()).replace("\\", "\\\\").replace('"', '\\"')
        # An unfielded search includes artist names, sort names and aliases.
        result = self._get("https://musicbrainz.org/ws/2/artist", {"query": f'"{escaped}"', "fmt": "json", "limit": "25"})
        raw_candidates = result.get("artists")
        candidates = raw_candidates if isinstance(raw_candidates, list) else []
        matches: dict[str, dict] = {}
        for candidate in candidates:
            if not isinstance(candidate, dict) or not isinstance(candidate.get("id"), str):
                continue
            names = [candidate.get("name"), candidate.get("sort-name")]
            aliases = candidate.get("aliases", [])
            if isinstance(aliases, list):
                names.extend(alias.get("name") for alias in aliases if isinstance(alias, dict))
            if any(isinstance(name, str) and normalize_name(name) == key for name in names):
                matches[candidate["id"]] = candidate
        if not matches:
            return self._unknown(artist, "no_match")
        if len(matches) > 1:
            return self._unknown(artist, "ambiguous")
        count = result.get("count", len(candidates))
        if isinstance(count, (int, str)) and int(count) > 25:
            return self._unknown(artist, "search_truncated")
        match = next(iter(matches.values()))
        genres: tuple[str, ...] = ()
        detail = self._get(f'https://musicbrainz.org/ws/2/artist/{match["id"]}', {"inc": "genres+tags", "fmt": "json"})
        official = detail.get("genres", [])
        if isinstance(official, list):
            genres = tuple(sorted({normalize_name(tag["name"]) for tag in official
                                   if isinstance(tag, dict) and isinstance(tag.get("name"), str) and tag["name"].strip()}))
        if not genres:
            tags = detail.get("tags", [])
            if isinstance(tags, list):
                genres = tuple(sorted({normalize_name(tag["name"]) for tag in tags
                                       if isinstance(tag, dict) and isinstance(tag.get("name"), str)
                                       and normalize_name(tag["name"]) in GENRE_HINTS}))
        if not genres:
            return self._unknown(artist, "no_genres")
        self.cache[key] = genres
        self.reasons[key] = "found"
        return genres

    def _unknown(self, artist: str, reason: str) -> tuple[str, ...]:
        key = normalize_name(artist)
        self.cache[key] = ()
        self.reasons[key] = reason
        descriptions = {
            "no_match": "artist name or alias not found",
            "ambiguous": "several artists match this name",
            "search_truncated": "too many search results to identify the artist safely",
            "no_genres": "artist found, but no suitable genre labels",
            "http_503": "service temporarily unavailable (503)",
        }
        print(f"MusicBrainz: {artist}: {descriptions[reason]}", file=sys.stderr)
        return ()


def enrich_playlist(playlist: Playlist, service: MusicBrainzGenres) -> Playlist:
    tracks: list[Track] = []
    for track in playlist.tracks:
        labels: set[str] = set(track.genres)
        for artist in track.artists():
            try:
                labels.update(service.lookup(artist))
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 503:
                    raise
                service._unknown(artist, "http_503")
        tracks.append(Track(track.title, track.artist, tuple(sorted(labels)), track.spotify_id, track.additional_artists, track.cover_url))
    return Playlist(playlist.name, tracks, playlist.source, playlist.collection_complete)
