# Anticipate

**Shopping search that answers before you finish the sentence.**

People don't talk to a shop in filters. They say "show me maroon, size M, oops, XS, Tanaro kurta, max
1500, for a wedding" and change their mind halfway through. Anticipate listens one word at a time,
narrows a 1,074-product catalogue as you speak, and puts the product on screen the moment it is the
only thing you can mean. When people tend to change their mind, it waits.

```
show me maroon size M,   oops, XS   Tanaro   kurta   max 1500 for a wedding
              13 left    7 left     3 left   1  -> shown, 5 words early
```

Built by team **Error 404** for Techfest 2026-27 AgentX, Challenge 1 (Anticipatory Commerce).

## Why it is different

- **It reads ahead.** Every word updates what each filter can still be: category, colour, size, brand,
  price. One search fetches the pool, and the candidates shrink locally as you keep talking.
- **It knows when to wait.** Before showing anything, a gate estimates the chance a correction is still
  coming ("actually, XL") and commits only when the expected gain beats the cost of being wrong. Those
  probabilities are measured, not guessed (see calibration below).
- **It understands how India shops.** Indian English, romanised Hindi ("teen hazaar se kam", "nahi nahi,
  das"), number words, "double XL", self-corrections in either language.
- **It runs anywhere.** Standard-library Python, no model call per request, 0.32 ms per word. A million
  requests cost about 1.2 CPU-hours.

## Results

| dev.jsonl (300 requests) | Anticipate | baseline |
|---|---|---|
| **Score** | **46.4** | 20.0 |
| Accuracy | **1.000** | 0.527 |
| Earliness | 16.3% of the request (best possible 16.3%) | 0% |
| Wrong commits | 10 (all in requests with a correction) | 0 |
| Searches per request | 1.02 | 1.53 |
| Latency | 0.32 ms per word | - |
| Held-out score (gate table fitted on 2/3, scored on 1/3) | 45.7 to 46.3 | - |

## Try it

    python evaluate.py --agent agent.py                          # score on dev.jsonl
    python evaluate.py --agent agent.py --log outputs/dev_results.jsonl
    python -m unittest discover tests                            # parser and gate tests
    python demo/server.py                                        # live demo on http://127.0.0.1:8765

The demo takes typed or spoken requests (Chrome speech-to-text) and shows, word by word, how many
products are left, when the agent commits and why.

## Cautious mode

Some shops would rather show a product one word later than risk showing the wrong one. Set
`AGENTX_WAIT_COMPLETE=1` and the agent holds one extra word at the moment a request first sounds
complete without a pause, which is where most late corrections land ("... in golden no no, in blue").

| Set | Default: score / wrong commits | Cautious: score / wrong commits |
|---|---|---|
| dev | 46.4 / 10 | 46.1 / 8 |
| stress | 50.3 / 8 | 49.4 / 6 |
| unseen | 42.1 / 9 | 41.6 / 7 |
| cues | 47.7 / 21 | 48.0 / 13 |

Cautious mode makes 29% fewer wrong commits (34 vs 48) and keeps accuracy the same. The default
scores higher on three of the four sets, so it stays the default for the benchmark.

## Settings

| Variable | Effect |
|---|---|
| `AGENTX_WAIT_COMPLETE=1` | cautious mode (above). |
| `AGENTX_MIN_EV=x` | commit threshold on the expected gain (default 0.0). |
| `AGENTX_MAX_WASTED=n` | cap on searches beyond the first, per request. `0` gives 1.00 searches per request at accuracy 0.977. |
| `AGENTX_LLM=1` | optional LLM resolver for wording the vocabulary doesn't know (needs the `anthropic` package and a key). Runs only in `finish()`, only when several products are left, and can only pick one of them. Off for the benchmark. |
| `AGENTX_LLM_BUDGET=d` | hard spend limit for the resolver, in US dollars (default 1.0). |
| `AGENTX_LLM_EFFORT=e` | resolver effort, `low` (default) to `max`. `high` measured: +2 of 600 right, $0.41 vs $0.36. |
| `AGENTX_NO_EXTRA=1` | ignore the build-time vocabulary extension (`lexicon_extra.json`), for comparison. |

How it works, step by step: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## What is in the repo

| Path | What it is |
|---|---|
| `agent.py` | entry point for `evaluate.py` |
| `anticipate/parser.py` | incremental parser: words so far -> the set of values each filter can still take |
| `anticipate/lexicon.py` | how shoppers say each value: English, Indian English, romanised Hindi, number words |
| `anticipate/gate.py` + `gate_table.json` | commit gate: chance a correction is still coming, and the expected-value rule |
| `anticipate/agent.py` | one pooled search, candidate tracking, commit, final check |
| `anticipate/lexicon_extra.json` | build-time lexicon extension: 753 synonyms, misspellings and Hindi words from one offline Claude run (`tools/expand_lexicon.py`, $0.43 once); read like the hand-written tables, no model at run time |
| `anticipate/llm.py` | optional LLM resolver (off by default), with a dollar meter |
| `tools/expand_lexicon.py` | regenerates `lexicon_extra.json`; the prompt holds only the catalogue's category and colour names |
| `tools/train_gate.py` | fits the gate table; `--cv 3` gives held-out scores |
| `tools/calibration.py` | checks the gate's confidence against what really happened, per data set |
| `tools/wrong_commits.py` | lists every wrong commit in a data set, with the word it happened on |
| `tools/make_stress.py` | synthetic requests with new wording, for robustness tests |
| `outputs/` | logs and reports on dev, stress and unseen-wording sets |
| `demo/` | voice and replay demo (browser speech-to-text) |
| `docs/ARCHITECTURE.md` | one-page architecture note |

The starter kit files (`catalogue.csv`, `search.py`, `evaluate.py`, `dev.jsonl`) are unchanged; the kit's
README is in `docs/KIT_README.md`.

## Robustness beyond dev

| Set | Requests | Accuracy | Wrong commits | Score |
|---|---|---|---|---|
| dev.jsonl | 300 | 1.000 | 10 | 46.4 |
| stress (new templates and synonyms) | 600 | 1.000 | 8 | 50.3 |
| unseen (words the hand-written lexicon has never seen) | 600 | 0.882 | 9 | 42.1 |
| unseen, without the build-time extension | 600 | 0.773 | 7 | 36.3 |
| unseen, with the optional LLM resolver (`AGENTX_LLM=1`) | 600 | 0.978 | 9 | 46.4 |
| same, resolver at `AGENTX_LLM_EFFORT=high` (earlier code) | 600 | 0.980 | 9 | 46.5 |
| cues (held-out correction cues and size phrasings, `--cues2`) | 600 | 1.000 | 21 | 47.7 |

The low-effort resolver row is measured on the final code (`outputs/unseen_llm_report.txt`). Of its 13 misses, 11 are
"bone", which the test generator labels white and the model reads as beige; the other 2 are real misses.
The high-effort row was measured on earlier code (`outputs/unseen_llm_high_report.txt`).

### Is the confidence honest? (calibration)

The gate commits on a probability P that no correction is still coming, read from a table fitted on dev.
`python tools/calibration.py <sets>` compares P with how often the product really was the target, per
gate state (expected calibration error, ECE, weighted by moments):

| Set | ECE where the gate commits | Moments |
|---|---|---|
| dev (fitted here) | 0.013 | 926 |
| stress | 0.026 | 2,146 |
| unseen | 0.028 | 1,635 |
| cues | 0.019 | 2,052 |

On held-out sets almost every gap is under-confidence (P lower than what is observed), which only
costs earliness, never a wrong commit. One state disagrees: "request complete, then a pause" is right
only 32% of the time on dev (people correct themselves there, so the gate holds) but 90-99% on the
synthetic sets, whose generator rarely puts a correction after a pause. We keep the dev value,
since dev is the organisers' data; fitting to our own sets would be overfitting.

The cues set uses correction cues and size phrasings that appear nowhere in the agent ("change of
plan", "I misspoke", "nahi yaar", "my size is nine", "size no. 9"). The parser handles all of them
(accuracy 1.000; 0.965 before the size and correction fixes). All 21 wrong commits there happen
*before* the cue is spoken, so a bigger cue vocabulary could not prevent them.

The resolver row is a measured run (`outputs/unseen_llm_report.txt`): 112 calls to claude-opus-5-5 at
low effort for 600 requests, 48k input and 8.3k output tokens, $0.36 in all (about $0.003 per
call). It never runs on dev, and only twice on the stress set. Wrong commits do not change because
the resolver only acts in `finish()`, after every commit decision.

The unseen word list (`tools/make_stress.py`) was written before the extension, and the extension's
prompt contains only catalogue values, no request or test word. It still recovered about half of
those words ("pewter", "merlot", "jade", "party wear"), because both lists name common ways to say
a colour or a category. Expect the real hidden set to gain somewhat less. Merged words are kept
out of anything the parser already uses, and each maps to every value it could mean, so dev and
stress scores are identical with and without it.

Every wrong commit in all three sets comes from a correction spoken after the request already
sounded complete, with no pause before it ("... in golden no no, in blue"). No wrong commit came
from an unknown word or from a word the extension added: an unknown word only widens the candidate
set, which delays the commit. (The two extra wrong commits on the unseen set are this same
correction pattern: once "pewter" and "party wear" were understood, the agent committed in time to
be caught out by "my bad, black".)
