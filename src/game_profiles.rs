//! Match configured Linux process names to saved profiles without changing the saved base settings.
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
};

pub fn processes() -> BTreeSet<String> {
    let mut names = BTreeSet::new();
    if let Ok(entries) = fs::read_dir("/proc") {
        for entry in entries.flatten() {
            if entry
                .file_name()
                .to_string_lossy()
                .bytes()
                .all(|b| b.is_ascii_digit())
            {
                if let Ok(name) = fs::read_to_string(entry.path().join("comm")) {
                    names.insert(name.trim_end().to_owned());
                }
            }
        }
    }
    names
}
pub fn select<'a>(
    rules: &'a BTreeMap<String, String>,
    names: &BTreeSet<String>,
) -> Option<(&'a str, &'a str)> {
    rules
        .iter()
        .find(|(name, _)| names.contains(*name))
        .map(|(name, profile)| (name.as_str(), profile.as_str()))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn deterministic_exact_matches() {
        let rules = [("game-b".into(), "B".into()), ("game-a".into(), "A".into())].into();
        assert_eq!(
            select(&rules, &["game-b".into(), "game-a".into()].into()),
            Some(("game-a", "A"))
        );
        assert_eq!(select(&rules, &["game".into()].into()), None);
    }
}
