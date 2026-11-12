from dataclasses import dataclass, field


@dataclass
class Track:
    title: str
    artist: str
    genres: tuple[str, ...] = ()
    spotify_id: str | None = None
    additional_artists: tuple[str, ...] = ()
    cover_url: str | None = None

    def artists(self) -> tuple[str, ...]:
        return self.artist, *self.additional_artists

    def key(self) -> tuple[str, str]:
        return self.artist.casefold().strip(), self.title.casefold().strip()


@dataclass
class Playlist:
    name: str
    tracks: list[Track] = field(default_factory=list)
    source: str = ""
    collection_complete: bool | None = None
