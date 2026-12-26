//! Parameters are whole quoted values, never a verb, app name or new line.
use std::collections::{BTreeMap, BTreeSet};

fn parameter(line: &str) -> Result<Option<(&str, &str)>, String> {
    let line = line.trim();
    if line.starts_with('#') {
        return Ok(None);
    }
    let Some((before, tail)) = line.split_once("\"@{") else {
        return Ok(None);
    };
    let name = tail
        .strip_suffix("}\"")
        .ok_or("expected a final quoted parameter")?;
    if !before.ends_with(' ')
        || name.is_empty()
        || !name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
        || !matches!(
            before.split_whitespace().next(),
            Some(
                "set" | "type" | "paste" | "pick" | "expect" | "wait" | "choose-file" | "save-file"
            )
        )
    {
        return Err(format!("invalid parameter on {line}"));
    }
    Ok(Some((before, name)))
}

pub fn parameters(source: &str) -> Result<BTreeSet<&str>, String> {
    let mut names = BTreeSet::new();
    for line in source.lines() {
        if let Some((_, name)) = parameter(line)? {
            names.insert(name);
        }
    }
    Ok(names)
}

pub fn bind(source: &str, args: &[String]) -> Result<String, String> {
    let names = parameters(source)?;
    let mut values = BTreeMap::new();
    for arg in args {
        let (name, value) = arg.split_once('=').ok_or("expected NAME=VALUE")?;
        if !names.contains(name) || values.insert(name, value).is_some() {
            return Err(format!("unknown or repeated parameter {name}"));
        }
        // A second substitution pass resolves {keep} in the engine.
        if value.contains(['{', '}']) || value.chars().any(char::is_control) {
            return Err(format!(
                "braces and control characters aren't allowed in {name}"
            ));
        }
    }
    let mut program = String::new();
    for line in source.lines() {
        if let Some((before, name)) = parameter(line)? {
            let value = values
                .get(name)
                .ok_or_else(|| format!("missing parameter {name}"))?;
            program.push_str(before);
            program.push_str(&crate::step::fill("\"{value}\"", &|_| {
                Some(value.to_string())
            }));
        } else {
            program.push_str(line);
        }
        program.push('\n');
    }
    crate::test_file::parse(&program)?;
    Ok(program)
}

#[cfg(test)]
mod tests {
    use super::*;
    const FORM: &str = "app Editor\nset field[1] \"@{name}\"\nexpect field[1] = \"@{name}\"";
    #[test]
    fn one_value_is_quoted_for_both_write_and_check() {
        let result = bind(FORM, &["name=A = \"B\"".into()]).unwrap();
        assert_eq!(result.matches(r#""A = \"B\"""#).count(), 2);
    }
    #[test]
    fn invalid_bindings_fail_before_execution() {
        for args in [
            vec![],
            vec!["x=y"],
            vec!["name=x", "name=y"],
            vec!["name={total}"],
            vec!["name=x\nclick Save"],
        ] {
            assert!(
                bind(
                    FORM,
                    &args.into_iter().map(String::from).collect::<Vec<_>>()
                )
                .is_err()
            );
        }
        assert!(bind("app \"@{name}\"", &["name=Editor".into()]).is_err());
    }
}
