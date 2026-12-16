"""youtube_live_recreate.py の判定(plan・body_from)の試験【案】。deploy/ で python3 -m pytest test_youtube_live_recreate.py"""
from youtube_live_recreate import body_from, plan

NOW = 1_765_000_000.0
S = {"id": "S1", "snippet": {"title": "地震モニター用"}, "status": {"streamStatus": "active"}}


def bc(id_, life, end="2026-12-06T10:42:00Z", stream="S1", **cd):
    return {"id": id_, "snippet": {"title": f"枠{id_}", "description": "説明", "actualEndTime": end},
            "status": {"lifeCycleStatus": life, "privacyStatus": "public", "selfDeclaredMadeForKids": False},
            "contentDetails": {"boundStreamId": stream, "enableAutoStart": False, "enableDvr": True,
                               "latencyPreference": "low", "enableAutoStop": True, **cd}}


def test_終わった枠しか無ければ新しい方をまねて作る():
    a, s, src, _ = plan([S], [bc("A", "complete", "2026-12-01T00:00:00Z"), bc("B", "complete")], "地震モニター用", NOW, [])
    assert (a, s["id"], src["id"]) == ("create", "S1", "B")


def test_待機中の枠があれば作らない():
    assert plan([S], [bc("A", "complete"), bc("B", "ready")], "地震モニター用", NOW, [])[0] == "none"


def test_liveの枠があれば作らない():
    assert plan([S], [bc("B", "live")], "地震モニター用", NOW, [])[0] == "none"


def test_ほかの受け口の枠はまねない():
    assert plan([S], [bc("X", "complete", stream="S9")], "地震モニター用", NOW, [])[0] == "error"


def test_受け口が無ければerror():
    assert plan([S], [bc("B", "complete")], "別の受け口", NOW, [])[0] == "error"


def test_1時間以内に作っていれば見送る():
    assert plan([S], [bc("B", "complete")], "地震モニター用", NOW, [NOW - 1800])[0] == "wait"
    assert plan([S], [bc("B", "complete")], "地震モニター用", NOW, [NOW - 3700])[0] == "create"


def test_24時間で6回作っていれば見送る():
    six = [NOW - 3700 * i for i in range(1, 7)]
    assert plan([S], [bc("B", "complete")], "地震モニター用", NOW, six)[0] == "wait"


def test_中身は前の枠をまね自動開始はオン():
    b = body_from(bc("B", "complete", unknownField=1), NOW)
    assert b["contentDetails"]["enableAutoStart"] is True
    assert b["contentDetails"]["enableDvr"] is True and b["contentDetails"]["latencyPreference"] == "low"
    assert "boundStreamId" not in b["contentDetails"] and "unknownField" not in b["contentDetails"]
    assert b["status"] == {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    assert b["snippet"]["title"] == "枠B" and b["snippet"]["scheduledStartTime"].endswith("Z")
