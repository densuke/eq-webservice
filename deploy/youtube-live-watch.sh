#!/bin/bash
# YouTube のライブ配信が視聴者に届いているかを見張り、2 回続けて届いていなければ配信をつなぎ直す (docs/quake-archive.md 3.7)。
# 1 回の見張りでは、NG なら 1 分おきに 3 回まで確かめ、3 回とも NG のときだけ NG と数える。
# つなぎ直すと、待機中 (ready) で自動開始がオンの枠は live に戻る。つなぎ直し (と Discord への知らせ) は restart-broadcast.sh。
# 使い方: youtube-live-watch.sh <認証情報の JSON> <受け口の名前> [枠を作れる認証情報の JSON]  (systemd のタイマーから 5 分ごと)
# 3 つめを渡すと、枠が終わっていたときに youtube_live_recreate.py で枠を作り直してからつなぎ直す (Issue #288)
set -u
here=$(dirname "$0")
state=${XDG_STATE_HOME:-$HOME/.local/state}/youtube-live-watch
mkdir -p "$state"
res=$(python3 "$here/youtube_live_check.py" "$1" "$2"); rc=$?
# YouTube の状態は、こちらが送り続けていても数十秒だけ「届いていない」に揺れることがある (2026-10-05 n2 で確認)。
# NG のときは 1 分おきにあと 2 回確かめ、一度でも OK なら届いているとみなす
for _ in 1 2; do
  [ $rc -eq 1 ] || break
  echo "$res (1 分後に確かめ直す)"
  sleep 60
  res=$(python3 "$here/youtube_live_check.py" "$1" "$2"); rc=$?
done
echo "$res"
case $rc in
0) rm -f "$state/ng"; exit 0 ;;
2) exit 0 ;; # 調べられない (通信・API の不調) ときは何もしない
esac
# 枠が終わっているのは揺れではなく確かな状態なので、2 回目を待たずに作り直してつなぎ直す (Issue #288)
if [ -n "${3:-}" ] && [[ $res == *"枠が終了している"* ]]; then
  out=$(python3 "$here/youtube_live_recreate.py" --with-category "$3" "$2"); r=$?
  echo "$out"
  case $r in
  0) "$here/notify-discord.sh" "YouTube の枠が終わっていたので作り直しました: ${out##*$'\n'}"
     "$here/restart-broadcast.sh" "枠を作り直した" && rm -f "$state/ng"; exit 0 ;;
  4) "$here/restart-broadcast.sh" "待機中の枠がある" && rm -f "$state/ng"; exit 0 ;;
  3) ;; # 作る回数の上限。下のいつもの動きに任せる
  *) # 知らせは 1 時間に 1 回まで (5 分ごとに同じ知らせが続かないように)
     if [ -z "$(find "$state/recreate-ng" -mmin -60 2>/dev/null)" ]; then
       touch "$state/recreate-ng"
       "$here/notify-discord.sh" "YouTube の枠を作り直せませんでした。YouTube Studio で枠を作ってください: ${out:0:150}"
     fi ;;
  esac
fi
if [ ! -f "$state/ng" ]; then
  touch "$state/ng"
  exit 0
fi
"$here/restart-broadcast.sh" "YouTube に 2 回続けて届いていない" && rm -f "$state/ng"
