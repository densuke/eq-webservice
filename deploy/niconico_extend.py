#!/usr/bin/env python3
"""放送中のニコ生の番組を、終わりが近づいたら 30 分延長する (docs/niconico-extend.md)。

使い方: niconico_extend.py <セッションのファイル> <ユーザー ID> [--dry-run]
- ニコ生の「自動延長」は番組ページのスクリプトが残り 5 分で延長の API を呼ぶ作りで、ページを裏に
  置くと動かない。同じことを Pi から行う。1 分おきに動かす前提。
- 番組とトークンは niconico_chat_archive と同じくユーザーページから引く。認証も同じ Cookie user_session。
- 延長できないのが DROPS_TO_NOTIFY 回続いたら (上限に達したときもここに入る)、notify-discord.sh で
  1 度知らせる。ログインが切れたときも 1 度知らせる。番組が変われば数え直す。
- --dry-run は延長せずに、残り時間と延長するかどうかを出すだけ (状態も書かない)。
- 1 行目に結果。終了コードは 延長した・延長しない=0、延長できなかった=1、調べられない=2。
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import twitch_chat_archive as tca
from niconico_chat_archive import API, UA, AuthError, fetch_props, on_air, read_session
from twitch_chat_archive import (
    DROPS_TO_NOTIFY,
    after_auth_failure,
    after_drop,
    notify,
    read_json,
    write_json,
)

STATE = os.path.join(tca.STATE_HOME, "niconico-extend", "state.json")
# 番組ページのスクリプトと同じ: 残り 5 分を切ったら 30 分延長する
MARGIN_SEC = 300
MINUTES = 30


def remaining_sec(props: dict, now: float) -> float:
    """番組の終わりまでの秒数 (純粋な関数)"""
    return (props.get("program") or {}).get("endTime", 0) - now


def should_extend(remaining: float) -> bool:
    return 0 < remaining <= MARGIN_SEC


def state_for(state: dict | None, lv: str) -> dict:
    """番組が変わったら数え直す (純粋な関数)"""
    return state if state and state.get("lv") == lv else {"lv": lv}


def extend(session: str, lv: str, token: str) -> int:
    """延長して、新しい終わりの時刻 (UNIX 秒) を返す"""
    req = urllib.request.Request(
        API + urllib.parse.quote(lv) + "/extension", data=urllib.parse.urlencode({"minutes": MINUTES}).encode(),
        method="POST",
        headers={"Cookie": "user_session=" + session, "X-Public-Api-Token": token, "User-Agent": UA,
                 "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return int(json.load(r)["data"]["end_time"])
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise AuthError("延長で HTTP 401") from e
        raise


def run(session_path: str, user_id: str, dry_run: bool) -> int:
    session = read_session(session_path)
    state = read_json(STATE)
    try:
        props = fetch_props(session, user_id)
        lv, token, why = on_air(props)
        if not lv:
            print("SKIP " + why)
            return 0
        state = state_for(state, lv)
        left = remaining_sec(props, time.time())
        if not should_extend(left):
            print(f"SKIP {why} 残り {int(left)} 秒")
            return 0
        if dry_run:
            print(f"DRY {why} 残り {int(left)} 秒 → {MINUTES} 分延長する")
            return 0
        end = extend(session, lv, token)
    except AuthError as e:
        state, tell = after_auth_failure(state)
        write_json(STATE, state)
        if tell:
            notify(f"ニコ生の番組の延長が止まった: {e}。Pi の {session_path} の user_session を新しくする")
        print(f"NG ログインが切れた: {e}")
        return 1
    except urllib.error.HTTPError as e:
        # 応答の本文にセッションは入らない (理由の文だけ)
        reason = f"HTTP {e.code}: {e.read().decode(errors='replace')}"[:200]
        state, tell = after_drop(state)
        write_json(STATE, state)
        if tell:
            notify(f"ニコ生の番組 {state['lv']} を延長できなかった ({DROPS_TO_NOTIFY} 回続けて): {reason}。"
                   "上限なら番組を開け直す")
        print(f"NG 延長できなかった ({state['drops']} 回目): {reason}")
        return 1
    write_json(STATE, {"lv": lv})
    print(f"OK {why} を {MINUTES} 分延長 (終わり {time.strftime('%m/%d %H:%M', time.localtime(end))})")
    return 0


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    if len(args) < 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    try:
        return run(args[0], args[1], "--dry-run" in sys.argv)
    except (OSError, KeyError, ValueError, urllib.error.URLError) as e:
        # 例外の文にセッションは入らない (URL と応答の状態だけ)
        print(f"ERR 調べられない: {type(e).__name__}: {e}"[:200])
        return 2


if __name__ == "__main__":
    sys.exit(main())
