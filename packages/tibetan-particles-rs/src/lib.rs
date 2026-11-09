//! Replacement-only fixer for wrong Tibetan genitive and agentive particles.
//!
//! A wrong form of ཀྱི / གྱི / གི (and ཀྱིས / གྱིས / གིས) is swapped for the form the final
//! letter of the syllable before it calls for:
//!
//! ```text
//! ག ང        -> གི
//! ད བ ས       -> ཀྱི
//! ན མ ར ལ     -> གྱི
//! ```
//!
//! Rules, in order of importance (same as the Python package `tibetan-particles`):
//! * Replacement only: a particle is never inserted or deleted, nothing else changes.
//! * Ambiguous particles (ལ དུ ཏུ ར མ, single letters) are left to the model.
//! * A one-letter syllable has no suffix, so it never decides the form.
//! * Anything overlapping [`SAFE_WHITELIST`] is left alone.
//!
//! With Botok, a particle is touched only if botok-rs tags it `PART` and it directly follows a
//! word token in the same chunk. Without a usable tokenizer the same rule runs as a regex.
//! Edit offsets are character indices (as in the Python package), not byte offsets.

use botok_rs::{ChunkType, Tokenizer};
use once_cell::sync::Lazy;
use regex::Regex;

#[cfg(feature = "python")]
mod python;

pub const TSHEG: char = '་';
pub const SAFE_WHITELIST: [&str; 6] = ["ཤིན་ཏུ", "ཀུན་ཏུ", "རྟག་ཏུ", "ཡོངས་སུ", "རབ་ཏུ", "མངོན་སུམ"];
pub const GENITIVE: [&str; 3] = ["ཀྱི", "གྱི", "གི"];
pub const AGENTIVE: [&str; 3] = ["ཀྱིས", "གྱིས", "གིས"];

/// The particle form a syllable's last letter calls for.
pub fn genitive_form(last_letter: char) -> Option<&'static str> {
    match last_letter {
        'ག' | 'ང' => Some("གི"),
        'ས' | 'ད' | 'བ' => Some("ཀྱི"),
        'ན' | 'མ' | 'ར' | 'ལ' => Some("གྱི"),
        _ => None,
    }
}

/// One swap: `text[start..end]` (character indices) is `found` and should be `expected`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Edit {
    pub start: usize,
    pub end: usize,
    pub found: String,
    pub expected: String,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    /// `use_botok = Some(true)` but the tokenizer is unavailable or its offsets do not line up.
    BotokUnavailable,
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "Botok is not available or could not segment this text")
    }
}
impl std::error::Error for Error {}

// ---------------------------------------------------------------- tokenizer
/// Built on first use from the default dialect pack (downloads it if absent). `None` if that fails.
static TOKENIZER: Lazy<Option<Tokenizer>> = Lazy::new(|| {
    use botok_rs::dialect_pack::{get_default_dialect_pack, list_dictionary_files};
    use botok_rs::TrieBuilder;
    let pack = get_default_dialect_pack().ok()?;
    let mut builder = TrieBuilder::new();
    for f in list_dictionary_files(&pack).ok()? {
        if let Ok(content) = std::fs::read_to_string(&f) {
            builder.load_tsv(&content);
        }
    }
    Some(Tokenizer::new(builder.build()))
});

/// True if the botok-rs tokenizer could be built.
pub fn has_botok() -> bool {
    TOKENIZER.is_some()
}

/// A botok-rs token reduced to what the rule needs. Offsets are byte offsets into the text.
struct Tok {
    text: String,
    start: usize,
    end: usize,
    part: bool,
    is_text: bool,
}

/// Tokens of `text`, or `None` if there is no tokenizer or an offset does not slice back to the
/// token's text (the caller then uses the regex rule).
fn tokenize(text: &str) -> Option<Vec<Tok>> {
    let tk = TOKENIZER.as_ref()?;
    let mut out = Vec::new();
    for t in tk.tokenize_with_options(text, false) {
        let end = t.start + t.len;
        if text.get(t.start..end) != Some(t.text.as_str()) {
            return None;
        }
        out.push(Tok {
            part: t.pos.as_deref() == Some("PART"),
            is_text: t.chunk_type == ChunkType::Text,
            text: t.text,
            start: t.start,
            end,
        });
    }
    Some(out)
}

// -------------------------------------------------------------------- rules
/// Byte spans of every whitelisted word (non-overlapping per word, like Python's `re.finditer`).
fn protected_spans(text: &str) -> Vec<(usize, usize)> {
    let mut spans = Vec::new();
    for w in SAFE_WHITELIST {
        spans.extend(text.match_indices(w).map(|(i, m)| (i, i + m.len())));
    }
    spans
}

