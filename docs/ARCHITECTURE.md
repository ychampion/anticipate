# Architecture (one page)

**Goal.** Show the shopper the right product before they finish, never show a wrong one, and
search as little as possible. The scorer pays 0.4 for a right final answer, plus 0.6 x the share
of the request still unsaid when the right product was first shown, minus 1.0 per wrong product
shown and 0.02 per extra search.

## Pipeline, per word

1. **Parse the prefix** (`parser.py`). Re-read all words heard so far (13 on average, under 1 ms)
   into a *set of allowed values per filter*: category, colour, size, brand, maximum price.
   * *Last mention wins*, so a mid-request correction ("black, oops, grey") or a late constraint
     ("oh, and in blue") needs no special case.
   * *Open phrases stay loose.* A phrase the next word could still change contributes everything
     it could become. "under one thousand ..." allows up to 1,999 (it may become "one thousand
     five hundred"), "running ..." allows the current category or running shoes. So the allowed
     set is always a superset of the truth.
   * *Ambiguous words give sets*: "shoes" is {running shoes, sneakers}, "dark blue" is {navy, blue}.
   * *Vocabulary* is hand-written plus a build-time extension: one offline Claude run ($0.43, once)
     listed 753 synonyms, misspellings and Hindi words for the catalogue's categories and colours.
     They are merged as static tables, so no model runs per request.
2. **One pooled search** (`agent.py`). When two filters are known, one counted search fetches every
   product of the first reliable filter (brand, else category, else colour). Later words narrow
   this pool in memory. A correction that leaves the pool's own filter triggers a new search. Dev
   average: 1.02 searches per request.
3. **Uniqueness is a proof.** Each request's full filters match exactly one product. If the
   allowed sets leave one product, every later filter either keeps it or would leave none, which
   cannot happen. So that product is the target, *unless a later word changes a filter already
   given*: a correction.
4. **The gate prices that one risk** (`gate.py`). It names the moment from how people talk:

   | State | Meaning | Confidence (dev) |
   |---|---|---|
   | pending | a correction cue with no new value yet | never commit |
   | resolved | a correction already happened | 0.98 |
   | complete_pause | every filter given, then a pause (",", ".") | 0.32: hold |
   | pause | a pause since the product became unique | 0.84 -> 0.97 as words pass |
   | introducer | this word introduces a value ("only", "from") | 0.98 |
   | plain / complete | no warning sign | 0.95 -> 0.99 |

   Each row stores P(right) and the typical share of the request left (*s*). The agent commits
   when the expected gain P x 0.6 x s - (1 - P) is positive. The table is fitted by
   `tools/train_gate.py` with Laplace smoothing; 3-fold cross-validation gives 45.7 to 46.3 held out,
   against 46.4 in-sample.
5. **Final check** (`finish()`). Re-parse the whole request and answer from the pool. If nothing
   fits, drop one filter at a time (size, price, colour, category) within the pool. If a correction
   names a value we can't read, release the corrected field. Only then search again, ranked by
   the request's words. The optional LLM resolver sits here, choosing only among products left
   (measured on unseen wording: accuracy 0.882 to 0.978, $0.003 per call, about one request in five).

## Why these choices

* **Rules plus a learned gate, not an end-to-end model.** Every wrong commit costs 1.0, more than
  the best early commit can earn (0.6), so the commit has to be explainable and bounded. The
  parser can be shown correct (300/300 gold filters on dev); only the gate is statistical.
* **Safety under unknown wording.** An unknown word adds no constraint, so the candidate set only
  grows. Across 1,500 test requests no wrong commit came from an unknown word. The build-time
  extension raised accuracy on unseen wording from 0.773 to 0.878 (score 36.3 to 42.0) and left
  dev and stress unchanged.
* **Cost.** No model calls at run time, no network, one search per request: about 4 ms of CPU per
  request. The model's work is done once, at build time.

## Limits

The remaining wrong commits (10 on dev) are corrections that follow a complete request with no
pause ("... in golden no no, in blue"). Nothing in the words before them predicts them. Swept
across dev and three synthetic sets (2,400 requests), holding one more word on complete requests
cuts wrong commits by about 30% but loses as much earliness (score 46.1 vs 46.4 on dev, lower on
two of three other sets); raising the threshold to 0.05 cuts them by half at a larger loss. The
default stays at the higher score; both are settings (`AGENTX_WAIT_COMPLETE`, `AGENTX_MIN_EV`).

## Calibration

The gate's table is a set of calibrated yes/no probabilities ("no correction is still coming"),
the same output a typed decision model gives. `tools/calibration.py` measures it: ECE 0.013 on dev where
the gate commits, 0.019-0.028 on the three held-out sets, with almost every held-out gap on the safe
(under-confident) side. The one state that disagrees, a pause after a complete request, reflects
our generator, not real shoppers (see README).

## Future work

- A typed decision model in the resolver, such as TypeSafe's Jev (released September 2026; returns a schema-bound
  choice with a probability). Its output shape matches the resolver's task, picking one of the products left, and
  a calibrated probability could feed the commit gate at ambiguous points. Not used now: it needs a hosted key,
  it is in early access, and its speed and calibration claims have not been measured by us.
- A schema-constrained resolver reply (an enum of the candidate ids plus a confidence), so the
  resolver can abstain below a threshold rather than return free text that we parse.
