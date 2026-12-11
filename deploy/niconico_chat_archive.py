#!/usr/bin/env python3
"""ニコ生の番組に、最新の再現動画を放送者コメントで案内する (docs/niconico-chat-archive.md)。

使い方: niconico_chat_archive.py <セッションのファイル> <ユーザー ID> <queue のディレクトリ> [--dry-run]
- いつ流すか (配信中かつ平時、新しい動画は 1 回、ほかは 60 分おき、7 日を過ぎた動画は流さない) は
  twitch_chat_archive と同じ。状態のファイルは別。
- セッションのファイルには、配信者でログインしたブラウザの Cookie user_session の値を 1 行で置く (600)。
  公式の投稿 API が無いため。値は出さない。おおよそ 1 か月で切れる。
- 番組はユーザーページ (watch/user/<ID>) から引く。放送中 (ON_AIR) でなければ流さない。
- 放送者コメントは 80 文字まで。説明と URL の 2 通に分けて送る。link の欄は放送者コメントでは捨てられ、
  本文が URL だけのときに限り画面 (上部の帯・コメント一覧) でリンクになるため。
- 送れないのが DROPS_TO_NOTIFY 回続いたら、notify-discord.sh で 1 度知らせる。ログインが切れたときも 1 度知らせる。
- --dry-run は送らずに、流すときの番組と文面を出すだけ (状態も書かない)。
- 1 行目に結果。終了コードは 送った・流さない=0、送れなかった=1、調べられない=2。
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import twitch_chat_archive as tca
from twitch_chat_archive import (
    BROADCAST_STATE,
    DROPS_TO_NOTIFY,
    after_auth_failure,
    after_drop,
    calm,
    decide,
    latest_upload,
    load_jobs,
    notify,
    read_json,
    write_json,
)

STATE = os.path.join(tca.STATE_HOME, "niconico-chat-archive", "state.json")
# 放送者コメントの上限 (ニコ生の画面のスクリプトの broadcasterCommentMaxLength、2026-12-11)
MAX_LEN = 80
WATCH = "https://live.nicovideo.jp/watch/user/"
API = "https://live2.nicovideo.jp/unama/api/v3/programs/"
UA = "eq-webservice niconico-chat-archive"


class AuthError(Exception):
    """ログインが切れた (セッションが無効)"""


def messages(job: dict, kind: str) -> tuple[str, str]:
    """送る 2 通: 説明 (Twitch と同じ文面から URL を除いたもの) と、URL だけのもの (純粋な関数)。
    再生リストは長いので添えない"""
    url = "https://youtu.be/" + job["youtube_id"]
    return tca.message(job, kind, MAX_LEN, playlist=False).removesuffix(" " + url), url


def page_props(page: str) -> dict:
    """番組ページの embedded-data (HTML の属性に入った JSON) を読む (純粋な関数)"""
    m = re.search(r'id="embedded-data"[^>]*data-props="([^"]*)"', page)
    if not m:
        raise ValueError("番組ページに embedded-data が無い")
    return json.loads(html.unescape(m.group(1)))


def on_air(props: dict) -> tuple[str | None, str | None, str]:
    """放送中の番組 ID と、投稿に使う X-Public-Api-Token と、その説明 (純粋な関数)。
    ログインしていない・配信者でないなら AuthError。放送中でないなら ID は None"""
    user = props.get("user") or {}
    if not user.get("isLoggedIn") or not user.get("isBroadcaster"):
        raise AuthError("配信者としてログインしていない")
    program = props.get("program") or {}
    lv, status = program.get("nicoliveProgramId"), program.get("status")
    if status != "ON_AIR":
        return None, None, f"番組が放送中でない ({lv} {status})"
    token = ((props.get("site") or {}).get("relive") or {}).get("csrfToken")
    if not token:
        raise ValueError("番組ページに投稿用のトークンが無い")
    return lv, token, f"番組 {lv}"


def comment_body(text: str, link: str) -> bytes:
    """画面の放送者コメントと同じ形 (x-www-form-urlencoded、一時表示)"""
    return urllib.parse.urlencode(
        {"text": text, "name": "", "isPermanent": "false", "command": "", "link": link}).encode()


def read_session(path: str) -> str:
    with open(path) as f:
        value = f.read().strip()
    value = value.removeprefix("user_session=")
    if not value:
        raise ValueError(f"{path} が空")
    return value


def fetch_props(session: str, user_id: str) -> dict:
    req = urllib.request.Request(WATCH + user_id, headers={"Cookie": "user_session=" + session, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return page_props(r.read().decode("utf-8", errors="replace"))


def post(session: str, lv: str, token: str, text: str, link: str) -> None:
    req = urllib.request.Request(
        API + urllib.parse.quote(lv) + "/broadcaster_comment", data=comment_body(text, link), method="PUT",
        headers={"Cookie": "user_session=" + session, "X-Public-Api-Token": token, "User-Agent": UA,
                 "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20):
            pass
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise AuthError("投稿で HTTP 401") from e
        raise


def run(session_path: str, user_id: str, queue_dir: str, dry_run: bool) -> int:
    now = int(time.time() * 1000)
    state = read_json(STATE)
    job = latest_upload(load_jobs(queue_dir))
    kind = decide(state, job, now)
    if not kind:
        print("SKIP 流す時ではない")
        return 0
    if not calm(read_json(BROADCAST_STATE), now):
        print("SKIP 平時でない (地震の画面・配信の状態がわからない)")
        return 0
    session = read_session(session_path)
    try:
        lv, token, why = on_air(fetch_props(session, user_id))
        if not lv:
            print("SKIP " + why)
            return 0
        text, url = messages(job, kind)
        if dry_run:
            print(f"DRY {why} {text} / {url}")
            return 0
        post(session, lv, token, text, url)
        time.sleep(2)  # 帯は後の 1 通に置き換わるので、URL を後に出す
        post(session, lv, token, url, url)
    except AuthError as e:
        state, tell = after_auth_failure(state)
        write_json(STATE, state)
        if tell:
            notify(f"ニコ生のコメントへの案内が止まった: {e}。Pi の {session_path} の user_session を新しくする")
        print(f"NG ログインが切れた: {e}")
        return 1
    except urllib.error.HTTPError as e:
        # 応答の本文にセッションは入らない (理由の文だけ)
        reason = f"HTTP {e.code}: {e.read().decode(errors='replace')}"[:200]
        state, tell = after_drop(state)
        write_json(STATE, state)
        if tell:
            notify(f"ニコ生のコメントへの案内が {DROPS_TO_NOTIFY} 回続けて送れなかった: {reason}")
        print(f"NG 送れなかった ({state['drops']} 回目): {reason}")
        return 1
    write_json(STATE, {"announced_youtube_id": job["youtube_id"], "last_post_ms": now})
    print(f"OK {kind} {why} {text} / {url}")
    return 0


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    if len(args) < 3:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    try:
        return run(args[0], args[1], args[2], "--dry-run" in sys.argv)
    except (OSError, KeyError, ValueError, urllib.error.URLError) as e:
        # 例外の文にセッションは入らない (URL と応答の状態だけ)
        print(f"ERR 調べられない: {type(e).__name__}: {e}"[:200])
        return 2


if __name__ == "__main__":
    sys.exit(main())
