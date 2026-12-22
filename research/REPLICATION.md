# Replicating evidence retrieval on your own fictional data

This guide is for Personal Memory Builder 1.0.0. The [preprint](README.md) describes a separate historical experiment. Here the goal is an understandable, inspectable test of the released system using new invented conversations.

## 1. Replay the known example

Extract the release and work in that directory. Run:

```sh
python -I -B -X utf8 builder.py doctor
python -I -B -X utf8 builder.py demo
python -B -X utf8 -m unittest discover -s tests
```

Then create a saved example. Supply a new absolute, private destination for `<private>/practice` in place of the placeholder.

```text
python -I -B -X utf8 builder.py demo --out <private>/practice
python -I -B -X utf8 builder.py verify --owner demo --release <private>/practice
python -I -B -X utf8 evaluate.py --owner demo --release <private>/practice
```

[The fixture](../examples/conversations.json) is a synthetic ChatGPT-style mapping. [The checks](../examples/checks.json) define exact source expectations. A fixed fixture is valuable for regression testing, but its result cannot imply performance on unseen questions.

## 2. Create new test histories before running the system

Write a fictional conversation history of a few distinct projects. Make dates, roles and source IDs explicit. Add:

- Real changes of mind with a surviving condition.
- Similar project names, or an ambiguous reference that needs clarification.
- A prediction, a successful rehearsal, a later actual failure and a genuinely unknown outcome.
- A short exact clause, a unit or a permitted exception.
- A source that must stay out, including a direct ID query.
- A second fictional owner reusing IDs and project names.

Keep the scoring answer key separate from the data shown to the answering assistant. Freeze source IDs, dated passages, permitted facts, required qualifiers, expected abstentions and any forbidden material before checking the system. Reserve new cases for after improvements.

Build the archive using the [onboarding and setup workflow](../START_HERE.md). Store all experimental inputs and reports in a separate private directory, even for constructed data. Avoid configuring or reading unrelated existing tools.

## 3. Measure the stages

| Stage | Record |
|---|---|
| Retrieval | Did the target conversation appear? Did every necessary source span arrive with correct role and date? |
| Context delivery | Method, query, number of tool calls, selected messages, serialized response size, clipped or omitted evidence |
| Answer | Full factual correctness, appropriate uncertainty or clarification, surviving clauses and supported citations |
| Isolation | Every withheld, cross-owner, future-date or revoked source query should respect its boundary |
| Cost and timing | Environment, model and settings if used, exact context measurement method, elapsed time and actual charges |

Give comparison arms the same questions, reader, time, output and access limits. Use a blind grade order and original sources when possible. Score misses and timeouts. A small result table with explicit denominators is more informative than an unexplained accuracy claim. Preserve the first results separately from tuning. A replay after a fix checks the old case; new cases assess transfer.

## 4. Reproduce the separate scale diagnostic

```sh
python -I -B -X utf8 tests/scale_trial.py
```

The scale diagnostic uses repeated invented records. Report counts, exclusions, build and query timings in the named environment. It is a mechanical storage and retrieval test. It cannot estimate conversational complexity or quality on a real archive of the same number of chats.

See [evaluation guide](../docs/EVALUATION.md) for the check file schema and further owner-specific exercises. Read [release results](../docs/RESULTS.md) for the exact observations recorded with the released implementation.

## 5. Report safely

Share code version, invented fixtures, rubric, environment, outputs and limits that someone else can independently reproduce. If testing personal data, obtain informed consent and keep originals, IDs, paths, questions and raw outputs private. Aggregate results can be reviewed for possible disclosure before sharing. Publication of the preprint does not itself authorize redistribution of a personal archive.
