//! Chromium on macOS reads pressedMouseButtons from the whole session.
//! For an explicitly connected, isolated browser use its own renderer input.
//! Never open a debugging port, touch global button state or replay a gesture.
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::time::{Duration, Instant};

use hush_core::{Button, Error, Input, Played, Rect, Result, Role, Timed};
use serde_json::{Value, json};
use tungstenite::{Message, WebSocket};

use super::Target;
use crate::server;

fn unsupported(why: &str) -> Error {
    Error::Unsupported(format!("Chromium drag: {why}"))
}

const TIMEOUT: Duration = Duration::from_secs(2);

struct Browser {
    socket: WebSocket<TcpStream>,
    id: u64,
    session: Option<String>,
}

fn port(url: &str) -> Option<u16> {
    let (port, key) = url
        .strip_prefix("ws://127.0.0.1:")?
        .split_once("/devtools/browser/")?;
    if key.is_empty() || !key.bytes().all(|b| b.is_ascii_hexdigit() || b == b'-') {
        return None;
    }
    port.parse().ok().filter(|p| *p != 0)
}

impl Browser {
    fn connect(url: &str) -> Result<Self> {
        let port = port(url).ok_or_else(|| unsupported("expected a loopback browser WebSocket"))?;
        let addr = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
        let stream = TcpStream::connect_timeout(&addr, TIMEOUT)
            .and_then(|s| {
                s.set_read_timeout(Some(TIMEOUT))?;
                s.set_write_timeout(Some(TIMEOUT))?;
                s.set_nodelay(true)?;
                Ok(s)
            })
            .map_err(|_| unsupported("browser unavailable"))?;
        let (socket, _) = tungstenite::client(url, stream)
            .map_err(|_| unsupported("browser handshake failed"))?;
        Ok(Self {
            socket,
            id: 0,
            session: None,
        })
    }

    fn call(&mut self, method: &str, params: Value) -> Result<Value> {
        self.id += 1;
        let mut request = json!({"id": self.id, "method": method, "params": params});
        if let Some(session) = &self.session {
            request["sessionId"] = json!(session);
        }
        let failed = || unsupported(&format!("{method} failed"));
        self.socket
            .send(Message::text(request.to_string()))
            .map_err(|_| failed())?;
        let end = Instant::now() + TIMEOUT;
        while Instant::now() < end {
            let message = self.socket.read().map_err(|_| failed())?;
            if let Message::Text(text) = message {
                let mut reply: Value = serde_json::from_str(&text).map_err(|_| failed())?;
                if reply["id"] == self.id && reply["sessionId"].as_str() == self.session.as_deref()
                {
                    return reply.get_mut("result").map(Value::take).ok_or_else(failed);
                }
            }
        }
        Err(failed())
    }

    fn attach(&mut self, pid: i32) -> Result<()> {
        let info = self.call("SystemInfo.getProcessInfo", json!({}))?;
        if !info["processInfo"].as_array().is_some_and(|entries| {
            entries
                .iter()
                .any(|entry| entry["type"] == "browser" && entry["id"] == pid)
        }) {
            return Err(unsupported("endpoint belongs to another process"));
        }
        let targets = self.call("Target.getTargets", json!({}))?;
        let mut pages = targets["targetInfos"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|t| t["type"] == "page");
        let id = pages
            .next()
            .and_then(|t| t["targetId"].as_str())
            .filter(|_| pages.next().is_none())
            .ok_or_else(|| unsupported("expected a single page"))?;
        let attached = self.call(
            "Target.attachToTarget",
            json!({"targetId":id,"flatten":true}),
        )?;
        self.session = Some(
            attached["sessionId"]
                .as_str()
                .ok_or_else(|| unsupported("no session"))?
                .to_owned(),
        );
        Ok(())
    }
}

fn drag(events: &[Timed]) -> bool {
    let [first, moves @ .., last] = events else {
        return false;
    };
    !moves.is_empty()
        && matches!(
            first.input,
            Input::PointerDown {
                button: Button::Left,
                ..
            }
        )
        && matches!(
            last.input,
            Input::PointerUp {
                button: Button::Left,
                ..
            }
        )
        && moves
            .iter()
            .all(|e| matches!(e.input, Input::PointerMove { .. }))
}

