# niconico_extend の判断の確かめ (python3 deploy/test_niconico_extend.py)
# 番組の読み取り (on_air) は test_niconico_chat_archive.py、落とされた回数は test_twitch_chat_archive.py
from niconico_extend import MARGIN_SEC, remaining_sec, should_extend, state_for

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
print("ok")
