import re
from typing import TYPE_CHECKING
from music_analyzer.domain.models import Playlist, Track

if TYPE_CHECKING:
    from playwright.sync_api import Locator


def extract_track(row: "Locator") -> Track | None:
    links = row.locator('a[href*="/track/"]')
    artist_links = row.locator('a[href*="/artist/"]')
    if not links.count() or not artist_links.count():
        return None
    title = links.first.inner_text(timeout=3000).strip()
    artists = tuple(dict.fromkeys(name.strip() for name in artist_links.all_inner_texts() if name.strip()))
    if not title or not artists:
        return None
    href = links.first.get_attribute("href") or ""
    match = re.search(r"/track/([A-Za-z0-9]+)", href)
    images = row.locator("img")
    cover_url = images.first.get_attribute("src") if images.count() else None
    return Track(title, artists[0], (), match.group(1) if match else None, artists[1:], cover_url)


def scrape_playlist(url: str, *, max_scrolls: int = 100, headless: bool = True) -> Playlist:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.locator('[data-testid="tracklist-row"]').first.wait_for(timeout=15000)
            title = page.title().split(" - playlist by ")[0].strip()
            collected: list[Track] = []
            seen: set[tuple[str, str, str | None]] = set()
            stagnant = 0
            for _ in range(max_scrolls):
                previous = len(collected)
                rows = page.locator('[data-testid="tracklist-row"]')
                for i in range(rows.count()):
                    track = extract_track(rows.nth(i))
                    if track is not None:
                        key = (track.artist, track.title, track.spotify_id)
                        if key not in seen:
                            seen.add(key)
                            collected.append(track)
                page.mouse.move(1000, 650)
                page.mouse.wheel(0, 1200)
                page.wait_for_timeout(650)
                stagnant = stagnant + 1 if len(collected) == previous else 0
                if stagnant >= 7:
                    break
            return Playlist(title, collected, url)
        finally:
            browser.close()

