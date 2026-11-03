"use strict";

const $ = (id) => document.getElementById(id);
const colors = ["#c6f477", "#b8a3eb", "#eeb47a", "#86bccc", "#e29fab", "#7fc7a1", "#d5d398", "#939bcf"];
const number = new Intl.NumberFormat("ru-RU");
const percent = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 1 });
let state = null;
let visibleTracks = 50;
let loading = false;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function integer(value, label) {
  if (!Number.isSafeInteger(value) || value < 0) throw new Error(`Поле «${label}» должно быть целым неотрицательным числом.`);
  return value;
}

function text(value, label) {
  if (typeof value !== "string" || !value.trim()) throw new Error(`В поле «${label}» нужна непустая строка.`);
  return value;
}

function stringList(value, label) {
  if (!Array.isArray(value) || value.some((item) => typeof item !== "string" || !item.trim())) {
    throw new Error(`Поле «${label}» должно быть списком непустых строк.`);
  }
  return value;
}

function sortCounts(counts, key) {
  return [...counts].map(([name, count]) => ({ [key]: name, count }))
    .sort((a, b) => b.count - a.count || a[key].localeCompare(b[key], "ru"));
}

function analyzePlaylist(data) {
  if (!Array.isArray(data.tracks)) throw new Error("В плейлисте нужен массив tracks.");
  const artists = new Map();
  const genres = new Map();
  let unknown = 0;
  let participations = 0;
  const tracks = data.tracks.map((track, index) => {
    if (!track || typeof track !== "object" || Array.isArray(track)) throw new Error(`Трек ${index + 1}: нужна запись с названием и исполнителем.`);
    const title = text(track.title, `трек ${index + 1}: title`);
    const artist = text(track.artist, `трек ${index + 1}: artist`);
    const labels = stringList(track.genres ?? [], "genres");
    const names = [artist, ...stringList(track.additional_artists ?? [], "additional_artists")];
    for (const name of names) {
      const key = name.toLocaleLowerCase();
      const previous = artists.get(key);
      artists.set(key, { name: previous?.name ?? name, count: (previous?.count ?? 0) + 1 });
      participations++;
    }
    if (!labels.length) unknown++;
    for (const genre of new Set(labels)) genres.set(genre, (genres.get(genre) ?? 0) + 1);
    return { title, artists: names, genres: labels, cover_url: track.cover_url };
  });
  const top = [...artists.values()].map((item) => ({ artist: item.name, count: item.count }))
    .sort((a, b) => b.count - a.count || a.artist.localeCompare(b.artist, "ru")).slice(0, 10);
  return { tracks, report: {
    playlist: typeof data.name === "string" && data.name.trim() ? data.name : "Без названия",
    track_count: tracks.length,
    unique_artists: artists.size,
    top_artists: top,
    genres: sortCounts(genres, "genre"),
    unknown_genre_tracks: unknown,
    artist_diversity: participations ? artists.size / participations : 0,
  } };
}

function readReport(data) {
  const trackCount = integer(data.track_count, "track_count");
  const uniqueArtists = integer(data.unique_artists, "unique_artists");
  const unknown = integer(data.unknown_genre_tracks, "unknown_genre_tracks");
  if (unknown > trackCount) throw new Error("Число треков без жанра больше общего числа треков.");
  if (typeof data.artist_diversity !== "number" || !Number.isFinite(data.artist_diversity) || data.artist_diversity < 0 || data.artist_diversity > 1) {
    throw new Error("В отчёте нужна artist_diversity от 0 до 1.");
  }
  function counts(items, key) {
    if (!Array.isArray(items)) throw new Error(`В отчёте нужен массив ${key === "genre" ? "genres" : "top_artists"}.`);
    const seen = new Set();
    return items.map((item) => {
      if (!item || typeof item !== "object") throw new Error("Неверный элемент статистики.");
      const name = text(item[key], key);
      if (seen.has(name)) throw new Error(`Повторяющаяся метка в отчёте: ${name}`);
      seen.add(name);
      const count = integer(item.count, "count");
      if (count > trackCount) throw new Error("Частота метки в отчёте больше числа треков.");
      return { [key]: name, count };
    }).sort((a, b) => b.count - a.count || a[key].localeCompare(b[key], "ru"));
  }
  return { tracks: null, report: {
    playlist: text(data.playlist, "playlist"),
    track_count: trackCount,
    unique_artists: uniqueArtists,
    top_artists: counts(data.top_artists, "artist").slice(0, 10),
    genres: counts(data.genres, "genre"),
    unknown_genre_tracks: unknown,
    artist_diversity: data.artist_diversity,
  } };
}

function parseData(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("Ожидается JSON-объект плейлиста или отчёта.");
  return Object.hasOwn(data, "tracks") ? analyzePlaylist(data) : readReport(data);
}

