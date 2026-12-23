use hush_core::Opening;

// A covered Electron 43 page received a wheel event but only scrolled
// when uncovered. An app started for an isolated profile can also end
// up on a different Space. Leave ordinary launches at their power default.
pub(crate) fn web_switches(opening: &Opening) -> impl Iterator<Item = &'static str> + '_ {
    const TREE: &str = "--force-renderer-accessibility";
    const DRAW: &str = "--disable-backgrounding-occluded-windows";
    let dedicated = opening.new_instance
        || opening
            .args
            .iter()
            .take_while(|arg| *arg != "--")
            .any(|arg| {
                arg.strip_prefix("--user-data-dir=")
                    .is_some_and(|path| !path.trim().is_empty())
            });
    [TREE, DRAW].into_iter().filter(move |&flag| {
        (flag != DRAW || dedicated)
            && !opening
                .args
                .iter()
                .take_while(|arg| *arg != "--")
                .any(|arg| arg.split('=').next() == Some(flag))
    })
}