fn overlaps(start: usize, end: usize, spans: &[(usize, usize)]) -> bool {
    spans.iter().any(|&(s, e)| start < e && s < end)
}

/// At least two characters before the particle's tsheg, so a one-letter syllable never counts as
/// having a suffix. The Python rule's look-ahead `(?=[་།\s]|$)` is the last group here.
static GENITIVE_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"([^་།\s]+([གངསདབནམརལ]))་(ཀྱི|གྱི|གི)(ས?)([་།\s]|$)").unwrap());

/// Edits with byte offsets.
fn regex_edits(text: &str) -> Vec<(usize, usize, String, String)> {
    let protected = protected_spans(text);
    let mut out = Vec::new();
    for c in GENITIVE_RE.captures_iter(text) {
        let whole = c.get(0).unwrap();
        let (g2, g3, g4) = (c.get(2).unwrap(), c.get(3).unwrap(), c.get(4).unwrap());
        // the pattern also consumed the delimiter after the particle; the match span ends before it
        let match_end = g4.end();
        if overlaps(whole.start(), match_end, &protected) {
            continue;
        }
        let last = g2.as_str().chars().next().unwrap();
        let found = format!("{}{}", g3.as_str(), g4.as_str());
        let expected = format!("{}{}", genitive_form(last).unwrap(), g4.as_str());
        if found != expected {
            out.push((g3.start(), g4.end(), found, expected));
        }
    }
    out
}

fn botok_edits(text: &str, toks: &[Tok]) -> Vec<(usize, usize, String, String)> {
    let protected = protected_spans(text);
    let mut out = Vec::new();
    for i in 1..toks.len() {
        let (tok, prev) = (&toks[i], &toks[i - 1]);
        let base = tok.text.trim_end_matches(TSHEG);
        if !tok.is_text || !tok.part || !(GENITIVE.contains(&base) || AGENTIVE.contains(&base)) {
            continue;
        }
        // directly after a word token: no shad or space in between, previous is not itself a particle
        if !prev.is_text || prev.part || prev.end != tok.start || !prev.text.ends_with(TSHEG) {
            continue;
        }
        let stem = prev.text.trim_end_matches(TSHEG);
        let last_syl = stem.rsplit(TSHEG).next().unwrap_or("");
        if last_syl.chars().count() < 2 {
            continue;
        }
        let Some(form) = last_syl.chars().last().and_then(genitive_form) else { continue };
        if overlaps(prev.start, tok.end, &protected) {
            continue;
        }
        let expected = if AGENTIVE.contains(&base) { format!("{form}ས") } else { form.to_string() };
        if expected != base {
            out.push((tok.start, tok.start + base.len(), base.to_string(), expected));
        }
    }
    out
}

/// Byte offset -> character index.
fn char_index(text: &str, byte: usize) -> usize {
    text[..byte].chars().count()
}

/// The swaps [`fix_genitive_particles`] would make.
///
/// `use_botok`: `None` = botok-rs when it works, else the regex; `Some(true)` = require botok-rs
/// (returns [`Error::BotokUnavailable`]); `Some(false)` = regex only.
pub fn genitive_edits(text: &str, use_botok: Option<bool>) -> Result<Vec<Edit>, Error> {
    let raw = if use_botok != Some(false) {
        match tokenize(text) {
            Some(toks) => botok_edits(text, &toks),
            None if use_botok == Some(true) => return Err(Error::BotokUnavailable),
            None => regex_edits(text),
        }
    } else {
        regex_edits(text)
    };
    Ok(raw
        .into_iter()
        .map(|(s, e, found, expected)| Edit { start: char_index(text, s), end: char_index(text, e), found, expected })
        .collect())
}

/// Replace wrong genitive/agentive forms; see the crate docs.
pub fn fix_genitive_particles(text: &str, use_botok: Option<bool>) -> Result<String, Error> {
    let use_tok = use_botok != Some(false);
    let mut edits = if use_tok {
        match tokenize(text) {
            Some(toks) => botok_edits(text, &toks),
            None if use_botok == Some(true) => return Err(Error::BotokUnavailable),
            None => regex_edits(text),
        }
    } else {
        regex_edits(text)
    };
    edits.sort_by_key(|e| std::cmp::Reverse(e.0));
    let mut out = text.to_string();
    for (s, e, _, expected) in edits {
        out.replace_range(s..e, &expected);
    }
    Ok(out)
}
