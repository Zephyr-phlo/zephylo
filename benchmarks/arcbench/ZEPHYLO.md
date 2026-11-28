# ArcBench in Zephylo

Use the frozen seed-42 split. Each entry in `splits.json` is a zero-based CSV row index. Its hash guards against row order changes. The 97 eligible papers are frozen as dev 20 and test 77. Dev uses proportional quotas with at least one paper per conference. IDs 68, 75 and 79 are excluded as `source_pdf_unavailable_403`, based on `download_failures.csv`. Reports distinguish these exclusions from unexpected missing files and metric failures. Do not retry or bypass the OpenReview restriction for excluded IDs.

```sh
zephylo arcbench --split dev --ids 1,2,5 --systems zephylo,author,arcdeck \
  --stability --out benchmarks/reports/arcbench_smoke
```

Use a fresh output directory each time. A valid paper-specific quiz can be reused across systems and runs, and its cache is bound to the paper digest, rubric version and quiz writer. Generated decks are built in fresh workspaces. Each condition is repeated three times by default. Set `--repeats 11` for the paper's repetition count. Review `report.json` for raw checklists, stability deltas, order-randomized votes and failed evaluations.

The default Codex generator and vision grader are separate models. A matched execution of the official ArcDeck checkout requires an OpenAI API generator with access to the same model in both projects and an ArcDeck interpreter with its dependencies installed. Configure it with `--generator openai:MODEL`, `--arcdeck-repo` and `--arcdeck-python`. The author deck retains its actual appearance. Both generators use fixed settings and master 1. The checklists implement §4.2 with a fixed local wording. The paper's original GPT-5 scores and perplexity are outside the numeric comparison made here.

The R1 adapter rejects incomplete or unpaired dev cohorts. The CLI never runs evolution. Run the test split only at a milestone, and freeze the implementation before inspecting its scores.

## 2026-11-28 dev smoke

The historical 3-paper smoke used IDs 1, 5 and 6 under the original 20/80 manifest. Its results apply to that manifest. Generated decks were fresh. The schema diagnostic subsequently graded those unchanged decks with the validated quizzes. It is an assessment diagnostic and does not qualify as acceptance.

- Zephylo and author have complete diagnostic results for all three papers. The author won all three overall comparisons, with three randomized votes per pair.
- Maximum repeat-score deltas for the two systems were 10/10, 0/0 and 10/10 on papers 1, 5 and 6. Only paper 5 met the ≤5 gate on both systems.
- The native ArcDeck CLI failed its dependency check on `dotenv`. The configured Codex generator also lacks a matching OpenAI API backend for official ArcDeck, so there are no ArcDeck scores.
- The full dev run remains gated on matched generation and stable assessment. The test split has not been evaluated. OpenReview returned 403 for papers 68, 75 and 79 in the test split.
- See the diagnostic report in `benchmarks/reports/arcbench_dev_schema_diagnostics/report.md` and the unmodified protocol smoke in `benchmarks/reports/arcbench_20261128_1609_protocol_smoke/report.md`.
