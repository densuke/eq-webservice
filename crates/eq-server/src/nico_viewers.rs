//! ニコニコ生放送の番組の来場者数。`[viewers]` に nico_user_id があるときだけ、一定間隔で
//! そのユーザーの放送中の番組のページ (watch/user/<番号>) を読み、youtube_viewers の Shared の nico に入れる。
//!
//! 来場者数は番組の累計で、同時視聴者数ではない (ニコ生は同時視聴者数を公開していない) ので、合計には入れない。
//! 公式の API が無いので、番組ページに埋め込まれた JSON (embedded-data の data-props) を読む。

use std::time::Duration;

use serde_json::Value;

use crate::youtube_viewers::{set_nico, Shared, ViewersConfig};

const PROPS: &str = r#"id="embedded-data" data-props=""#;

/// 番組ページから、放送中なら来場者数を読む。放送していない・読めないときは None
pub fn parse_visitors(page: &str) -> Option<u64> {
    let rest = &page[page.find(PROPS)? + PROPS.len()..];
    let v: Value = serde_json::from_str(&unescape(&rest[..rest.find('"')?])).ok()?;
    if v.pointer("/program/status")?.as_str()? != "ON_AIR" {
        return None;
    }
    v.pointer("/program/statistics/watchCount")?.as_u64()
}

/// HTML の属性値の実体参照を戻す (data-props に出るものだけ)
fn unescape(s: &str) -> String {
    const ENTITIES: [(&str, char); 6] = [
        ("&quot;", '"'),
        ("&amp;", '&'),
        ("&lt;", '<'),
        ("&gt;", '>'),
        ("&#39;", '\''),
        ("&#x27;", '\''),
    ];
    let mut out = String::with_capacity(s.len());
    let mut rest = s;
    while let Some(i) = rest.find('&') {
        out.push_str(&rest[..i]);
        rest = &rest[i..];
        let (c, n) = ENTITIES
            .iter()
            .find(|(e, _)| rest.starts_with(e))
            .map_or(('&', 1), |(e, c)| (*c, e.len()));
        out.push(c);
        rest = &rest[n..];
    }
    out.push_str(rest);
    out
}

pub fn spawn(cfg: ViewersConfig, shared: Shared) {
    if cfg.nico_user_id.is_empty() {
        return;
    }
    // nico_user_id は check で数字だけに限っている
    let url = format!("https://live.nicovideo.jp/watch/user/{}", cfg.nico_user_id);
    tokio::spawn(async move {
        let client = match crate::net::client(Duration::from_secs(20)) {
            Ok(c) => c,
            Err(e) => return tracing::warn!("viewers (nico): {e:#}"),
        };
        loop {
            match crate::net::text(client.get(&url)).await {
                Ok(page) => set_nico(&shared, parse_visitors(&page)),
                Err(e) => {
                    tracing::warn!("viewers (nico): {e:#}");
                    set_nico(&shared, None);
                }
            }
            tokio::time::sleep(cfg.interval()).await;
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn page(status: &str, count: &str) -> String {
        let json = format!(
            r#"{{"program":{{"title":"a &amp; b","status":"{status}","statistics":{{"watchCount":{count},"commentCount":0}}}}}}"#
        );
        let attr = json.replace('&', "&amp;").replace('"', "&quot;");
        format!(r#"<html><script id="embedded-data" data-props="{attr}"></script></html>"#)
    }

    #[test]
    fn reads_the_visitors_while_on_air() {
        assert_eq!(parse_visitors(&page("ON_AIR", "18")), Some(18));
    }

    #[test]
    fn ended_missing_or_odd_pages_are_none() {
        assert_eq!(parse_visitors(&page("ENDED", "18")), None);
        assert_eq!(parse_visitors(&page("ON_AIR", "\"18\"")), None);
        assert_eq!(parse_visitors("<html>not found</html>"), None);
        assert_eq!(parse_visitors(r#"<x id="embedded-data" data-props="{broken"#), None);
    }

    #[test]
    fn unescapes_once() {
        assert_eq!(unescape("&quot;&amp;quot;&lt;&#39;&x"), "\"&quot;<'&x");
    }
}
