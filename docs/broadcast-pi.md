# Raspberry Pi 5 から配信する (2026-10-17〜)

YouTube のライブ配信 (`eq-server broadcast`、native) を、n2 (GCE) から家の Raspberry Pi 5 に移した。Pi はもう 1 人のユーザーの学習用デスクトップを兼ねる。ここでは、動いている構成を例として残す。ファイルは deploy/ にあり、秘密情報 (ストリームキー・認証情報) は書いていない。

- 本体: Raspberry Pi 5 (8GB)・アクティブクーラー・有線 LAN・Ubuntu 26.04 (ffmpeg 8.0.1)。録画と再現動画の作業場所は SSD (`/opt/eq-cast`) に置き、microSD には書かない。
- pi では eq-server (サイト) を動かさない。データは eq.fuga.jp から取る。

## 1. ファイル

- `deploy/broadcast.pi.toml` → `~/work/eq-e2cast/cast.toml`。broadcast.e2.toml との違いは、`server = "https://eq.fuga.jp"`、`fps = 15` (地震)・`fps_calm = 10`、`zoom = true`、`encode` の `-threads 2`、`mixer = true`・`voice = true`、`audio_bitrate = "64k"`、`bgm_url = ""`、`[record]` を SSD に置くこと。`-progress` は付けない (ffmpeg が書き足し続け、tmpfs で 1 日 約 30MB 増える。2026-10-23)。
- `deploy/replay.pi.toml` → `~/work/eq-e2cast/replay.toml`。replay.e2.toml との違いは、`events = "https://eq.fuga.jp"`、`cpu_quota = "100%"`、`memory_max = "1G"`、作業場所を SSD に置くこと。
- `deploy/pi/user/` → `~/.config/systemd/user/`。
  - `eq-broadcast.service`: `Slice=eq.slice`・`CPUWeight=1000`。CPU とメモリの上限は付けない。`After=network-online.target` だけで、`PartOf` / `After=eq-server.service` は付けない (eq-server を動かさないため)。
  - `youtube-live-watch.service`: `Slice=eq.slice`。タイマーは `deploy/youtube-live-watch.timer` のまま。
  - `twitch-live-watch.service`: `Slice=eq.slice`。タイマーは `deploy/twitch-live-watch.timer`。Twitch へも同時に送るとき (cast.toml の `output` を ffmpeg の `tee` にする。`-map 0:v -map 0:a -tag:v 7 -tag:a 10` が要る) に、Helix の Get Streams で 5 分ごとに配信中かを見て、2 回続けて止まっていれば配信をつなぎ直す (同じ ffmpeg なので YouTube も数秒途切れる)。認証は `~/.config/twitch-live-watch` (600) の `TWITCH_CLIENT_ID`・`TWITCH_CLIENT_SECRET` (dev.twitch.tv のアプリ。名前に「twitch」は使えない)。
  - `twitch-chat-archive.service`: `Slice=eq.slice`。タイマーは `deploy/twitch-chat-archive.timer` (5 分ごと)。配信中かつ平時に、最新の再現動画を Twitch のチャットへ案内する (新着は 1 回、ほかは 60 分おき)。認証は Twitch の見張りと同じ `~/.config/twitch-live-watch`。先に `twitch_chat_authorize.py` で配信者の許可を 1 回もらう。`twitch_chat_archive.py`・`twitch_chat_authorize.py` を `twitch_live_check.py` と同じ `~/work/eq-e2cast/tools/` に置く (import するため)。設計は docs/twitch-chat-archive.md。
  - `youtube-chat-archive.service`: `Slice=eq.slice`。タイマーは `deploy/youtube-chat-archive.timer` (5 分ごと)。Twitch のチャットへの案内と同じ規則で、YouTube のライブ配信のチャットへ最新の再現動画を案内する。認証は YouTube の見張りと同じ `~/.config/pd2/youtube-upload-token.json` (読むだけ)。docs/youtube-chat-archive.md
  - `niconico-chat-archive.service`: `Slice=eq.slice`。タイマーは `deploy/niconico-chat-archive.timer` (5 分ごと)。同じ規則で、放送中のニコ生の番組に放送者コメントで最新の再現動画を案内する。認証は配信者の Cookie `user_session` を `~/.config/niconico-live-session` (600) に置く。`niconico_chat_archive.py` を `twitch_chat_archive.py` と同じ `~/work/eq-e2cast/tools/` に置く。docs/niconico-chat-archive.md
  - `niconico-extend.service`: `Slice=eq.slice`。タイマーは `deploy/niconico-extend.timer` (1 分ごと)。放送中のニコ生の番組が残り 5 分を切ったら 30 分延長する (ページの自動延長は裏のタブでは動かないため)。認証は niconico-chat-archive と同じ。`niconico_extend.py` も `~/work/eq-e2cast/tools/` に置く。docs/niconico-extend.md
  - つなぎ直しは YouTube・Twitch の見張りとも `restart-broadcast.sh` (配信が詰まっている間は見送る・15 分に 1 回まで、記録は両方で共有)。つなぎ直す前に `notify-discord.sh` が Discord に知らせる (Webhook は `~/.config/eq-notify` (600) の `DISCORD_WEBHOOK_URL`。無ければ知らせない)。`*_live_check.py`・`*-live-watch.sh`・`*_chat_archive.py`・`restart-broadcast.sh`・`notify-discord.sh` を `~/work/eq-e2cast/tools/` に置く (`youtube_chat_archive.py` は `twitch_chat_archive.py`・`twitch_live_check.py`・`youtube_live_check.py` を読み込む)。
  - `niconico-relay.service`: `Slice=eq.slice`・`MemoryMax=200M`。ニコニコ生放送へ送る (2026-12-10〜)。cast.toml の `tee` の 3 本目 `udp://127.0.0.1:19350` (Pi の中だけ) を受け、圧縮し直さずに送る。ニコ生は番組を開けている間しか受け付けないので、tee に直接足すと、番組が無い間ずっと「Slave muxer failed」になり、`restart_on_lost_output` で YouTube・Twitch ごと立ち上げ直し続ける。UDP なら受け手がいなくても tee は落ちない (受け手を出し入れしても「Slave muxer」は 0 件、途中から入った受け手もキーフレームから正しく受け取れることを確かめた)。番組は手作業で開ける (番組を作る公式の API が無い)。番組が無い間は断られて止まり、60 秒おきに入り直すので、番組を開ければ 1〜2 分で映る。URL とキーは `~/.config/niconico-live` (600) の `NICO_RTMP_URL` (末尾の `/` なし)・`NICO_STREAM_KEY`。
  - `weekly-restart.service`・`weekly-restart.timer`: 週 1 回、土曜 04:05 (n2 のメンテナンスのお断り 04:00〜04:15 の中) に配信をつなぎ直す。地震の対応中 (配信の状態のファイルが古い・平時になってから 30 分未満も同じ) なら日曜 04:05 に回し、日曜も対応中ならその週はあきらめて Discord に知らせる。つなぎ直しは `restart-broadcast.sh` (Discord に知らせる)。`weekly-restart.sh` を `~/work/eq-e2cast/tools/` に置く。
  - Ubuntu 26.04 の date は uutils で、`%3N` (ミリ秒) が効かない (ナノ秒の 19 桁が出る)。ミリ秒は `$(( $(date +%s%N) / 1000000 ))` で出す。
  - `eq-replay-worker.service`: `Slice=eq.slice`・`CPUQuota=10%`・`MemoryMax=100M`。
  - `eq.slice.d/50-eq.conf`: `CPUWeight=1000`・`MemoryLow=512M`。
  - `app.slice.d/50-desktop-cap.conf`: 配信するユーザー自身のデスクトップの上限。`session.slice.d/` にも同じものを置く。
