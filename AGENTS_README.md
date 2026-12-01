# Personalized outfit advice

The Context Agent gathers weather and sourced clothing guidance. The Stylist Agent selects saved clothes using a checked handoff. Both share the local model and have separate, read-only tool permissions.

## Use the website

Start the website, load Qwen 4B, open **Ask AI**, and enable **Personalized outfit advice**. Try:

> Choose clothes for a walk in San Francisco today.

Add clothes to the active profile first. Empty or incomplete wardrobes produce missing slots and tentative advice. Answers show selected clothing, confidence, sources and warnings. This mode does not make purchases or generate outfit pictures.

## Command line

With the model running and the application environment activated, run from the project root:

```bash
python -m agents.run --text 'Choose clothes for a walk in San Francisco today.'
```

Use `--db` for a different profile database, `--base-url` and `--model` for the model endpoint, or `--logs` for another trace directory. The default wardrobe is `data/wardrobe.sqlite3`. Run CLI inference separately from website requests; separate processes do not share the website's GPU lock.

## Components

- `agents/core.py`: contracts, tool dispatch, retries, handoff and output checks.
- `agents/knowledge.json`: reviewed external-source passages and content hashes; local TF-IDF retrieval returns up to three passages.
- `agents/run.py`: command-line entry point.
- `web/wardrobe_tool.py`: read-only search of saved clothing metadata.
- `web/test_agents.py`: regression tests with temporary wardrobes and mocked model/provider replies.

The Context Agent can call only `get_context`. The Stylist Agent can call only `search_wardrobe`. Neither can execute commands, buy products or change wardrobe records. The controller validates source IDs and selected items and lowers confidence when required evidence is missing.

Website traces are stored in `logs/agents/<profile-id>/`; CLI traces default to `logs/agents/`. They contain requests, observations, model output and timing. Logs are excluded from Git.

## Limitations

Plausible but incorrect weather can still produce confident wrong advice. Confidence labels are not probabilities. Clothing labels do not verify fit, material or protection. Guidance is cached locally rather than scraped for every request; review its text and hashes together when updating it.

## Tests

```bash
python -m pip install -r requirements-dev.txt
python scripts/run_tests.py
```

See [README.md](README.md) for setup and [DOCKER_README.md](DOCKER_README.md) for containers.
