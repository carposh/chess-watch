from __future__ import annotations

import json
import os
import re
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


def fetch(path, read=json.load):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{API}/{path}", headers=AGENT), timeout=20) as reply:
            return read(reply)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def speed_of(control):
    if "/" in control:
        return "daily"
    base, _, extra = control.partition("+")
    length = int(base) + 40 * int(extra or 0)
    return "bullet" if length < 180 else "blitz" if length < 600 else "rapid"


def downloaded_games(path):
    text = fetch(path, lambda reply: reply.read().decode("utf-8")) or ""
    games = []
    for block in re.split(r"^(?=\[Event )", text, flags=re.M):
        tags = dict(re.findall(r'^\[(\w+) "([^"]*)"\]', block, flags=re.M))
        if "EndTime" not in tags or "Variant" in tags or not re.fullmatch(r"\d+(\+\d+)?|\d+/\d+", tags["TimeControl"]):
            continue
        ended = datetime.strptime(f"{tags['EndDate']} {tags['EndTime']}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=timezone.utc)
        white, black = {"1-0": ("win", "lose"), "0-1": ("lose", "win")}.get(tags["Result"], ("agreed", "agreed"))
        games.append({
            "end_time": int(ended.timestamp()),
            "time_class": speed_of(tags["TimeControl"]),
            "rated": True,
            "rules": "chess",
            "white": {"username": tags["White"], "rating": int(tags["WhiteElo"]), "result": white},
            "black": {"username": tags["Black"], "rating": int(tags["BlackElo"]), "result": black},
        })
    return games


def recent_games(user, now):
    today = datetime.fromtimestamp(now, timezone.utc)
    previous = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    current = f"{user}/games/{today.year}/{today.month:02}"
    listed = []
    for path in (f"{user}/games/{previous[0]}/{previous[1]:02}", current):
        listed += (fetch(path) or {}).get("games", [])
    games = {game["end_time"]: game for game in downloaded_games(f"{current}/pgn")}
    games.update({game["end_time"]: game for game in listed})
    return sorted((game for game in games.values() if game["rules"] == "chess"), key=lambda game: game["end_time"])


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
    newest = {game["time_class"]: game for game in games}
    for index, speed in enumerate(SPEEDS):
        played = stats.get(f"chess_{speed}", {}).get("last", {}).get("date", 0)
        if speed in newest and newest[speed]["end_time"] > played + 120:
            ratings[index] = sides(newest[speed], user)[0]["rating"]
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


def collect(user):
    now = time.time()
    profile = fetch(user)
    if profile is None:
        raise SystemExit(f"Chess.com has no player called '{user}'")
    values = summarize(user, profile, fetch(f"{user}/stats") or {}, recent_games(user, now), now)
    return {"AppName": "Chess", "DispData": [{"AppTitle": str(index), "AppData": value} for index, value in enumerate(values)]}


def main():
    data = collect(os.environ["CHESS_USER"].strip().lower())
    Path("chess.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