- `deploy/pi/etc/` → `/etc/` (同じ道筋に置く。UID は環境に合わせる)。
  - `systemd/system/user-1001.slice.d/50-desktop-cap.conf`: もう 1 人のユーザーのデスクトップの上限。
  - `systemd/system/user@1000.service.d/50-memory-low.conf`: 配信するユーザーの user@.service の `MemoryLow`。
  - `systemd/system.conf.d/50-watchdog.conf`: ハードウェアの watchdog。

ユーザーユニットの置き方は README の「e2 から常時配信する」と同じ。`/etc/` のファイルは置いたあと `sudo systemctl daemon-reload` し、watchdog は本体の再起動で効かせる。

## 2. デスクトップと同居させる考え方

配信は上限を付けずに優先し、デスクトップの側を絞る。配信が詰まると視聴者に届かなくなるが、デスクトップは遅くなっても使える。

- CPU: 配信の取り分はコア 0・1。もう 1 人のユーザーのデスクトップ (`user-<uid>.slice`) は `AllowedCPUs=2-3` で 2 コアに絞る。配信は `CPUWeight=1000` で、同じユーザーのほかの処理より先に CPU をもらう。
- メモリ: デスクトップは `MemoryHigh=4G` (超えると遅くなる)・`MemoryMax=5G` (強制終了)。配信は eq.slice の `MemoryLow=512M` で守り、足りなくなったときはデスクトップのメモリから先にスワップへ出す。systemd は cgroup v2 を memory_recursiveprot で使うので、子の `MemoryLow` は親の階層にも保護がないと効かない。そのため `user@<uid>.service` にも `MemoryLow` を付ける。
- ディスク: デスクトップは `IOWeight=50`。

