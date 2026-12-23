# niconico_extend の判断の確かめ (python3 deploy/test_niconico_extend.py)
# 番組の読み取り (on_air) は test_niconico_chat_archive.py、落とされた回数は test_twitch_chat_archive.py
import tempfile
import time
import urllib.error
from unittest import mock

import niconico_extend as ne
from niconico_extend import (
    MARGIN_SEC,
    after_unreadable,
    remaining_sec,
    should_extend,
    state_for,
)

# 残り時間は番組の endTime から
assert remaining_sec({"program": {"endTime": 1000}}, 700.5) == 299.5
# 残り 5 分を切ったら延長する。過ぎている・まだ余裕があるなら延長しない
assert MARGIN_SEC == 300
assert should_extend(300) and should_extend(1)
assert not should_extend(301) and not should_extend(0) and not should_extend(-5)
# 番組が変われば数え直す。同じ番組なら数を残す
assert state_for(None, "lv1") == {"lv": "lv1"}
assert state_for({"lv": "lv0", "drops": 2, "auth_failed": True}, "lv1") == {"lv": "lv1"}
assert state_for({"lv": "lv1", "drops": 2}, "lv1") == {"lv": "lv1", "drops": 2}
# ページを読めないのを数えるのは、控えた終わりの時刻まで。ちょうど 3 回目に 1 度だけ知らせる
s = {"lv": "lv1", "end": 1000}
told = []
for _ in range(4):
    s, tell = after_unreadable(s, 900)
    told.append(tell)
assert told == [False, False, True, False] and s["unreadable"] == 4
assert after_unreadable({"lv": "lv1", "end": 1000}, 1000) == ({"lv": "lv1", "end": 1000}, False)
assert after_unreadable({"lv": "lv1"}, 900) == ({"lv": "lv1"}, False)
assert after_unreadable(None, 900) == (None, False)

# 通し: 2026-12-11 のように放送中にページが読めなくなったら 1 度知らせ、読めたら数え直す
with tempfile.TemporaryDirectory() as d:
    end = int(time.time()) + 1700
    down = urllib.error.URLError("tlsv1 alert internal error")
    with mock.patch.object(ne, "STATE", d + "/state.json"), mock.patch.object(ne, "read_session", return_value="x"), \
            mock.patch.object(ne, "on_air", return_value=("lv1", "t", "番組 lv1")), \
            mock.patch.object(ne, "fetch_props", return_value={"program": {"endTime": end}}) as fetch, \
            mock.patch.object(ne, "extend") as ext, mock.patch.object(ne, "notify") as tell:
        assert ne.run("s", "1", False) == 0
        assert ne.read_json(ne.STATE) == {"lv": "lv1", "end": end}
        fetch.side_effect = down
        assert [ne.run("s", "1", False) for _ in range(4)] == [2] * 4
        assert tell.call_count == 1
        before = ne.read_json(ne.STATE)
        assert ne.run("s", "1", True) == 2 and ne.read_json(ne.STATE) == before  # --dry-run は書かない
        fetch.side_effect = None
        ne.run("s", "1", False)
        assert ne.read_json(ne.STATE) == {"lv": "lv1", "end": end}
        # ページは読めて延長だけ通信で失敗したときも、落とされた回数に数えて 1 度知らせる
        fetch.return_value = {"program": {"endTime": int(time.time()) + 200}}
        ext.side_effect = down
        assert [ne.run("s", "1", False) for _ in range(4)] == [1] * 4
        assert tell.call_count == 2
        # 延長できたら新しい終わりを控えて、数え直す
        ext.side_effect, ext.return_value = None, end + 1800
        assert ne.run("s", "1", False) == 0 and ne.read_json(ne.STATE) == {"lv": "lv1", "end": end + 1800}
print("ok")
