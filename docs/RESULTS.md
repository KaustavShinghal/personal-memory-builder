# What did the builder recover?

**Personal Memory Builder 1.0.0 · Local release evaluation · 22 December 2026**

All examples and archives in these software checks are fictional. The study linked in [Research](../research/README.md) used an earlier system and a private, single-owner archive. Its results do not measure this software.

## A correct hit can still give an incomplete answer

A question about a field trial illustrates what went wrong. The reader correctly described the limited trial and the failure in the first real storm, with dated evidence. Both versions omitted the assistant’s earlier prediction. The scoring rule required that prediction, even though a person asking just about the outcome might have been satisfied.

We froze 24 questions and reference passages before the comparison. Six groups contributed four questions each. A separate agent wrote the histories and criteria. A fixed client requested one task brief per question, with the same date and source controls, no follow-up search and a 12,000-character serialized limit. A reader saw the question, any preceding subject and its packet, without the answer key. A separate grading call saw the answer, rubric, delivered evidence and original records. Labels and order were randomized. The reader and grader were both GPT-6.2 Sol. A second model-based review, blind to the labels, checked the judgments and the 88 citation instances across 43 answers that included citations. It retained the grades. There was no independent human rating.

| Frozen first comparison | Earlier portable pilot | Development build |
|---|---:|---:|
| All necessary evidence delivered | 22/24 | 23/24 |
| Strict answer pass | 21/24 | 22/24 |
| Vague questions, strict answers | 2/4 | 3/4 |
| Outcomes, strict answers | 3/4 | 3/4 |
| Historical, precision, absence and identity groups combined, strict answers | 16/16 | 16/16 |
| Recorded critical answer failures | 0/24 | 0/24 |

One answer improved, 23 tied and none regressed. This is a small constructed comparison. One extra pass is weak evidence for a general advantage. Three of the five failing answers across both arms had empty evidence. Asking for clarification was reasonable, but the rubric required named alternatives or a separate answer for each project. The two other misses omitted the prediction described above. No packets overflowed. The reader never saw an answer from the other arm.

**After inspection**, the builder gained a bounded clarification step for several owner-described options sharing a name and another clue. The known questions then reached 24/24 on evidence delivery. This is a tuned replay. We did not regenerate answers for that replay. Six separate reserve questions produced 6/6 evidence and answer passes in each arm in a follow-up comparison during development. That small check cannot measure the final change in isolation. The exact challenge inputs remain outside the distribution so these comparisons are reported observations, not independently runnable benchmarks. The checks below are a separate, reproducible set.

## What you can run yourself

Start at the top of the source ZIP with Python 3.11 or later. The local trial ran on Windows 11, x64, Python 3.12.14 and SQLite 3.53.1. The [original main run](https://github.com/KaustavShinghal/personal-memory-builder/actions/runs/50992658857) and [v1.0.0 tag run](https://github.com/KaustavShinghal/personal-memory-builder/actions/runs/50993128080) each passed six automated jobs on Windows, Ubuntu and macOS with Python 3.11 and 3.13. These jobs exercise synthetic inputs. They do not measure human installation success or native assistant compatibility.

| Check | Observation | Command |
|---|---|---|
| Harbor decisions | 8 cases, 14 assertions. Dates, speaker, wrong project, unavailable fact and excluded conversation | `python -I -B -X utf8 tools/build_site.py --trace` |
| All 23 read-only tools | Fictional snapshots, actual stdio frames, owner swap, exclusions and integrity checks | `python -B -X utf8 -m unittest discover -s tests -p test_stdio.py` |
| Repeated short conversations | 2,500 inputs, 2,499 eligible, 7,497 messages, three lookups and one denial | `python -I -B -X utf8 tests/scale_trial.py` |
| Varied stress case | 360 inputs, 358 eligible, 1,790 messages including long corrections. 108 timed probes and five denials | `python -I -B -X utf8 tests/stress_trial.py` |
| Full local suite | Run in an isolated checkout. Optional simulated-index tests need NumPy. Some filesystems restrict hard links. | `python -B -X utf8 -m unittest discover -s tests -v` |

In one packaged run on a 16-logical-processor Windows machine, the repeated short archive built in 23.1 seconds. The varied archive took 12.0 seconds to build. Its 108 tool queries had median 30.4 ms and p95 886.9 ms. The first process initialized in 2.09 seconds after verification, without flushing the OS cache. Peak memory was unmeasured. These timings exclude human review and model generation. The two scale checks use generated patterns. They do not measure real archive recall, maximum import size, token usage or success across owners. Query timing varies with the machine, caches and other activity. The [evaluation protocol](EVALUATION.md) explains how to record first results and hold back fresh questions.

## Assistant and installation boundaries

Three independent, fresh Codex assistant sessions started from the same packaged ZIP, each with a different invented export family and owner instructions. All three built a verified local installation, recovered the earlier and current choices and an exception, identified an unknown, excluded a shared-account conversation, tested a generated client command and revoked access. Each initial snapshot contained two conversations and six messages. On complete replacement and separate restore, each contained one conversation and four messages. The withdrawn phrase was absent from both copies. Old snapshots remained readable on disk. A missing ID loses its prior approval but cannot be manually excluded in a review list where it no longer appears.

These sessions used an **earlier ZIP** on one Windows machine. The assistants received the interpreter location, separate test directories, fictional owner answers and the public instructions. They could use the local shell. They did not operate a native file picker or log in to other products.

**Correction to the original release notes in this file.** The runtime changed after those sessions. The [release changes](https://github.com/KaustavShinghal/personal-memory-builder/compare/2cadb1b...fb1ea40) tightened checks for conflicting Claude branches, malformed exclusions and attempts to write into an existing snapshot. Three **scripted** installation workflows then passed 20 command checks each on the final installation ZIP, one workflow per export family. No independent human installation rate was measured.

- The Codex CLI 0.179.0 app-server loaded a disposable project configuration and listed 23 tools. Six direct calls checked the catalog’s underlying archive, original passages, correction, rehearsal, exclusion and time cutoff. Windows initially denied subprocess launch inside a restricted test environment. A retry with a separate test profile succeeded. Disconnect revoked the test grant. The client trial made no model turn.
- The generated Claude Code configuration was parsed and exercised over the underlying stdio transport. Claude Code itself, Claude Desktop, Gemini CLI, hosted ChatGPT and unattended remote access were not verified. See [connection guide](MCP_SERVER.md).
- Eight fresh assistant sessions chose calls against the fictional server through a command-line stdio client. Five first attempts stopped when an in-flight profile format change made an older fixture unverifiable. After rebuilding that fixture, the five sessions could read it. In a manual check of the eight final answers against the fictional criteria, seven covered all listed points. One named both requested opening conditions but omitted a third project’s separate restriction in the rubric. These were supervised development probes, not eight successful first-time installations or a general benchmark.
- Optional hybrid mechanics were checked using a simulated encoder. No pretrained model ships with the project. Semantic quality and resource costs on a large private archive remain unmeasured.
- No volunteers contributed real exports to these release tests. No result proves that this software recognizes every hidden turn, identity boundary, changed plan, or unsafe instruction. Verify an exclusion and check the source before relying on a consequential answer.