デスクトップが自分の上限で絞られると、本体全体の PSI (/proc/pressure) は上がる (memory full 57 を見た)。配信は遅れていないので、配信の混雑中の札と見張りのつなぎ直しの見送りは、配信自身の cgroup の PSI を見る (docs/broadcast-status.md)。配信が止まっていて cgroup が無いときは、見張りはつなぎ直しを見送らない。

## 3. 測定 (2026-10-17〜18)

- 平時 10fps: CPU は 1 コアの 21〜24%、送信は約 340kbps、温度は 52〜56℃。
- 地震の画面 15fps: 1 コアの 52〜72% (寄りなし)。寄りあり (`zoom = true`) ではデモで 111% (最大 155%)。
- デスクトップに 4 コアの負荷をかけても、配信は 15fps を保った (CPUWeight)。
- 24 時間で、配信の再起動は 0 回、見張りは 272 回とも OK。

## 4. ハードウェアの watchdog

`/etc/systemd/system.conf.d/50-watchdog.conf` (deploy/pi/etc/systemd/system.conf.d) で、systemd が BCM2835 の watchdog (最大 15 秒) を叩く (`RuntimeWatchdogSec=15s`)。カーネルや systemd が固まると、ハードウェアが本体をリセットする。固まってから約 30 秒で再起動し、配信が戻ることを確かめた。再起動の途中で固まったときも `RebootWatchdogSec=2min` でリセットする。

## 5. ffmpeg 8

Ubuntu 26.04 の ffmpeg 8.0.1 では、`[record]` で分けた送り出し (mpegts → flv、`-c copy`) が `-analyzeduration 3000000` では映像の寸法を掴めず (`Could not find codec parameters for stream 0 ... unspecified size`)、何も送らなかった。n2 の ffmpeg 6 では起きない。v0.48.0 のあとで 15 秒 (`15000000`) にした。そのため起動のとき、送り出しは映像の寸法を掴むまで最大 15 秒待つ (掴めればそこで始まる)。pi では、配信の再起動から YouTube で live になるまで約 20〜30 秒 (2026-10-18 の実測で 22〜34 秒)。それより前の版を pi で使うときは、送り出しの引数だけを書き換えるラッパーを `ffmpeg` に指定して回避する。

## 6. YouTube の超低遅延

- 配信中の放送の `latencyPreference` は ultraLow に変えられない。API が `MODIFICATION_NOT_ALLOWED` / `invalidLatencyPreferenceOptions` を返す。放送を作り直す必要がある。
- 作り直した放送は ready のまま自動では始まらない。送り出しをつなぎ直すと live になる。
- 遅延は約 3 秒になった。
