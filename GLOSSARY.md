# Tibetan spell checking

Correcting spelling in Tibetan text with the v12b model, and deciding which of the model's changes to trust.

## Language

**Edit**:
One change the model makes to a line of text: a syllable replaced, added or removed.
_Avoid_: correction, fix, change

**Wrong edit**:
An edit a reader judges wrong, because the original was right or the replacement is wrong. This is what "overcorrection" means.
_Avoid_: overcorrection (as a count), false fix

**Edit precision**:
The share of edits that are not wrong edits. Measured per edit.
_Avoid_: accuracy

**Already-correct line**:
A line whose original text needs no change.
_Avoid_: clean line, identical row

**Over-edit rate**:
The share of already-correct lines the model changes at all. Measured per line, and reported beside edit precision.
_Avoid_: false positive rate

**Guard**:
A rule that puts one of the model's edits back to the original text instead of accepting it.
_Avoid_: filter, post-check

**Guard preset**:
A named, measured set of guards: `off`, `balanced` or `strict`.
_Avoid_: mode, level

**Draft**:
The corrected text of a book as first produced, before a reader has checked a sample of its edits. Nothing is used as final until then.
_Avoid_: output, result

**Confidence**:
How sure the model was about the piece of text an edit sits in. Lower confidence means a riskier edit.
_Avoid_: score, probability

**Stop rule**:
The target fixed before the pilot, and what to do if the pilot misses it.
_Avoid_: threshold, acceptance criteria

**Pilot**:
A small first run on a few books whose edits a reader checks, to measure edit precision before the full set is processed.
_Avoid_: test run

**Normalised text**:
Text that has already been cleaned and standardised upstream before the model sees it.
_Avoid_: clean text
