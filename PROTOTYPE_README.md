# AI Closet: first working prototype

This command-line path adds retrieval-augmented generation (RAG) to AI Closet. It validates a query, reads up to three clothing-library records, passes those records to Qwen, checks the selected product ID, and prints a structured result. It does not modify the library or personal wardrobe. The website remains a separate interface; its Ask AI feature does not use this retrieval path.

## Setup

Tested on Ubuntu, Python 3.12, an RTX 4060 with 8 GB VRAM, and the packages in `requirements.txt`.

```bash
git clone git@github.com:usmannadeem31/AI_Closet.git
cd AI_Closet
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Existing installations can activate their current working vLLM environment instead.

Download [Fashion Product Images (Small)](https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-small) and import its ZIP once:

```bash
python scripts/import_fashion.py /path/to/fashion-product-images-small.zip
```

This creates `data/fashion.sqlite3`. The database, model weights and personal wardrobe are excluded from Git. The real recorded runs used 44,441 imported products. The dataset retains its source terms; no ownership or availability of these products is implied.

## Start the local model

In terminal 1, with the environment activated:

```bash
VLLM_USE_FLASHINFER_SAMPLER=0 vllm serve Qwen/Qwen3-VL-2B-Instruct-FP8 \
  --host 127.0.0.1 --port 8000 --served-model-name ai-closet-local \
  --quantization fp8 --dtype bfloat16 --max-model-len 2048 \
  --max-num-seqs 1 --gpu-memory-utilization 0.80 --enforce-eager \
  --limit-mm-per-prompt '{"image":{"count":1,"width":512,"height":512},"video":0}' \
  --mm-processor-cache-gb 0
```

The first launch downloads the model. Wait for application startup to complete. If this checkpoint is already running through the website, reuse that server. The prototype verifies the served checkpoint rather than trusting the alias alone. The 4B checkpoint is not accepted by this initial CLI adapter.

## Run three examples

In terminal 2, activate the same environment, then run from the repository root:

```bash
python scripts/prototype.py --query polo --color Black
python scripts/prototype.py --query jeans --color Blue
python scripts/prototype.py --query jacket --color Black
```

The default gender filter is `Men`; use `--gender Women`, `--gender Unisex` or `--gender ""` to change it. Retrieval is a literal title substring search with exact optional filters, not semantic/vector ranking. Obvious child-related titles are excluded by a simple substring heuristic. Results are ordered by source ID and capped at three.

JSON output includes the selected source product, model explanation, retrieved IDs and run ID. Runtime logs append to `logs/prototype.jsonl`. Each run logs query length, stages, per-stage latency, retrieved IDs, prompt length, model/token metadata, raw reply and final output. These demonstration logs contain queries and outputs; review/redact them before sharing real user data.

No matches returns `status: not_found` without calling the model. An unavailable database or model produces an explicit error. Press Ctrl+C in terminal 1 when finished with the model.

## Failure injection and checks

```bash
python scripts/prototype.py --query '   '
python -m unittest discover -s scripts -p 'test_prototype.py' -v
```

The whitespace input returns an error with exit code 2. Only validation runs; retrieval and inference do not run. Tests also cover malformed/unknown model IDs, incomplete output, invalid source fields, no matches and literal wildcard handling, using a temporary database and mocked generation.

Recorded **real model** examples and the empty-input failure are in `examples/prototype_runs.jsonl`; readable outputs are in `examples/prototype_outputs.json`. They were captured on October 23, 2026 (America/Denver); JSONL timestamps use UTC, October 24. Model startup is excluded from measured run latency. Unit tests use mocks and are distinct from these real examples.

## Limits

This is a deterministic retrieve-then-generate pipeline, not a model-selected tool loop. Candidate membership is enforced, but the explanation can still misinterpret source labels. SQL substring search can miss synonyms and does not rank by relevance. Token usage is recorded after generation; token-budget preflight, live monitoring alerts, recommendation quality evaluation and integration into the website are future work.