fn mouse(input: Input, area: Rect, scale: f64) -> Result<Value> {
    let (kind, buttons, x, y) = match input {
        Input::PointerDown { x, y, .. } => ("mousePressed", 1, x, y),
        Input::PointerMove { x, y } => ("mouseMoved", 1, x, y),
        Input::PointerUp { x, y, .. } => ("mouseReleased", 0, x, y),
        _ => return Err(unsupported("expected pointer input")),
    };
    let (x, y) = (x - area.x, y - area.y);
    if !(0.0..area.w).contains(&x) || !(0.0..area.h).contains(&y) {
        return Err(unsupported("gesture leaves the page"));
    }
    Ok(
        json!({"type":kind,"x":x*scale,"y":y*scale,"button":"left","buttons":buttons,
        "clickCount":if kind == "mouseMoved" {0} else {1}}),
    )
}

pub(super) fn play(target: &Target<'_>, events: &[Timed]) -> Result<Option<Played>> {
    if !drag(events) {
        return Ok(None);
    }
    let Ok(url) = std::env::var("HUSH_CHROMIUM_WS") else {
        return Ok(None);
    };
    let pointer = target.pointer()?;
    let mut browser = Browser::connect(&url)?;
    browser.attach(pointer.pid)?;
    let windows = server::windows(server::Which::All);
    let mut docs = windows
        .iter()
        .filter(|w| w.pid == pointer.pid && w.is_document_sized());
    if docs.next().map(|w| w.id) != Some(pointer.window) || docs.next().is_some() {
        return Err(unsupported("expected one window in the connected browser"));
    }
    let tree = crate::read::window(target.app, target.window, target.window_element, Vec::new())
        .map_err(|_| unsupported("window unavailable"))?;
    let mut areas = tree.nodes.iter().filter(|n| n.role == Role::WebArea);
    let area = areas
        .next()
        .and_then(|n| n.frame)
        .filter(|_| areas.next().is_none())
        .ok_or_else(|| unsupported("expected one web area"))?;
    let metrics = browser.call("Page.getLayoutMetrics", json!({}))?;
    let viewport = &metrics["cssVisualViewport"];
    let scale = viewport["clientWidth"].as_f64().unwrap_or_default() / area.w;
    let height = viewport["clientHeight"].as_f64().unwrap_or_default();
    if !scale.is_finite() || scale <= 0. || height <= 0. || (area.h * scale - height).abs() > 2. {
        return Err(unsupported("viewport does not match the window"));
    }
    let points = events
        .iter()
        .map(|e| mouse(e.input, area, scale))
        .collect::<Result<Vec<_>>>()?;
    let start = Instant::now();
    let mut late = Vec::with_capacity(events.len());
    for (e, point) in events.iter().zip(points) {
        let due = start + e.at;
        if let Some(left) = due.checked_duration_since(Instant::now()) {
            std::thread::sleep(left);
        }
        late.push(Instant::now().saturating_duration_since(due));
        let mut release = point.clone();
        if let Err(err) = browser.call("Input.dispatchMouseEvent", point) {
            // An acknowledgement can be lost after the renderer handled the event.
            if release["type"] == "mouseReleased" {
                return Err(err);
            }
            release["type"] = json!("mouseReleased");
            release["buttons"] = json!(0);
            release["clickCount"] = json!(1);
            let _ = browser.call("Input.dispatchMouseEvent", release);
            return Err(err);
        }
    }
    Ok(Some(Played { late }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_local_browser_sockets() {
        assert_eq!(
            port("ws://127.0.0.1:4999/devtools/browser/abc-def"),
            Some(4999)
        );
        for url in [
            "ws://example.com:42/devtools/browser/a",
            "ws://127.0.0.1:42/devtools/page/a",
            "ws://127.0.0.1:42@remote/devtools/browser/a",
            "ws://127.0.0.1:42/devtools/browser/",
        ] {
            assert_eq!(port(url), None);
        }
    }

    #[test]
    fn drag_is_held_inside_a_zoomed_page_until_release() {
        let area = Rect {
            x: 12.,
            y: 80.,
            w: 800.,
            h: 600.,
        };
        let mut events = hush_core::timeline::drag((14., 84.), (80., 90.));
        assert!(drag(&events));
        assert!(!drag(&events[1..]));
        let points = events
            .iter()
            .map(|e| mouse(e.input, area, 0.5).unwrap())
            .collect::<Vec<_>>();
        assert_eq!(points[0]["x"], 1.);
        assert_eq!(points[0]["y"], 2.);
        let (last, held) = points.split_last().unwrap();
        assert!(held.iter().all(|p| p["buttons"] == 1));
        assert_eq!(last["buttons"], 0);
        events[1].input = Input::PointerMove { x: 13., y: 79. };
        assert!(mouse(events[1].input, area, 1.).is_err());

        events.truncate(1);
        assert!(!drag(&events));
    }
}
