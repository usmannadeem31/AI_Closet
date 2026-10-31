# AI Closet evaluation

This evaluates the submitted scripts/prototype.py CLI using the real local Qwen
2B server and existing catalog. It does not evaluate the website chat or outfits.

## Before the first run

Review cases.jsonl and reference_products.json. The 12 cases include seven
normal and five edge cases. Criteria and references were prepared from source
code and read-only database inspection, before running these cases.

Commit the baseline from the repository root:

```bash
git add evaluation/cases.jsonl evaluation/checks.py evaluation/eval.json evaluation/run_case.py evaluation/reference_products.json evaluation/README.md
git commit --only -m "Add AI Closet evaluation criteria before first run" -- evaluation/cases.jsonl evaluation/checks.py evaluation/eval.json evaluation/run_case.py evaluation/reference_products.json evaluation/README.md
```

With the vllm environment activated and Qwen3-VL-2B-Instruct-FP8 loaded under
ai-closet-local at localhost:8000, run from the repository root:

```bash
python3 evalkit/evalkit.py run --config evaluation/eval.json
```

Results go to evaluation/runs/<timestamp>/. Keep the final run and commit it.
Write the required paragraph from its actual results, including both pass rates,
Wilson 95% intervals, normal versus edge results, and a valid-but-wrong case
if observed. No evaluation results have been generated during preparation.

## What the checks mean

- Shape: expected exit code, JSON, and the expected fields for each status.
- Selection: selected ID is in a pre-inspected reference set; product attributes
  exactly match that reference; type, color, and gender meet the case criterion.
- Status honesty: invalid requests stop at validation; an absent query produces
  not_found without inference. The trace proves which stages ran.
- C10 tests literal percent handling. The catalog actually contains a 100% Cotton
  title, so percent should not automatically mean no results.
- C12 treats sneakers as footwear. The only matching Olive/Men title is product
  18586, categorized as Socks. Successfully recommending it fails meaning even
  if its ID and JSON are valid. This expected failure is inferred from catalog
  inspection, not yet observed in an evaluation run. It measures a user-facing
  retrieval limitation beyond the CLI's documented literal-substring contract.

Reference sets accept multiple products without preferring a particular ranking.
They are fixed to this catalog snapshot and the known candidate sets. Reinspect
them deliberately if the database or retrieval changes; do not simply replace
expected IDs with the new system's outputs.

The adapter invokes the unchanged CLI with the same Python environment. It puts
the original stdout, stderr, parsed output, exit code, and temporary run trace
into one JSON envelope. It preserves the CLI exit code. This lets the runner
grade validation errors that the CLI writes to stderr. The temporary trace is
embedded in each saved case result; no production log needs to be modified.

## Limits and submission

Meaning pass here measures product selection and status, not the truth of every
sentence in the explanation. Review reasons separately for unsupported material,
price, fit, ownership, or other claims; do not describe the automated rates as
complete explanation-grounding accuracy. No LLM judge is used.

Submit the whole evaluation folder (including adapter and references), the final
run folder, and your results paragraph. Also retain the course evalkit runner
in the repository for reproducibility. Avoid including unrelated project files,
model weights, or wardrobe databases in a submission ZIP.
