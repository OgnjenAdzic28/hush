//! Captions in a recording: each step the agent ran, shown at the bottom of
//! the movie from the moment it ran. Like the cursor (see `cursor`), what a
//! frame shows is a pure function of the captions and a time.

use std::time::Duration;

/// One step, written the way a person reads it (`click button "Save"`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Caption {
    /// Time since the recording started.
    pub at: Duration,
    pub text: String,
}

/// How long the last caption stays up when no step follows it.
pub const LINGER: Duration = Duration::from_millis(2500);
const FADE_IN: Duration = Duration::from_millis(120);
const FADE_OUT: Duration = Duration::from_millis(300);

/// The caption to draw at `t` and its opacity: the latest one that has
/// started, until the next one replaces it or it has lingered. A caption
/// replaced by the next one swaps without a fade, so fast steps read as a
/// ticker instead of a flicker.
pub fn at(captions: &[Caption], t: Duration) -> Option<(&str, f64)> {
    let index = captions.iter().rposition(|c| c.at <= t)?;
    let caption = &captions[index];
    let shown = t - caption.at;
    let end = LINGER.max(FADE_IN + FADE_OUT);
    if captions.get(index + 1).is_none() && shown >= end {
        return None;
    }
    let fade_in = if index == 0 {
        (shown.as_secs_f64() / FADE_IN.as_secs_f64()).min(1.0)
    } else {
        1.0
    };
    let fade_out = match captions.get(index + 1) {
        Some(_) => 1.0,
        None => ((end - shown).as_secs_f64() / FADE_OUT.as_secs_f64()).min(1.0),
    };
    Some((&caption.text, fade_in.min(fade_out)))
}

/// `text` cut to at most `chars` characters, with an ellipsis when cut.
pub fn fit(text: &str, chars: usize) -> String {
    if text.chars().count() <= chars {
        return text.to_owned();
    }
    let mut out: String = text.chars().take(chars.saturating_sub(1)).collect();
    out.push('…');
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ms(n: u64) -> Duration {
        Duration::from_millis(n)
    }

    fn captions() -> Vec<Caption> {
        vec![
            Caption {
                at: ms(1000),
                text: "click button \"New\"".into(),
            },
            Caption {
                at: ms(1100),
                text: "type field \"Name\" \"Ada\"".into(),
            },
        ]
    }

    #[test]
    fn the_latest_caption_shows_until_it_lingers_out() {
        let captions = captions();
        assert_eq!(at(&captions, ms(900)), None);
        let (text, opacity) = at(&captions, ms(1060)).unwrap();
        assert_eq!(text, "click button \"New\"");
        assert!((opacity - 0.5).abs() < 0.01, "fading in: {opacity}");
        assert_eq!(
            at(&captions, ms(1100)),
            Some(("type field \"Name\" \"Ada\"", 1.0))
        );
        let (_, fading) = at(&captions, ms(1100) + LINGER - ms(150)).unwrap();
        assert!((fading - 0.5).abs() < 0.01, "fading out: {fading}");
        assert_eq!(at(&captions, ms(1100) + LINGER), None);
    }

    #[test]
    fn long_steps_are_cut_with_an_ellipsis() {
        assert_eq!(fit("type t1 \"hello\"", 40), "type t1 \"hello\"");
        assert_eq!(fit("abcdefgh", 5), "abcd…");
    }
}
