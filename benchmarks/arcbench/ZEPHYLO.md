# ArcBench in Zephylo

Use the frozen seed-42 split. Each entry in `splits.json` is a zero-based CSV row index. Its hash guards against row order changes. Missing or unreadable files are listed separately from metric failures.

```sh
zephylo arcbench --split dev --ids 1,5,6 --systems zephylo,author,arcdeck \
  --stability --out benchmarks/reports/arcbench_smoke
```

Use a fresh output directory each time. A valid paper-specific quiz can be reused across systems and runs, and its cache is bound to the paper digest, rubric version and quiz writer. Generated decks are built in fresh workspaces. Each condition is repeated three times by default. Set `--repeats 11` for the paper's repetition count. Review `report.json` for raw checklists, stability deltas, order-randomized votes and failed evaluations.

The default Codex generator and vision grader are separate models. A matched execution of the official ArcDeck checkout requires an OpenAI API generator with access to the same model in both projects and an ArcDeck interpreter with its dependencies installed. Configure it with `--generator openai:MODEL`, `--arcdeck-repo` and `--arcdeck-python`. The author deck retains its actual appearance. Both generators use fixed settings and master 1. The checklists implement §4.2 with a fixed local wording. The paper's original GPT-5 scores and perplexity are outside the numeric comparison made here.

The R1 adapter rejects incomplete or unpaired dev cohorts. The CLI never runs evolution. Run the test split only at a milestone, and freeze the implementation before inspecting its scores.
