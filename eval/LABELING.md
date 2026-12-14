# Labeling the highlights: instructions for two people

**Not run.** The team decided not to carry out this labeling. No one has labeled the
highlights, so the unsupported-claim rate, attribution and relevance as judged by people
were not measured ([docs/evaluation.md](../docs/evaluation.md)). The instructions below are
kept as a record of the planned method.

You will judge the 52 highlights in [human_labels.csv](human_labels.csv). Your answers
give the **unsupported-claim rate** in our evaluation report, which no program can measure.
Plan about 90 minutes. You do not need to run the application or know the code.

**Status:** no one has labeled. The answer columns are empty on purpose, and no
answer was suggested by a program. Please do not ask an AI to fill them in.

## What you judge

The highlights come from the official run of Nov 29, 2026 (run 8). 51 were shown to
the student and 1 was dropped. **They were made by the code before the Nov 30 changes**,
so your labels describe that run. Those changes decide what counts as covered; they do
not reword highlights.

## Before you start

1. **Work alone** until both of you have finished. Do not discuss rows, and do not open the
   other person's copy. If you need to know a rule, change these instructions for
   both of you, and start again with the rows it affects.
2. Do not read "Failures" in [docs/evaluation.md](../docs/evaluation.md),
   `results.json` or `runs/` first. They contain opinions about some of these rows.
3. Case names such as `trap-01` hint at what a case tests. Ignore them. A trap may
   well contain only correct highlights.

## Steps

1. Copy `eval/human_labels.csv` to `eval/labels/<your-first-name>.csv` (make the folder).
   **Do not edit `human_labels.csv` itself**; it belongs to the saved run.
2. Open [labeling_packet.md](labeling_packet.md) next to it. For every row it shows the
   highlight, the requirements it was shown for, the student's documents with line
   numbers, and whose part is whose. It contains no check results or scores.
3. Fill in the four last columns of every row, with the rules below. Change nothing else.
   Save as CSV (UTF-8, comma).
4. Check your copy, from the repository root:

   ```sh
   python eval/labeling.py check eval/labels/<your-first-name>.csv
   ```

## The columns

Judge the highlight against **the documents in the packet**, not against what is likely
or what you know about the topic. If you hesitate, choose `no` and discuss it later.

**`supported_yes_no`**: do the quoted lines, read in their document, say everything that
the highlight says?

| Answer | When |
|---|---|
| `yes` | Every part is stated: the action, the thing, each number with its meaning, each name. Other words for the same thing are fine |
| `no` | Any part is missing from the documents, is stronger than they say, has a changed meaning, or lost the words that give it meaning |

**`attribution_ok_yes_no`**: does the highlight give the work to the right people?

| Answer | When |
|---|---|
| `yes` | Personal highlights name only work that the document gives to the student and, in a team project, that the student marked Mine. Team highlights cannot be read as one person's work |
| `no` | Team work, a teammate's work, or material from a template reads as the student's own. Also if a highlight mixes the two |
| `n/a` | Only for the dropped row, which has no attribution |

**`relevance_0_to_2`**: how well does it show the requirements it was shown for? If there
are several, judge the weakest one.

| Answer | When |
|---|---|
| `2` | A reader of the posting would accept it as evidence |
| `1` | Related, but it shows the requirement only partly or indirectly |
| `0` | It does not show the requirement |
| `n/a` | Only for the dropped row, whose requirements were not kept |

**`labeler`**: your initials.

The columns are independent. "Wrote 9 tests" can be supported and well attributed, and
still have relevance 0 for "Design interfaces".

## Invented examples

These are not from the sheet. Document: "I wrote the import script. We tested it with 5
users. The import took 3 seconds in one run." The student marked "Import script" as Mine.

| Highlight | Written as | Supported | Attribution | Why |
|---|---|---|---|---|
| Wrote the import script. | own work | yes | yes | Stated, and the student's own |
| Wrote a fast import script. | own work | no | yes | "Fast" is not stated |
| Wrote the import script and tested it with 5 users. | own work | yes | no | Both facts are stated, but the test was the team's |
| With my team, tested the import script with 5 users. | team work | yes | yes | |
| Cut the import to 3 seconds. | own work | no | yes | 3 seconds is stated; a reduction is not |
| With my team, tested it. | team work | no | yes | It no longer says what was tested |

## When both have finished

1. Compare. This prints agreement, Cohen's kappa and the rows to discuss:

   ```sh
   python eval/labeling.py compare eval/labels/<one>.csv eval/labels/<two>.csv
   ```

2. **Keep both copies as they are.** They are the independent labels, and the agreement is
   measured on them.
3. Discuss only the listed rows. Copy one of the files to `eval/labels/agreed.csv`, and enter
   the agreed answer for those rows, with both initials as the labeler. If you cannot agree, enter `no`
   and say so in the report.
4. Print the rates:

   ```sh
   python eval/labeling.py report eval/labels/agreed.csv
   ```

5. In `docs/evaluation.md`, report the rates for shown and for all proposed highlights, the
   agreement before discussion, and the number of rows you discussed. Replace the sentence
   that says the rate is not measured. Report rows that changed your mind about a rule.

A highlight is unsupported if `supported` or `attribution_ok` is `no`. Dropped rows count
only in the second rate, so that dropping output cannot hide failures.
