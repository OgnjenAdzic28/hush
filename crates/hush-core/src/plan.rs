//! Literal, state-checked native steps. No refs, substitutions or fallback matching.

mod neighbor;

use crate::{Node, Role, States, locator::take_quoted};
pub use neighbor::field_right_of;

pub const SYNTAX: &str = r#"set field|search "Name" "Value" [from "Old"] · set field right-of text|button "Label" "Value" from "Old" · set checkbox|switch "Name" on|off · select tab|radio|row "Name" · click button "Name" expect ROLE "Label" [= "Value"]"#;

#[derive(Debug, PartialEq)]
pub struct Control {
    pub role: Role,
    pub name: String,
}

#[derive(Debug, PartialEq)]
pub enum Goal {
    Value { value: String, from: Option<String> },
    Checked(bool),
    Selected,
    Window(String),
    Appears(Control, Option<String>),
}

#[derive(Debug, PartialEq)]
pub enum Address {
    Named(Control),
    FieldRightOf(Control),
}

impl Address {
    pub fn label(&self) -> &Control {
        match self {
            Self::Named(label) | Self::FieldRightOf(label) => label,
        }
    }
}

#[derive(Debug, PartialEq)]
pub struct Action {
    pub target: Address,
    pub goal: Goal,
}

impl Action {
    pub fn parse(text: &str) -> Option<Self> {
        if text.len() > 1024 || text.chars().any(char::is_control) {
            return None;
        }
        let (verb, rest) = text.split_once(' ')?;
        let (target, role, tail) = if let Some(anchor) = rest.strip_prefix("field right-of ") {
            let (label, tail) = named(anchor)?;
            if !matches!(label.role, Role::Text | Role::Button) {
                return None;
            }
            (Address::FieldRightOf(label), Role::TextField, tail)
        } else {
            let (control, tail) = named(rest)?;
            let role = control.role;
            (Address::Named(control), role, tail)
        };
        let goal = match (verb, role) {
            ("set", Role::TextField | Role::SearchField) => {
                let (value, tail) = quoted(tail.strip_prefix(' ')?)?;
                let from = if tail.is_empty() {
                    None
                } else {
                    Some(literal(tail.strip_prefix(" from ")?)?)
                };
                if matches!(target, Address::FieldRightOf(_)) && from.is_none() {
                    return None;
                }
                Goal::Value { value, from }
            }
            ("set", Role::CheckBox | Role::Switch) => Goal::Checked(match tail {
                " on" => true,
                " off" => false,
                _ => return None,
            }),
            ("select", Role::Tab | Role::Radio | Role::Row) if tail.is_empty() => Goal::Selected,
            ("click", Role::Button) => {
                let (proof, tail) = named(tail.strip_prefix(" expect ")?)?;
                if matches!(proof.role, Role::SecureField | Role::Seen | Role::Other) {
                    return None;
                }
                let value = if tail.is_empty() {
                    None
                } else {
                    Some(literal(tail.strip_prefix(" = ")?)?)
                };
                if proof.role == Role::Window {
                    if value.is_some() {
                        return None;
                    }
                    Goal::Window(proof.name)
                } else {
                    Goal::Appears(proof, value)
                }
            }
            _ => return None,
        };
        Some(Self { target, goal })
    }

    /// The caller has resolved the exact target (or the expected control for a button).
    pub fn satisfied<H>(&self, node: &Node<H>) -> bool {
        match &self.goal {
            Goal::Value { value, .. } | Goal::Appears(_, Some(value)) => {
                node.value.as_ref() == Some(value)
            }
            Goal::Checked(on) => {
                !node.states.has(States::MIXED) && node.states.has(States::CHECKED) == *on
            }
            Goal::Selected => {
                !node.states.has(States::MIXED)
                    && (node.states.has(States::SELECTED)
                        || (node.role != Role::Row && node.states.has(States::CHECKED)))
            }
            Goal::Appears(_, None) => true,
            Goal::Window(_) => false,
        }
    }
}

fn named(text: &str) -> Option<(Control, &str)> {
    let (role, rest) = text.split_once(' ')?;
    let role = Role::from_word(role)?;
    let (name, tail) = quoted(rest)?;
    (!name.trim().is_empty()).then_some((Control { role, name }, tail))
}

fn literal(text: &str) -> Option<String> {
    let (value, tail) = quoted(text)?;
    tail.is_empty().then_some(value)
}

fn quoted(text: &str) -> Option<(String, &str)> {
    let (value, tail) = take_quoted(text)?;
    // The regular step parser also accepts unknown escapes. A plan must not
    // silently lose a backslash in a name or in text it writes.
    let encoded = format!("\"{}\"", value.replace('\\', "\\\\").replace('"', "\\\""));
    text.starts_with(&encoded).then_some((value, tail))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_values_literal_and_checks_the_whole_command() {
        let action = Action::parse(r#"set field "Name" "A\" {x}\\B" from """#).unwrap();
        assert_eq!(
            action.goal,
            Goal::Value {
                value: r#"A" {x}\B"#.into(),
                from: Some(String::new())
            }
        );
        for text in [
            r#"set field right-of button "Choose..." "Ada" from """#,
            r#"set field right-of text "Title" "New" from "Old""#,
            r#"set checkbox "Gift" off"#,
            r#"select radio "Blue""#,
            r#"select row "Archive""#,
            r#"click button "Open" expect text "Inside""#,
            r#"click button "Next" expect field "Page" = "2""#,
        ] {
            assert!(Action::parse(text).is_some(), "{text}");
        }
        for text in [
            r#"set field right-of text "Title" "Ada""#,
            r#"set field right-of field "Title" "Ada" from """#,
            r#"click field right-of button "Next" expect window "Page""#,
            r#"set field[1] "Name" "Ada""#,
            r#"set field " " "Ada""#,
            r#"set field "Name" "a\q""#,
            r#"set search "Name" "a\nb""#,
            r#"click button "Open""#,
            r#"select tab "Title" now"#,
            r#"select row[2] "Archive""#,
            r#"select row """#,
            "click b1",
            r#"click button "A" expect seen "B""#,
            r#"confirm click button "A" expect text "B""#,
        ] {
            assert!(Action::parse(text).is_none(), "{text}");
        }
    }
}
