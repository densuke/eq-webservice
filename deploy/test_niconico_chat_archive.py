# niconico_chat_archive の判断と文面の確かめ (python3 deploy/test_niconico_chat_archive.py)
# いつ流すか (decide・calm) と落とされた回数 (after_drop) は twitch_chat_archive と共通 (test_twitch_chat_archive.py)
import html
import json
import urllib.parse

from niconico_chat_archive import (
    MAX_LEN,
    AuthError,
    comment_body,
    messages,
    on_air,
    page_props,
)


def page(props: dict) -> str:
    return f'<script id="embedded-data" data-props="{html.escape(json.dumps(props, ensure_ascii=False))}"></script>'


def props(status="ON_AIR", logged_in=True, broadcaster=True, token="TOK"):
    return {"user": {"isLoggedIn": logged_in, "isBroadcaster": broadcaster},
            "program": {"nicoliveProgramId": "lv1", "status": status},
            "site": {"relive": {"csrfToken": token}}}


# ページの embedded-data を読む (属性の中の &quot; などを戻す)
assert page_props(page(props())) == props()
try:
    page_props("<html></html>")
    raise AssertionError("embedded-data が無いのに読めた")
except ValueError:
    pass

# 放送中なら番組 ID とトークン
assert on_air(props()) == ("lv1", "TOK", "番組 lv1")
# 放送中でないなら流さない
lv, token, why = on_air(props(status="ENDED"))
assert lv is None and token is None and "ENDED" in why, why
# ログインしていない・配信者でないのは、ログインが切れたものとして扱う
for p in (props(logged_in=False), props(broadcaster=False)):
    try:
        on_air(p)
        raise AssertionError("ログインしていないのに通った")
    except AuthError:
        pass

# 送る本文: 画面の放送者コメントと同じ形 (一時表示)
assert urllib.parse.parse_qs(comment_body("こんにちは", "https://youtu.be/ID").decode(), keep_blank_values=True) == {
    "text": ["こんにちは"], "name": [""], "isPermanent": ["false"], "command": [""], "link": ["https://youtu.be/ID"]}

# 説明と URL の 2 通。説明は Twitch と同じ文面から URL を除いたもので 80 文字まで。再生リストは添えない
assert MAX_LEN == 80
up = {"state": "uploaded", "youtube_id": "ABCDEFGHIJK", "uploaded_ms": 1,
      "quakes": [{"name": "あ" * 600, "max_scale": 30, "origin_ms": 1792886340000}]}
for kind in ("new", "again"):
    text, url = messages(up, kind)
    assert len(text) <= MAX_LEN and "http" not in text and url == "https://youtu.be/ABCDEFGHIJK", text
up["quakes"][0]["name"] = "日向灘"
assert messages(up, "new") == ("【地震の記録】10月25日 8時59分ごろ 日向灘 最大震度3 の再現動画を上げました", "https://youtu.be/ABCDEFGHIJK")
assert messages(up, "again") == ("【地震の記録】最新の再現動画: 10月25日 8時59分ごろ 日向灘 最大震度3", "https://youtu.be/ABCDEFGHIJK")
print("ok")
