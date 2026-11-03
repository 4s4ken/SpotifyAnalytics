from collections import Counter
from typing import Any
import pandas as pd
from music_analyzer.domain.models import Playlist


def analyze(playlist: Playlist) -> dict[str, Any]:
    if not playlist.tracks:
        return {"playlist": playlist.name, "track_count": 0, "unique_artists": 0, "top_artists": [], "genres": [], "unknown_genre_tracks": 0, "artist_diversity": 0.0}
    names = {artist.casefold(): artist for t in reversed(playlist.tracks) for artist in t.artists()}
    frame = pd.DataFrame([{"artist": artist.casefold(), "title": t.title} for t in playlist.tracks for artist in t.artists()])
    artist_counts = frame.groupby("artist", dropna=False).size().reset_index(name="count")
    artist_counts = artist_counts.sort_values(["count", "artist"], ascending=[False, True])
    artist_counts["artist"] = artist_counts["artist"].map(names)
    genre_counts = Counter(g for t in playlist.tracks for g in set(t.genres))
    return {"playlist": playlist.name, "track_count": len(playlist.tracks),
            "unique_artists": int(frame["artist"].nunique()),
            "artist_diversity": float(frame["artist"].nunique() / len(frame)),
            "top_artists": artist_counts.head(10).to_dict(orient="records"),
            "genres": [{"genre": k, "count": v} for k, v in sorted(genre_counts.items(), key=lambda x: (-x[1], x[0]))],
            "unknown_genre_tracks": sum(not t.genres for t in playlist.tracks)}
