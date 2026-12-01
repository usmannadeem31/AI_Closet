# Wardrobe-aware outfit recommendations

In **Ask AI**, leave **Use my saved wardrobe** enabled and ask:

> I am going to the beach in the Bay Area today. Check the weather and choose an outfit from my saved wardrobe.

The app can look up weather, search saved wardrobe entries, select an outfit,
show the selected item photos, and generate an approximate illustration in the
same answer. Uncheck the wardrobe option for general outfit suggestions.

## What the tool reads

`search_wardrobe({"query":"casual beach shorts shirt shoes"})` opens
`data/wardrobe.sqlite3` in SQLite read-only mode. It reads the personal and
imported wardrobe tables. It does not search the entire fashion catalog, add
clothes, edit labels, or send the wardrobe to an external service.

Imported starter clothes already saved in My wardrobe are included. Their cards
say **Imported example** and indicate whether their labels have been reviewed.
A saved entry is not proof that a garment is physically owned, clean, available,
or the right size.

The tool ranks entries using query words and a few explicit occasion synonyms.
It scans up to 2,000 entries per wardrobe table and returns up to ten candidates: three tops, three bottoms, two footwear items
and two outer layers. This is a lightweight keyword search, not an embedding
retriever. The model can only select from that shortlist. A missing match does
not establish that the entire wardrobe lacks the garment.

## Validated model output

The model returns a short explanation and a selection:

```json
{
  "answer": "These saved items work together for a casual outing.",
  "selection": {"top":"W1","bottom":"W4","shoes":"W7","layer":null}
}
```

`W1` etc. are references valid only for that tool result. The server resolves them
back to saved IDs and checks each category. It builds the displayed garment names,
photo URLs, and image-model description from the database labels, not invented
model titles. An unknown reference or a shoe selected as a top is rejected.

If a top, bottom or footwear item is not selected, the answer identifies the gap
and skips full-outfit image generation. It never fills missing wardrobe slots
with invented owned clothes. A selected outer layer is included in the image
prompt along with the selected top.

The illustration is approximate and may change textures, patterns, logos, fit or
other details. The saved item photos shown beside it are the authoritative item
references. The image generator uses text labels, not the selected garment photos;
this is separate from the garment-photo-based Virtual try-on page.

## Runtime and evidence

Run `bash start_gui.sh` using the existing environment. No additional models,
credentials or databases are required for wardrobe search. The app uses native
vLLM function-call messages. With weather and wardrobe enabled, the bounded flow
has at most three text-model turns: optional weather lookup, a named wardrobe
search call, then final selection with tools disabled. The image worker runs
after the text model releases the GPU.

Actual tool traces are visible in the answer and saved locally under
`logs/wardrobe-tools.jsonl` and `logs/weather-tools.jsonl` (both ignored by Git).
The deterministic tests use temporary databases and mocked model/network calls:

```bash
python -m unittest discover -s web -p 'test_*.py' -v
```

`web/test_wardrobe_tool.py` checks that retrieval does not modify the database,
imported provenance is retained, selected references resolve to actual saved IDs,
unknown/wrong-category references are rejected, empty wardrobes do not create
pictures, invalid search arguments cannot run SQL, and a real tool message is
passed back into the mocked final model turn.

For a trip today, the model receives current conditions and rain chance rather
than the daily maximum temperature, to avoid treating a cool evening as a warm
afternoon. For a future trip it receives that day's forecast. The prompt asks for
an available layer below 15°C feels-like or above 20 km/h wind unless the user
declines one; this is model guidance, not a guarantee of sensible clothing advice.


A server-side weather check also adds an available saved outer layer when the
model omits it below 15°C feels-like or above 20 km/h wind. It shows the adjustment
and the measurement in the answer instead of displaying contradictory model
reasoning. An explicit request such as "without a jacket" bypasses this addition.
For future days, the check uses the forecast feels-like low and maximum wind.
This simple rule is a comfort suggestion, not an assessment of garment warmth.