function message(value, error = false) {
  $("message").textContent = value;
  $("message").classList.toggle("error", error);
}

async function openFile(file) {
  if (!file || loading) return;
  if (file.size > 10 * 1024 * 1024) { message("Файл слишком большой. Максимальный размер — 10 МБ.", true); return; }
  loading = true;
  message("Читаем файл…");
  try {
    const data = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
    const result = parseData(data);
    show(result, file.name, false);
    message("Файл загружен. Данные обработаны локально.");
  } catch (error) {
    message(error instanceof SyntaxError ? "Не удалось прочитать JSON. Проверьте запятые, кавычки и формат файла." : error.message, true);
  } finally {
    loading = false;
    $("file-input").value = "";
  }
}

function show(result, filename, demo) {
  state = result;
  visibleTracks = 50;
  $("search").value = "";
  $("empty-state").hidden = true;
  $("dashboard").hidden = false;
  $("playlist-name").textContent = result.report.playlist;
  $("dataset-kind").textContent = demo ? "ДЕМОНСТРАЦИОННЫЕ ДАННЫЕ" : result.tracks ? "ВАШ ПЛЕЙЛИСТ" : "ГОТОВЫЙ ОТЧЁТ";
  $("file-name").textContent = filename;
  const report = result.report;
  $("track-count").textContent = number.format(report.track_count);
  $("artist-count").textContent = number.format(report.unique_artists);
  $("diversity").textContent = percent.format(report.artist_diversity);
  $("coverage").textContent = percent.format(report.track_count ? 1 - report.unknown_genre_tracks / report.track_count : 0);
  $("coverage-caption").textContent = `${number.format(report.unknown_genre_tracks)} треков без меток`;
  renderGenres(report.genres);
  renderArtists(report.top_artists);
  renderTracks();
}

function emptyChart(container, description) {
  const block = element("div", "chart-empty");
  block.append(element("span", "", "◎"), element("div", "", description));
  container.append(block);
}

function svgNode(tag, attributes, content) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (content !== undefined) node.textContent = content;
  return node;
}

function renderGenres(genres) {
  const container = $("genre-chart");
  container.replaceChildren();
  const positive = genres.filter((item) => item.count > 0);
  $("genre-badge").textContent = `${number.format(positive.length)} МЕТОК`;
  const total = positive.reduce((sum, genre) => sum + genre.count, 0);
  if (!total) { emptyChart(container, "Жанры пока не определены"); return; }
  const segments = positive.slice(0, 7);
  if (positive.length > 7) segments.push({ genre: "Остальные метки", count: positive.slice(7).reduce((sum, item) => sum + item.count, 0) });
  const layout = element("div", "donut-layout");
  const svg = svgNode("svg", { viewBox: "0 0 180 180", class: "donut", role: "img", "aria-label": "Распределение жанровых меток; значения указаны в легенде" });
  const circumference = 2 * Math.PI * 65;
  let offset = 0;
  segments.forEach((segment, index) => {
    const length = segment.count / total * circumference;
    const circle = svgNode("circle", { cx: 90, cy: 90, r: 65, fill: "none", stroke: colors[index], "stroke-width": 20,
      "stroke-dasharray": `${length} ${circumference - length}`, "stroke-dashoffset": -offset, transform: "rotate(-90 90 90)" });
    circle.append(svgNode("title", {}, `${segment.genre}: ${segment.count} (${percent.format(segment.count / total)})`));
    svg.append(circle);
    offset += length;
  });
  svg.append(svgNode("text", { x: 90, y: 88, "text-anchor": "middle", class: "donut-number" }, number.format(total)));
  svg.append(svgNode("text", { x: 90, y: 104, "text-anchor": "middle", class: "donut-label" }, "ЖАНРОВЫХ МЕТОК"));
  const legend = element("div", "legend");
  segments.forEach((segment, index) => {
    const row = element("div", "legend-row");
    const swatch = element("span", "swatch");
    swatch.style.backgroundColor = colors[index];
    const label = element("span", "legend-name", segment.genre);
    label.title = segment.genre;
    row.append(swatch, label, element("span", "legend-value", percent.format(segment.count / total)));
    row.title = `${segment.genre}: ${number.format(segment.count)} меток`;
    legend.append(row);
  });
  layout.append(svg, legend);
  container.append(layout);
}

function renderArtists(artists) {
  const container = $("artist-chart");
  container.replaceChildren();
  if (!artists.length) { emptyChart(container, "Исполнителей пока нет"); return; }
  const bars = element("div", "bars");
  const maximum = Math.max(...artists.map((item) => item.count), 1);
  for (const artist of artists) {
    const row = element("div", "bar-row");
    const name = element("span", "bar-name", artist.artist);
    name.title = artist.artist;
    const track = element("div", "bar-track");
    track.setAttribute("aria-hidden", "true");
    const fill = element("div", "bar-fill");
    fill.style.width = `${artist.count / maximum * 100}%`;
    track.append(fill);
    row.append(name, track, element("span", "bar-count", number.format(artist.count)));
    bars.append(row);
  }
  container.append(bars);
}

