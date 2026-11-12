"""Статические графики для отправки картинкой в Telegram."""
from pathlib import Path
from textwrap import shorten
from typing import Any

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

COLORS = ["#c6f477", "#b8a3eb", "#eeb47a", "#86bccc", "#e29fab", "#7fc7a1", "#d5d398", "#939bcf"]


def render_chart(report: dict[str, Any], path: Path) -> None:
    figure = Figure(figsize=(12, 6), dpi=140, facecolor="#141713", layout="constrained")
    FigureCanvasAgg(figure)
    left, right = figure.subplots(1, 2)
    for axis in (left, right):
        axis.set_facecolor("#141713")
        axis.tick_params(colors="#dce5d5")
        for spine in axis.spines.values():
            spine.set_visible(False)
    figure.suptitle(shorten(report["playlist"], width=65, placeholder="…"), color="#f2f3e9", fontsize=17)
    genres = [item for item in report["genres"] if item["count"] > 0]
    shown = genres[:7]
    if len(genres) > 7:
        shown = [*shown, {"genre": "Остальные", "count": sum(item["count"] for item in genres[7:])}]
    left.set_title("Жанровые метки", color="#f2f3e9", pad=18)
    if shown:
        wedges, _, _ = left.pie(
            [item["count"] for item in shown], colors=COLORS[:len(shown)],
            startangle=90, autopct=lambda pct: f"{pct:.0f}%" if pct >= 5 else "",
            pctdistance=0.8, wedgeprops={"width": 0.42}, textprops={"color": "#172010", "fontsize": 10},
        )
        left.legend(wedges, [shorten(item["genre"], width=30, placeholder="…") for item in shown],
                    loc="lower center", bbox_to_anchor=(0.5, -0.2), frameon=False, labelcolor="#dce5d5", fontsize=9, ncol=2)
    else:
        left.text(0.5, 0.5, "Жанры не определены", ha="center", va="center", color="#a8b79f", transform=left.transAxes)
        left.set_axis_off()
    artists = report["top_artists"][:10]
    right.set_title("Топ исполнителей", color="#f2f3e9", pad=18)
    if artists:
        labels = [shorten(item["artist"], width=24, placeholder="…") for item in artists]
        values = [item["count"] for item in artists]
        bars = right.barh(range(len(values)), values, color=COLORS[0], height=0.6)
        right.set_yticks(range(len(labels)), labels)
        right.set_ylim(max(4, len(labels)) - 0.5, -0.5)
        right.set_xlim(0, max(values) * 1.2)
        right.set_xticks([])
        for bar, value in zip(bars, values):
            right.text(value + max(values) * 0.03, bar.get_y() + bar.get_height() / 2,
                       str(value), color="#dce5d5", va="center", fontsize=10)
    else:
        right.text(0.5, 0.5, "Нет треков", ha="center", va="center", color="#a8b79f", transform=right.transAxes)
        right.set_axis_off()
    figure.supxlabel("Доли жанров — от числа меток; совместный трек учитывается у каждого исполнителя.", color="#a8b79f", fontsize=9)
    figure.savefig(path, facecolor=figure.get_facecolor(), bbox_inches="tight")
    figure.clear()
