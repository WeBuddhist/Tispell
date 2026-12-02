//! Adversarial cases: text where a naive particle rule would make a false edit. Every case must come
//! back 100% unchanged. Reads the same file as the Python suite, so the two cannot drift apart:
//! packages/tibetan-particles/tests/data/adversarial_cases.tsv
use std::collections::BTreeSet;
use tibetan_particles::{fix_genitive_particles, genitive_edits, has_botok};

fn cases() -> Vec<(String, String, String)> {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../tibetan-particles/tests/data/adversarial_cases.tsv");
    let raw = std::fs::read_to_string(path).expect("shared adversarial case file");
    raw.lines()
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(|l| {
            let mut p = l.splitn(3, '\t');
            (p.next().unwrap().into(), p.next().unwrap().into(), p.next().unwrap_or("").into())
        })
        .collect()
}

fn modes() -> Vec<Option<bool>> {
    if has_botok() { vec![Some(false), Some(true)] } else { vec![Some(false)] }
}

#[test]
fn every_category_is_present() {
    let got: BTreeSet<String> = cases().into_iter().map(|c| c.0).collect();
    let want: BTreeSet<String> =
        ["neg_ma", "la_don", "connective", "compound", "quote", "sgra_bsdus", "mantra", "long_clauses", "honorific_nominal", "lexical_lookalike"].iter().map(|s| s.to_string()).collect();
    assert_eq!(got, want);
}

#[test]
fn unchanged_and_no_edits() {
    let all = cases();
    assert!(all.len() >= 35, "case file looks truncated: {} cases", all.len());
    for m in modes() {
        for (cat, text, why) in &all {
            assert!(genitive_edits(text, m).unwrap().is_empty(), "{m:?} [{cat}] {text} ({why})");
            assert_eq!(&fix_genitive_particles(text, m).unwrap(), text, "{m:?} [{cat}] {text} ({why})");
        }
    }
}

#[test]
fn sentences_stay_unchanged_when_joined() {
    let text: String = cases().into_iter().map(|c| c.1).collect();
    for m in modes() {
        assert_eq!(fix_genitive_particles(&text, m).unwrap(), text, "{m:?}");
    }
}

/// Real text the rule changes although it is probably not an error (a repeated phrase that takes ཀྱིས
/// after ན). Documented here so the problem stays visible; see the Python suite.
#[test]
fn known_false_positive_is_still_a_false_positive() {
    let text = "ཇི་ལྟར་རྐྱེན་ཀྱིས་འབྱུང་བ་ཡིན།";
    assert_ne!(fix_genitive_particles(text, Some(false)).unwrap(), text);
}
