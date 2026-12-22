from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.chess.com/pub/player"
AGENT = {"User-Agent": "astrotoo-watchface/1.0", "Accept": "application/json"}
WEEK = 7 * 24 * 3600
SPEEDS = ("rapid", "blitz", "bullet")
DRAWS = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}
SIGNS = {"won": "+", "drawn": "=", "lost": "\u2212"}
WIDER = 1.2
WIDTHS = {
    280: 'ijl ',
    320: 'I',
    360: 'f',
    400: 'rtJ',
    440: 's1_-',
    480: 'cz',
    520: 'vxyEFL',
    560: 'aekST02356789',
    600: 'hnouPYZ4',
    640: 'bdgpqBCKRX',
    680: 'AV',
    720: 'DGU',
    760: 'wHOQ',
    800: 'N',
    840: '…',
    920: 'm',
    960: 'M',
    1000: 'W',
}


def fetch(path):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{API}/{path}", headers=AGENT), timeout=20) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def recent_games(user, now):
    today = datetime.fromtimestamp(now, timezone.utc)
    previous = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    games = []
    for year, month in (previous, (today.year, today.month)):
        games += (fetch(f"{user}/games/{year}/{month:02}") or {}).get("games", [])
    return sorted((game for game in games if game["rules"] == "chess"), key=lambda game: game["end_time"])


def outcome(result):
    return "won" if result == "win" else "drawn" if result in DRAWS else "lost"


def sides(game, user):
    mine = "white" if game["white"]["username"].lower() == user else "black"
    return game[mine], game["black" if mine == "white" else "white"]


def change(games, speed, current, user, now):
    rated = [game for game in games if game["time_class"] == speed and game["rated"]]
    week = [game for game in rated if game["end_time"] > now - WEEK]
    if not week or current is None:
        return None
    before = rated[:-len(week)]
    start = sides((before or week)[-1 if before else 0], user)[0]["rating"]
    return current - start


def width(text, size):
    return sum(next((step for step, letters in WIDTHS.items() if letter in letters), 1000) for letter in text) * size / 1000


def fit(text, size, limit):
    if width(text, size) * WIDER <= limit:
        return text
    while width(text + "\u2026", size) * WIDER > limit:
        text = text[:-1]
    return text + "\u2026"


def summarize(user, profile, stats, games, now):
    ratings = [stats.get(f"chess_{speed}", {}).get("last", {}).get("rating") for speed in SPEEDS]
    changes = [change(games, speed, rating, user, now) for speed, rating in zip(SPEEDS, ratings)]
    results = [outcome(sides(game, user)[0]["result"]) for game in games if game["end_time"] > now - WEEK]
    last, icon = "No recent games", [" "] * 4
    if games:
        me, rival = sides(games[-1], user)
        result = outcome(me["result"])
        last = rival["username"]
        icon = ["\u25a0" if result == word else " " for word in SIGNS] + [SIGNS[result]]
    return [
        fit(profile["url"].rsplit("/", 1)[-1], 26, 290),
        *(str(rating) if rating else "--" for rating in ratings),
        *(f"{'+' if value else ''}{value} in 7 days" if value is not None and value >= 0 else " " for value in changes),
        *(f"{value} in 7 days" if value is not None and value < 0 else " " for value in changes),
        *(str(results.count(word)) for word in ("won", "drawn", "lost")),
        fit(last, 23, 240),
        *icon,
    ]


def main():
    user, now = os.environ["CHESS_USER"].strip().lower(), time.time()
    profile = fetch(user)
    if profile is None:
        raise SystemExit(f"Chess.com has no player called '{user}'")
    values = summarize(user, profile, fetch(f"{user}/stats") or {}, recent_games(user, now), now)
    data = {"AppName": "Chess", "DispData": [{"AppTitle": str(index), "AppData": value} for index, value in enumerate(values)]}
    Path("chess.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
