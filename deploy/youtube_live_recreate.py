#!/usr/bin/env python3
"""YouTube のライブの枠が終わってしまったとき、前の枠をまねて新しい枠を作り、受け口にひもづける。【案・未導入。Issue #288】

eq-webservice の deploy/ に youtube_live_check.py と並べて置き、youtube-live-watch.sh から
「枠が終了している」と判定されたときだけ、つなぎ直しの前に呼ぶ想定。

使い方: youtube_live_recreate.py [--dry-run] [--with-category] <認証情報の JSON> <受け口の名前>
- 認証情報は youtube_live_check.py と同じ authorized user 形式。ただし枠を作るには
  https://www.googleapis.com/auth/youtube(管理)のスコープが要る(今の pd2 のトークンのスコープは未確認)。
- 終了コード: 作った = 0 / 作る必要が無い(待機中の枠がある) = 4 / 回数の上限で見送った = 3 / 調べられない・失敗 = 2
- 枠を作るのは 1 時間に 1 回、24 時間で 6 回まで(状態は ~/.local/state/youtube-live-recreate/created)。
- 値(認証情報・ストリームキー)は出さない。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from youtube_live_check import API, access_token, get  # noqa: E402

GAP_S = 3600          # 枠を作るのは 1 時間に 1 回まで
MAX_PER_DAY = 6       # 24 時間で 6 回まで
UPCOMING = {"created", "ready", "testing", "testStarting", "liveStarting"}
# 前の枠からまねる contentDetails の項目(ほかは YouTube の既定のまま)
COPY_DETAILS = ("enableDvr", "enableEmbed", "recordFromStart", "latencyPreference",
                "closedCaptionsType", "enableAutoStop", "monitorStream")


def plan(streams: list, broadcasts: list, name: str, now: float, created: list[float]) -> tuple[str, dict | None, dict | None, str]:
    """どうするかを決める(純粋な関数)。戻り値は (動き, 受け口, まねる枠, 理由)。動きは create / none / wait / error"""
    named = [s for s in streams if s["snippet"]["title"] == name]
    if not named:
        return "error", None, None, f"受け口「{name}」が見つからない"
    s = named[0]
    bound = [b for b in broadcasts if b.get("contentDetails", {}).get("boundStreamId") == s["id"]]
    if any(b["status"]["lifeCycleStatus"] == "live" for b in bound):
        return "none", s, None, "live の枠がある"
    if any(b["status"]["lifeCycleStatus"] in UPCOMING for b in bound):
        return "none", s, None, "待機中の枠がある(つなぎ直せば始まる)"
    done = [b for b in bound if b["status"]["lifeCycleStatus"] == "complete"]
    if not done:
        return "error", s, None, "まねる元の終わった枠が無い(手で枠を作る)"
    src = max(done, key=lambda b: b["snippet"].get("actualEndTime") or b["snippet"].get("publishedAt") or "")
    recent = [t for t in created if now - t < 86400]
    if recent and now - max(recent) < GAP_S:
        return "wait", s, src, "1 時間以内に枠を作ったので見送る"
    if len(recent) >= MAX_PER_DAY:
        return "wait", s, src, f"24 時間で {MAX_PER_DAY} 回作ったので見送る(手で確かめる)"
    return "create", s, src, f"終わった枠「{src['snippet']['title']}」をまねて作る"


def body_from(src: dict, now: float) -> dict:
    """新しい枠の中身(純粋な関数)。自動開始はかならずオンにする"""
    start = dt.datetime.fromtimestamp(now + 60, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    details = {k: src["contentDetails"][k] for k in COPY_DETAILS if k in src.get("contentDetails", {})}
    details["enableAutoStart"] = True
    status = {"privacyStatus": src["status"]["privacyStatus"]}
    if "selfDeclaredMadeForKids" in src["status"]:
        status["selfDeclaredMadeForKids"] = src["status"]["selfDeclaredMadeForKids"]
    return {
        "snippet": {"title": src["snippet"]["title"], "description": src["snippet"].get("description", ""),
                    "scheduledStartTime": start},
        "status": status,
        "contentDetails": details,
    }


def call(tok: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else b""
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def copy_category(tok: str, src_id: str, new_id: str) -> None:
    """カテゴリとタグは枠ではなく動画の側にあるので、videos.update でまねる(snippet は丸ごと置き換わるので全部渡す)"""
    v = get(tok, f"videos?part=snippet&id={src_id}").get("items", [])
    if not v:
        return
    sn = v[0]["snippet"]
    n = get(tok, f"videos?part=snippet&id={new_id}")["items"][0]["snippet"]
    call(tok, "PUT", "videos?part=snippet", {"id": new_id, "snippet": {
        "title": n["title"], "description": n.get("description", ""),
        "categoryId": sn["categoryId"], "tags": sn.get("tags", []),
        "defaultLanguage": sn.get("defaultLanguage", n.get("defaultLanguage", "ja"))}})


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    with_cat = "--with-category" in argv
    args = [a for a in argv if not a.startswith("--")]
    if len(args) < 2:
        print(__doc__.strip().splitlines()[3], file=sys.stderr)
        return 2
    state = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "youtube-live-recreate"
    state.mkdir(parents=True, exist_ok=True)
    log = state / "created"
    created = [float(x) for x in log.read_text().split()] if log.exists() else []
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    try:
        with open(args[0]) as f:
            tok = access_token(json.load(f))
        streams = get(tok, "liveStreams?part=snippet,status&mine=true").get("items", [])
        broadcasts = get(tok, "liveBroadcasts?part=snippet,status,contentDetails&mine=true&broadcastType=all&maxResults=50").get("items", [])
    except (OSError, KeyError, ValueError, urllib.error.URLError) as e:
        print(f"ERR 調べられない: {type(e).__name__}: {e}"[:200])
        return 2
    action, s, src, why = plan(streams, broadcasts, args[1], now, created)
    print(f"{action}: {why}")
    if action == "none":
        return 4
    if action == "wait":
        return 3
    if action == "error":
        return 2
    body = body_from(src, now)
    if dry:
        print("[dry-run] liveBroadcasts.insert:", json.dumps(body, ensure_ascii=False))
        print(f"[dry-run] liveBroadcasts.bind: 新しい枠 → 受け口 {s['id']}")
        return 0
    # 先に記録する(作ったあとで落ちても、連発しないように)
    log.write_text(" ".join(str(t) for t in [*created, now] if now - t < 86400))
    try:
        b = call(tok, "POST", "liveBroadcasts?part=snippet,status,contentDetails", body)
        call(tok, "POST", f"liveBroadcasts/bind?id={b['id']}&streamId={s['id']}&part=id,contentDetails")
        if with_cat:
            copy_category(tok, src["id"], b["id"])
    except (OSError, KeyError, ValueError, urllib.error.URLError) as e:
        print(f"ERR 枠を作れない: {type(e).__name__}: {e}"[:200])
        return 2
    print(f"作った: 枠 {b['id']}(受け口にひもづけ済み、自動開始オン)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
