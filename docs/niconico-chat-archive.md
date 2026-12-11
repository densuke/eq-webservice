# ニコ生の番組に再現動画を案内する

2026-12-11。Twitch・YouTube のチャットへの案内 (docs/twitch-chat-archive.md・docs/youtube-chat-archive.md) と同じことを、ニコ生の番組でも放送者コメントで行う。実装は `deploy/niconico_chat_archive.py`・`deploy/pi/user/niconico-chat-archive.service`・`deploy/niconico-chat-archive.timer`。置き方は docs/broadcast-pi.md。

## いつ流すか・文面

Twitch と同じ (`twitch_chat_archive` の `decide`・`calm`・`message` を使う)。

- 配信中かつ平時 (eq-broadcast の state.json) で、番組が放送中 (ON_AIR) のときだけ。新しく上がった動画は 1 回、それ以外は 60 分おきに最新の 1 本。上げてから 7 日を過ぎた動画は流さない。
- 放送者コメントは 80 文字までなので、再生リストの URL は添えず、地名を 80 文字に収まるよう切る。
- 説明と動画の URL の 2 通に分けて送る (URL が後)。`link` の欄は放送者コメントでは捨てられ、本文が URL だけのときに限り、画面の上部の帯とコメント一覧でリンクになる (2026-12-11 に確かめた)。1 通にまとめると一覧では途中で切れて URL が見えない。
- 一時表示 (`isPermanent=false`)。画面の上に 15 秒ほど出て、コメントの一覧に残る。
- 状態のファイルは別 (`~/.local/state/niconico-chat-archive/state.json`)。

## API (公式の資料は無い。2026-12-11 に番組ページの通信とスクリプトで確かめた)

- 番組はユーザーページ `https://live.nicovideo.jp/watch/user/<ユーザー ID>` の `embedded-data` (`program.nicoliveProgramId`・`program.status`) から引く。同じページの `site.relive.csrfToken` が投稿用のトークン。`user.isLoggedIn`・`user.isBroadcaster` が偽ならログインが切れている。
- 投稿は `PUT https://live2.nicovideo.jp/unama/api/v3/programs/<番組 ID>/broadcaster_comment`。ヘッダーは `X-Public-Api-Token` と Cookie `user_session`。本文は `application/x-www-form-urlencoded` で `text`・`name`・`isPermanent`・`command`・`link`。
- 個人が使える公式の投稿 API は無いので、配信者のブラウザの Cookie `user_session` を使う。アカウントのパスワードに近い強さの鍵なので、Pi の `~/.config/niconico-live-session` に 600 で置き、ログや通知には出さない。おおよそ 1 か月で切れる。
- 画面の作りが変わると動かなくなる。そのときは送れないのが続いた知らせが来る。

## 失敗したとき

- 送れない (HTTP の失敗) のが 3 回続いたら、`notify-discord.sh` で 1 度知らせる。送れたら数え直す。
- ログインが切れたときも 1 度知らせる。ブラウザでログインし直し、Cookie `user_session` の値を `~/.config/niconico-live-session` に置き直す。
- 確かめ方: `python3 niconico_chat_archive.py ~/.config/niconico-live-session 138323 /opt/eq-cast/replay/queue --dry-run` で、送らずに番組と文面を出す (状態も書かない)。
