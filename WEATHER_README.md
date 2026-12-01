# Live weather in Ask AI

In Ask AI, leave **Check live weather for places I mention** enabled and describe
an outing, for example:

> I am going to the beach in the Bay Area today. What should I wear?

The selected Qwen model can call `get_weather` before answering. The website
executes the call against Open-Meteo, returns the result to Qwen as a `tool`
message, and displays the weather and its source next to the recommendation.
If **Include an outfit picture** is enabled, the resulting outfit is also
rendered automatically below the text. No separate trip to Virtual try-on is needed.

## Run

Start the website with `bash start_gui.sh`. Ask AI loads the selected model when
needed. Restart any already-loaded model after this update: the website now
starts vLLM with `--enable-auto-tool-choice --tool-call-parser hermes`.
Both configured Qwen models use this same tool interface. The live end-to-end
weather test was run with the 4B FP8 model on an RTX 4060.

Internet access is needed only for weather lookup and initial model downloads.
The weather provider receives the requested place name and the matched city
coordinates, not the full chat, wardrobe, or clothing images. The API does not
require a key for this noncommercial project use. Respect the provider's usage
terms if deploying it beyond the course project.

## Tool boundary

- Input: `{"location": "Bay Area", "when": "today"}`. Location is 2–120
  characters; `when` is `today`, `tomorrow`, or a `YYYY-MM-DD` date.
- Output: matched city, timezone, current temperature and apparent temperature
  in Celsius, wind in km/h, precipitation in mm, and the requested day's forecast.
  The website also displays Fahrenheit temperatures.
- Bay Area is explicitly mapped to San Francisco, California. This assumption
  is visible because the region has different coastal and inland conditions.
  Other ambiguous city searches display the chosen match and ask the user to
  check it. Use a city plus state/country for a more specific destination.
- Forecast dates must appear in the provider's next 16 days. A future trip uses
  the daily forecast, not today's conditions. No location is inferred from IP/GPS.
- Units, numerical ranges and freshness are checked. Current data older than
  three hours is rejected. Missing cities, unavailable dates, malformed calls,
  network failures and incomplete measurements return a visible tool error.
- Only the allowlisted `get_weather` function can execute. The model cannot choose
  arbitrary URLs or commands. Network requests use fixed HTTPS API hosts,
  connection/read timeouts, a response size limit and no redirects.
- One tool invocation is permitted per chat request. The final model turn has
  tools disabled, preventing an unbounded agent loop.

The model is instructed to use the weather for clothing advice and to disclose
lookup failures. Model reasoning and image accuracy remain approximate; a model
can still make a poor recommendation. This tool is not a beach/swimming safety
assessment and does not retrieve tides, surf or water temperature.

## Evidence and tests

`logs/weather-tools.jsonl` records actual executed calls, validated arguments,
results, errors and latency. This local log is ignored by Git. A successful tool
trace is also visible under **Tool call details** in the answer.

Run the deterministic checks without internet or a GPU model:

```bash
python -m unittest discover -s web -p 'test_*.py' -v
```

`web/test_weather.py` covers the Bay Area mapping, tomorrow's forecast, unit
mismatches, missing values, stale data, unknown locations, unavailable dates,
invalid tool calls, network failure logging and the native function-call message
exchange. Test weather values are fixtures; only the live log contains fetched
weather evidence.

Sources: [Open-Meteo forecast API](https://open-meteo.com/en/docs),
[geocoding API](https://open-meteo.com/en/docs/geocoding-api), and
[vLLM tool calling](https://docs.vllm.ai/en/stable/features/tool_calling/).

When **Use my saved wardrobe** is enabled, a separate bounded orchestration path
adds one native `search_wardrobe` call after optional weather lookup. It has at
most three text-model turns and two tool executions. The final outfit references
are checked against saved entries. See WARDROBE_README.md.
