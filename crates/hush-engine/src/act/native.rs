//! One operation against a fresh accessibility tree. Never fall back to
//! substring lookup, kept variables, pixel labels or spreadsheet navigation.

use crate::mirror::Mirror;
use hush_core::{Button, Error, Locator, Result, Role, States, Step, Target, step};

pub(super) struct Native {
    pub(super) role: Role,
    name: String,
    value: Option<String>,
}

impl Native {
    pub(super) fn parse(steps: &[String]) -> Result<Self> {
        let invalid = || {
            Error::Failed(
                "native requires one exact named button or checkbox click, or one field edit"
                    .into(),
            )
        };
        let [step] = steps else { return Err(invalid()) };
        let command = crate::confirm::strip(step).0;
        let (verb, rest) = command.split_once(' ').ok_or_else(invalid)?;
        let Some((
            Locator {
                role: Some(role),
                name: Some(name),
                nth: None,
            },
            tail,
        )) = Locator::parse(rest)
        else {
            return Err(invalid());
        };
        if name.trim().is_empty() {
            return Err(invalid());
        }
        let value = match (verb, role) {
            ("click", Role::Button | Role::CheckBox)
                if tail.is_empty() && !name.contains(['{', '}']) =>
            {
                None
            }
            ("set-exact", Role::TextField) => {
                let Ok((Step::Set { value, .. }, _)) = Step::check(command) else {
                    return Err(invalid());
                };
                // Require the literal form the structured field edit produces.
                if step::field_edit(&name, &value) != command {
                    return Err(invalid());
                }
                Some(value)
            }
            _ => return Err(invalid()),
        };
        Ok(Self { role, name, value })
    }

    pub(super) fn resolve<H: Clone + Eq + std::hash::Hash>(
        &self,
        mirror: &Mirror<H>,
    ) -> Result<Step> {
        let (r, _) = exact(mirror, self.role, &self.name)?;
        Ok(match &self.value {
            Some(value) => Step::Set {
                r,
                value: value.clone(),
            },
            None => Step::Click {
                target: Target::Ref(r),
                button: Button::Left,
                count: 1,
            },
        })
    }
}

pub(super) fn exact<'a, H: Clone + Eq + std::hash::Hash>(
    mirror: &'a Mirror<H>,
    role: Role,
    name: &str,
) -> Result<(hush_core::Ref, &'a hush_core::Node<H>)> {
    let missing = || Error::NotFound(format!("Expected one available native {}", role.word()));
    // Check the full tree for ambiguous names, including a disabled or
    // folded duplicate. Only a control present in the outline can be used.
    let nodes = &mirror.snapshot().nodes;
    let mut matches = nodes
        .iter()
        .filter(|node| node.role == role && node.name.trim() == name.trim());
    let (Some(target), None) = (matches.next(), matches.next()) else {
        return Err(missing());
    };
    if target.name != name {
        return Err(missing());
    }
    available(mirror, target)
}

pub(super) fn available<'a, H: Clone + Eq + std::hash::Hash>(
    mirror: &'a Mirror<H>,
    target: &'a hush_core::Node<H>,
) -> Result<(hush_core::Ref, &'a hush_core::Node<H>)> {
    let missing = || {
        Error::NotFound(format!(
            "Expected one available native {}",
            target.role.word()
        ))
    };
    let nodes = &mirror.snapshot().nodes;
    let mut node = target;
    loop {
        if [
            States::DISABLED,
            States::HIDDEN,
            States::BUSY,
            States::OFFSCREEN,
        ]
        .iter()
        .any(|&state| node.states.has(state))
        {
            return Err(missing());
        }
        let Some(parent) = node.parent else { break };
        node = &nodes[parent];
    }
    let found = mirror
        .nodes()
        .find(|(_, n)| std::ptr::eq(*n, target))
        .ok_or_else(missing)?;
    Ok(found)
}
