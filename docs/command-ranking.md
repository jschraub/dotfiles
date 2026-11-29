# Command-center ranking

Search relevance comes before entry type. An exact app name such as `Code`
outranks a control that mentions code only in its description. Direct aliases
such as `volume`, `wifi`, `mute` and `shutdown` remain strong action matches.
Controls beat apps and panels only when their match scores are equal.

Matching prefers:

1. Explicit typed settings such as `volume 40%`, then exact names and aliases.
2. Name/alias phrase prefixes and whole-word matches.
3. Name word prefixes, acronyms such as `vsc`, and name substrings.
4. Keywords, then conservative name/alias typo and abbreviation matches.
5. Descriptions.

Every query word must match. A weak description match cannot borrow enough
score from another word to outrank a name match. Equal matches use normalized
names and stable entry identities rather than the order devices/apps arrived.
Opening with an empty query preserves the existing panel/app order and never
adds direct controls or desktop actions.

Search ignores case, common accent marks and punctuation, and normalizes Wi-Fi
to wifi. Typo matching starts at four characters, permits one edit (two for
words of at least eight characters), and includes adjacent transpositions.
It applies only to names/aliases, not description or keyword noise. Compact
abbreviations such as `ghst` can find Ghostty. Immediate power actions do not use
typo, acronym or abbreviation matching.

No launch history, query history, frequency tracking or ranking state is stored.
Typing, focus changes and highlighting never execute a result. Activation still
requires Enter or a click. Existing `?`, `=`, `!`, `!work`, `@` and `@.` modes,
file-search privacy and action validation remain separate and unchanged.

`tests/test_command_ranking.py` runs the actual JavaScript library in Node.
Rendered launcher tests verify ranking, explicit activation and mode boundaries
at 1×, 1.5× and 2×.
