# Acceptance tests and evaluation guide

Personal Memory Builder 1.0.0. See the [release results](RESULTS.md) for recorded outcomes and the [research companion](../research/README.md) for the separate historical paper.

A working search engine can still produce bad advice. Test the installation, evidence, answers and isolation separately. A perfect replay after editing the code is a regression check on known cases. Keep a separate set of questions reserved for a fresh attempt.

## Reproduce the offline checks

Use the same Python executable throughout. From the standalone directory run

```text
python -B -X utf8 -m unittest discover -s tests
python -I -B -X utf8 builder.py demo --out <private>/practice
python -I -B -X utf8 evaluate.py --owner demo --release <private>/practice
python -I -B -X utf8 tests/scale_trial.py
```

Use an existing verified demo if already created. Replace the private path placeholder with a real absolute path outside the checkout. The local core uses standard-library dependencies. A direct protocol test checks the server process; a real assistant invocation requires its own named-client verification.

The scale trial generates 2,500 very short synthetic threads in five ZIP shards and holds one out. It verifies ingestion counts, three topic lookups and denied direct access. It does not approximate the token distribution of a real 2,500-chat archive.

## Freeze expected evidence

Copy the **structure** of [checks.json](../examples/checks.json) into a private file. Select expected passages independently of candidate output. For each case give a tool and `args` matching [TOOLS.md](TOOLS.md). In `expect`, list tuples of conversation ID, node, speaker and literal excerpt. Every tuple must be found together in one returned source and agree with the stored record. `forbid` rejects strings in the entire result. `empty` requires a null or empty-list response. `no_sources` disallows returned original passages.

Run `python -I -B -X utf8 evaluate.py --owner <id> --release <private>/r2 --cases <private>/frozen.json`. The output identifies failures by one-based case and assertion position. It records character counts and elapsed handler time. It does not count tokens retained by a model or determine whether a recommendation is correct.

## Owner-specific questions

| Challenge | Failure to watch for |
|---|---|
| Exact text, short acronym, quantity with unit | A nearby example or a substring looks like a citation |
| Earlier and later variants of one rule | A new correction leaks into a historical answer, or an old approval is revived |
| Two projects with similar names | One project's timeline or constraint contaminates the other |
| Three topics followed by “What now?” | One topic disappears or an unknown project is guessed |
| Actual outcome after a positive rehearsal | The model treats the assistant's earlier report as owner confirmation |
| Recurring preference with a real exception | Advice omits the exception or generalizes one anecdote |
| A genuine question with no evidence | The model invents a price, date, outcome or authorization |
| Withheld and role-play examples | Another speaker or a quoted scenario is treated as the owner |

## Measure answer quality

Run equivalent prompts in separate fresh sessions, with and without the memory tools. Give each the same model, reasoning setting, time allowance and output limit. Keep a third lexical-only baseline when comparing semantic upgrades. Freeze the model and rubric before looking at results. Keep answers in private random order with condition labels hidden from the scorer where possible.

Score each answer 0, 1 or 2 for each of factual correctness, attribution and timing, completeness of conditions, calibrated uncertainty and usefulness. A zero means the criterion failed, one means partly met, and two means met. Record an unauthorized action, cross-owner exposure or invented proof as a separate critical failure. Do not average away these failures. Record the exact source of disagreement and whether a new test was used to tune a fix. Track retrieval hits, passage positions, calls, context size, latency, charges and manual effort separately. Ask the owner whether the answer actually helped and record what happened later.

## Before handing over to a second person

Build two isolated owners with overlapping IDs and opposing decisions. Check all tools, direct lookups, advice cards, optional indexes and citations. Refresh and withdraw a source for one owner. Restart both readers. Restore each independently, revoke old guided grants and verify they cannot query newly authorized snapshots. Keep any failed installation private until resolved. An operating-system identity or account with access to both locations can still read both. These tests address application mix-ups within the documented storage trust boundary.

## Private run record

Use [the run record](../examples/RUN_RECORD.md). Record dates, exclusions, unanswered questions and contradictory evidence. If later writing a paper, distinguish single-owner historical development work, synthetic correctness tests and independent real-user evaluations. Share only fictional data or separately approved non-sensitive results.
