//! Expand gestures before taking a window so errors never leave a button down.
use super::{Button, Duration, Input, KeyCombo, MAX_EVENTS, Timed, point};

pub(super) fn curve(
    at: Duration,
    length: Duration,
    args: &[&str],
    press: bool,
    events: &mut Vec<Timed>,
) -> Result<(), String> {
    let [start, control, end] = args else {
        return Err("give start, control and end points".into());
    };
    let coord = |s: &str| {
        point(s)
            .filter(|(x, y)| x.is_finite() && y.is_finite() && x.abs().max(y.abs()) < 1e6)
            .ok_or_else(|| format!("invalid window point {s}"))
    };
    let (x, y) = coord(start)?;
    let (cx, cy) = coord(control)?;
    let (ex, ey) = coord(end)?;
    if length < Duration::from_millis(16) {
        return Err("a curve takes at least 16 ms".into());
    }
    let frames = (length.as_secs_f64() * 120.).ceil() as u32;
    if events.len() + frames as usize + 1 + usize::from(press) > MAX_EVENTS {
        return Err("too many events; split the timeline".into());
    }
    let button = Button::Left;
    events.push(Timed {
        at,
        input: if press {
            Input::PointerDown { x, y, button }
        } else {
            Input::PointerMove { x, y }
        },
    });
    for i in 1..=frames {
        let t = f64::from(i) / f64::from(frames);
        // Ease into and out of the stroke with zero endpoint velocity.
        let u = t * t * (3. - 2. * t);
        let mix = |a, b, c| (1. - u) * (1. - u) * a + 2. * u * (1. - u) * b + u * u * c;
        events.push(Timed {
            at: at + length.mul_f64(t),
            input: Input::PointerMove {
                x: mix(x, cx, ex),
                y: mix(y, cy, ey),
            },
        });
    }
    if press {
        events.push(Timed {
            at: at + length,
            input: Input::PointerUp {
                x: ex,
                y: ey,
                button,
            },
        });
    }
    Ok(())
}

pub(super) fn keys(
    at: Duration,
    interval: Duration,
    args: &[&str],
    events: &mut Vec<Timed>,
) -> Result<(), String> {
    if args.is_empty() || interval < Duration::from_millis(2) {
        return Err("give a key interval of at least 2 ms and one or more keys".into());
    }
    if args.len() > (MAX_EVENTS - events.len()) / 2 {
        return Err("too many events; split the timeline".into());
    }
    for (i, key) in args.iter().enumerate() {
        let combo = KeyCombo::parse(key)?;
        let when = at + interval * i as u32;
        events.push(Timed {
            at: when,
            input: Input::KeyDown(combo),
        });
        events.push(Timed {
            at: when + super::DEFAULT_HOLD.min(interval / 2),
            input: Input::KeyUp(combo),
        });
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::timeline::parse;

    #[test]
    fn curves_have_exact_endpoints_and_only_strokes_press() {
        for verb in ["glide", "stroke"] {
            let events = parse(&[format!("20 {verb} 100 0,0 50,100 100,0")]).unwrap();
            assert_eq!(events[6].input, Input::PointerMove { x: 50., y: 50. });
            let last = events.last().unwrap();
            assert_eq!(last.at, Duration::from_millis(120));
            if verb == "stroke" {
                assert!(matches!(events[0].input, Input::PointerDown { .. }));
                assert!(matches!(
                    last.input,
                    Input::PointerUp { x: 100., y: 0., .. }
                ));
            } else {
                assert!(
                    events
                        .iter()
                        .all(|e| matches!(e.input, Input::PointerMove { .. }))
                );
                assert_eq!(last.input, Input::PointerMove { x: 100., y: 0. });
            }
        }
    }

    #[test]
    fn paced_keys_release_before_the_next_and_respect_limits() {
        let events = parse(&["10 keys 50 shift+h i space a".into()]).unwrap();
        assert_eq!(events.len(), 8);
        assert!(events.windows(2).all(|w| w[0].at < w[1].at));
        assert_eq!(events[6].at, Duration::from_millis(160));
        for bad in [
            "0 keys 0 a",
            "0 stroke 100 NaN,2 1,2 3,4",
            "0 glide 600000 0,0 1,2 2,2",
            "599990 keys 80 a b",
        ] {
            assert!(parse(&[bad.into()]).is_err());
        }
    }
}
