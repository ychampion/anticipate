# Architecture

**Goal.** Show the shopper the right product before they finish, never show a wrong one, and
search as little as possible. The scorer pays 0.4 for a right final answer, plus 0.6 x the share
of the request still unsaid when the right product was first shown, minus 1.0 per wrong product
shown and 0.02 per extra search.

## Pipeline, per word

1. **Parse the prefix** (`parser.py`). Re-read all words heard so far (13 on average, under 1 ms)
   into a *set of allowed values per filter*: category, colour, size, brand, maximum price.
   * *Last mention wins*, so a mid-request correction ("black, oops, grey") or a late constraint
     ("oh, and in blue") needs no special case.
   * *Open phrases stay loose.* "Under one thousand ..." allows a ceiling from 1,000 to 1,999;
     the shopper might add "five hundred". A size prefix can narrow the pool if the possible
     completions are known, but an unbounded amount cannot justify a projection.
   * *Ambiguous words give sets*: "shoes" is {running shoes, sneakers}, "dark blue" is {navy, blue}.
   * *Vocabulary* combines static tables with size domains, category terms and brands from the
     catalogue. A number specific to one category can be read beside its description before the
     unit arrives; a currency marker, price phrase or incompatible category prevents that inference.
2. **One pooled search** (`agent.py`). When two filters are known, one counted search fetches every
   product of the first reliable filter (brand, else category, else colour). Later words narrow
   this pool in memory. A correction that leaves the pool's own filter triggers a new search. Dev
   average: 1.02 searches per request.
3. **Project possible answers** (`possible_targets`). Group matches by category, colour, size and
   brand. Equality filters cannot split a group, so a maximum price can isolate only its unique
   cheapest member. For an unfinished ceiling in `[low, high]`, the pool already enforces `high`;
   if two rows fit at `max(low, cheapest)`, no larger ceiling can isolate one of them either.
   A price floor or an unresolved non-price field disables this projection.

   For example, suppose an otherwise identical pair costs 899 and 1,949. The pair still matches
   at "under ...", but any valid ceiling isolating one row picks 899. With three identical rows
   at 799, 899 and 1,499, "under one thousand ..." already rules out **all three** as unique
   answers even though all three still match the loose upper bound.
4. **Price the remaining risk** (`gate.py`). The proof assumes the current reading is right,
   subsequent constraints only narrow it, and the final request isolates a product. A correction
   breaks those assumptions. No display is allowed while a recognised correction is pending.

   A conjunction introducing a new field is different from a repeated field. An inline repair or
   another filter after a repair can confirm a choice; successive pauses or a return to an earlier
   attribute can leave a size in doubt. A price cue can distinguish the tiers of a pair, but a
   redundant budget does not confirm a size given as a separate aside.

   `python tools/train_gate.py` estimates `P(right)` and the share at stake `s` per state and hold
   duration on dev. At a boundary `s` prices a one-word wait. Display when `P * 0.6 * s - (1 - P)`
   clears the threshold. `python tools/calibration.py` checks these estimates against outcomes.
5. **Check the full request** (`finish()`). Prefer a single exact match. When a shade or category
   has multiple readings, ask which ones isolate a row without inventing another filter. Shade
   preference, title evidence and closeness to a stated budget can break residual ties at finish,
   never as a proof for early display. For an unreadable correction with no matches, try releasing
   earlier fields nearest the cue first and stop at a unique replacement. All lookups go through
   `tools.search`; the agent needs no credentials or network access.

## Limits

Two requests can share the entire prefix up to a late change of mind. The gate estimates this
risk; it cannot certify that a future correction is impossible. Live requests can also be
ambiguous or contradictory, so `outcome` reports how many rows actually fit and which filters
a fallback misses. `python -m unittest discover tests` includes contrasting continuations of
shared prefixes, not just final product checks.
