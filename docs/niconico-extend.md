# ニコ生の番組を Pi から延長する

2026-12-11。ニコ生の「自動延長」は、番組ページのスクリプトが残り 5 分を切ったときに延長の API を呼ぶ作りで、ページを裏のタブに置いたり閉じたりすると動かない (ブラウザがスクリプトの時計を止める)。同じことを Pi から 1 分おきに行う。実装は `deploy/niconico_extend.py`・`deploy/pi/user/niconico-extend.service`・`deploy/niconico-extend.timer`。置き方は docs/broadcast-pi.md。

## 動き

- 番組と投稿用のトークンは、niconico_chat_archive と同じくユーザーページ `https://live.nicovideo.jp/watch/user/<ユーザー ID>` の `embedded-data` から引く。終わりの時刻は `program.endTime` (UNIX 秒)。
- 放送中で残り 5 分を切っていたら 30 分延長する (番組ページのスクリプトと同じ値)。ページを開いている人の自動延長と重なると 60 分延びることがあるが、害は無い。
- 認証は niconico_chat_archive と同じ Cookie `user_session` (`~/.config/niconico-live-session`)。

## API (公式の資料は無い。2026-12-11 に番組ページのスクリプトで確かめた)

- 延長は `POST https://live2.nicovideo.jp/unama/api/v3/programs/<番組 ID>/extension`。ヘッダーは `X-Public-Api-Token` (`site.relive.csrfToken`) と Cookie `user_session`。本文は `application/x-www-form-urlencoded` で `minutes=30`。応答の `data.end_time` が新しい終わりの時刻。
- 延長できる長さは `GET .../extension_methods` の `methods[].minutes` (使っていない)。番組の長さの上限 (会員の種類で 24 時間など) に達すると延長できない。

## 失敗したとき

- 延長できないのが 3 回 (3 分) 続いたら、`notify-discord.sh` で 1 度知らせる。上限に達したときもここに入るので、知らせが来たら番組を開け直す。番組が変われば数え直す。
- 番組ページを読めないのが 3 回続いたときも、1 度知らせる。最後に読めたときの終わりの時刻を状態に控えておき、その時刻の前だけ数えるので、番組が無い間は知らせない。読めないままなら番組ページで手で延長する (2026-12-11 に TLS のエラーが 28 分続いて延長できず、知らせも出ないまま番組が終わった)。
- ログインが切れたときも 1 度知らせる。niconico_chat_archive と同じく Cookie を置き直す。
- 確かめ方: `python3 niconico_extend.py ~/.config/niconico-live-session 138323 --dry-run` で、延長せずに残り時間と延長するかどうかを出す (状態も書かない)。