function renderTracks() {
  const rows = $("track-rows");
  rows.replaceChildren();
  const hasTracks = state.tracks !== null;
  $("search").disabled = !hasTracks;
  document.querySelector(".table-scroll").hidden = !hasTracks;
  $("more-button").hidden = true;
  if (!hasTracks) { $("tracks-note").textContent = "В готовом отчёте нет списка треков. Загрузите playlist.json или enriched.json, чтобы увидеть его."; return; }
  const query = $("search").value.toLocaleLowerCase();
  const matching = state.tracks.map((track, index) => ({ ...track, index }))
    .filter((track) => `${track.title} ${track.artists.join(" ")}`.toLocaleLowerCase().includes(query));
  $("tracks-note").textContent = matching.length ? `Показано ${Math.min(visibleTracks, matching.length)} из ${number.format(matching.length)} треков` : "Треки не найдены.";
  for (const track of matching.slice(0, visibleTracks)) {
    const row = element("tr");
    const labels = element("td");
    if (!track.genres.length) labels.append(element("span", "genre-tag unknown", "Неизвестно"));
    for (const genre of new Set(track.genres)) labels.append(element("span", "genre-tag", genre));
    const titleCell = element("td");
    const song = element("div", "track-title");
    const cover = element("span", "track-cover", "♪");
    cover.setAttribute("aria-hidden", "true");
    if (typeof track.cover_url === "string" && track.cover_url.startsWith("https://")) {
      const image = element("img");
      image.alt = "";
      image.loading = "lazy";
      image.decoding = "async";
      image.referrerPolicy = "no-referrer";
      image.addEventListener("error", () => { cover.textContent = "♪"; }, { once: true });
      image.src = track.cover_url;
      cover.replaceChildren(image);
    }
    song.append(cover, element("span", "track-name", track.title));
    titleCell.append(song);
    row.append(element("td", "", number.format(track.index + 1)), titleCell, element("td", "", track.artists.join(", ")), labels);
    rows.append(row);
  }
  $("more-button").hidden = matching.length <= visibleTracks;
}

const demo = { name: "Город после полуночи", tracks: [
  { title: "Night Drive", artist: "North Avenue", genres: ["electronic", "ambient"] },
  { title: "After Hours", artist: "North Avenue", genres: ["electronic"] },
  { title: "Window Seat", artist: "Paper Satellites", genres: ["indie", "rock"] },
  { title: "Soft Signal", artist: "Soft Signal", genres: ["electronic", "ambient"] },
  { title: "Neon Rain", artist: "North Avenue", genres: ["electronic"] },
  { title: "Silver Lines", artist: "Paper Satellites", genres: ["indie", "rock"] },
  { title: "Blue Room", artist: "Blue Room Trio", genres: ["jazz"] },
  { title: "Stay Awhile", artist: "June & July", genres: ["pop", "indie"] },
  { title: "Passenger", artist: "North Avenue", genres: ["electronic"], additional_artists: ["Soft Signal"] },
  { title: "Distant Lights", artist: "Soft Signal", genres: ["ambient"] },
  { title: "Last Train", artist: "Paper Satellites", genres: ["rock"] },
  { title: "Untitled 03", artist: "Unknown Session", genres: [] },
] };

$("file-input").addEventListener("change", (event) => openFile(event.target.files[0]));
$("demo-button").addEventListener("click", () => {
  if (loading) return;
  show(analyzePlaylist(demo), "Вымышленные исполнители и треки · пример интерфейса", true);
  message("Открыт пример. Загрузите свой JSON, чтобы увидеть настоящие данные.");
});
$("reset-button").addEventListener("click", () => {
  state = null;
  $("dashboard").hidden = true;
  $("empty-state").hidden = false;
  $("file-input").value = "";
  message("");
});
$("search").addEventListener("input", () => { visibleTracks = 50; renderTracks(); });
$("more-button").addEventListener("click", () => { visibleTracks += 50; renderTracks(); });
$("export-button").addEventListener("click", () => {
  if (!state) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(state.report, null, 2)], { type: "application/json" }));
  const link = element("a");
  link.href = url;
  link.download = "report.json";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
const dropzone = document.querySelector(".upload-panel");
for (const event of ["dragenter", "dragover"]) dropzone.addEventListener(event, (e) => { e.preventDefault(); dropzone.classList.add("dragging"); });
dropzone.addEventListener("dragleave", (e) => { if (!dropzone.contains(e.relatedTarget)) dropzone.classList.remove("dragging"); });
dropzone.addEventListener("drop", (e) => { e.preventDefault(); dropzone.classList.remove("dragging"); openFile(e.dataTransfer.files[0]); });
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());
