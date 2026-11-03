import time
import os
import httpx
from music_analyzer.domain.models import Playlist, Track

GENRE_HINTS = {"rock", "pop", "hip hop", "hip-hop", "rap", "electronic", "indie", "metal", "jazz", "classical", "folk", "punk", "alternative", "r&b", "soul", "blues", "dance", "ambient", "techno", "house", "country", "reggae", "funk", "disco", "ost"}


class MusicBrainzGenres:
    def __init__(self, *, delay: float = 1.1) -> None:
        self.delay = delay
        self.cache: dict[str, tuple[str, ...]] = {}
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
        key = artist.casefold().strip()
        if key in self.cache:
            return self.cache[key]
        escaped = artist.replace('"', ' ')
        result = self._get("https://musicbrainz.org/ws/2/artist", {"query": f'artist:"{escaped}"', "fmt": "json", "limit": "5"})
        candidates = result.get("artists", [])
        matches = [a for a in candidates if isinstance(a, dict) and str(a.get("name", "")).casefold() == key] if isinstance(candidates, list) else []
        match = matches[0] if len(matches) == 1 else None
        genres: tuple[str, ...] = ()
        if isinstance(match, dict) and isinstance(match.get("id"), str):
            detail = self._get(f'https://musicbrainz.org/ws/2/artist/{match["id"]}', {"inc": "genres+tags", "fmt": "json"})
            tags = detail.get("genres", []) or detail.get("tags", [])
            if isinstance(tags, list):
                names = [str(tag.get("name", "")).casefold().strip() for tag in tags if isinstance(tag, dict)]
                genres = tuple(sorted({n for n in names if n in GENRE_HINTS}))
        self.cache[key] = genres
        return genres


def enrich_playlist(playlist: Playlist, service: MusicBrainzGenres) -> Playlist:
    tracks: list[Track] = []
    for track in playlist.tracks:
        labels: set[str] = set(track.genres)
        for artist in track.artists():
            labels.update(service.lookup(artist))
        tracks.append(Track(track.title, track.artist, tuple(sorted(labels)), track.spotify_id, track.additional_artists))
    return Playlist(playlist.name, tracks, playlist.source, playlist.collection_complete)
