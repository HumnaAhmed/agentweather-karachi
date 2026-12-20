# LLM calls and fallbacks

`agentweather.llm.client.generate(prompt, agent_name, purpose, fallback_text)`
tries in order:

| Level | Provider | Model |
|---:|---|---|
| 0 | Groq | `openai/gpt-oss-120b` |
| 1 | Groq | `openai/gpt-oss-20b` |
| 2 | none | reserved for a third provider |
| 3 | template | the caller's `fallback_text` |

It never raises. It returns the text, provider, model and fallback level.

## No third provider

The only LLM key this project has a place for is `GROQ_API_KEY`
(`.env.example`). A third provider would need a new key, so none was added and
its limits were not researched.

## Source of the model names and limits

Read on 20 December 2026 from Groq's documentation. The models endpoint was not
queried and no real call was made, because no `GROQ_API_KEY` was available.

- Models: <https://console.groq.com/docs/models> lists both IDs as production
  models.
- Limits: <https://console.groq.com/docs/rate-limits>. For each of the two
  models: 10 requests a minute, 100 requests a day, 8,000 tokens a minute,
  200,000 tokens a day. The page has a free and a developer tab, and the text
  read did not say which tab the table was from. It is taken to be the free
  plan because the numbers are far below the developer limits on the models
  page. Check the limits in the Groq console.
- Base URL: <https://console.groq.com/docs/openai>.
- Reasoning: <https://console.groq.com/docs/reasoning>. Both models reason;
  `reasoning_effort` is set to `low`.
- Deprecations: <https://console.groq.com/docs/deprecations>. It gives a
  shutdown date of 16 August 2026 for `llama-3.1-8b-instant` and
  `llama-3.3-70b-versatile`, although the models page still listed them.

Groq states that limits apply to the whole organization, so two agents share
them. Both models are from the same provider: an outage or a bad key stops both,
and the template is used.

## Behaviour

- Each request has a 20 second timeout (the `requests` timeout: it limits
  connecting and each wait for data, not the total time).
- A timeout or error goes straight to the next level. After the first HTTP 429
  there is one wait of the server's `retry-after`, at most 5 seconds.
- An empty, unreadable or cut-off answer counts as a failure.

## Call records

Every attempt gives one record: `event_id`, `created_at` (UTC epoch seconds),
`agent`, `purpose`, `provider`, `model`, `prompt`, `response`, `latency_ms`,
`status` (`success`, `failed`, `fallback_template`), `error` (class name only),
`http_status`, `fallback_level`. Prompt and response are cut at 4,000
characters. Values of environment variables whose name contains KEY, TOKEN,
SECRET or PASSWORD are removed before writing.

By default records go to `logs/agent_call_log.csv`, which git ignores.
