# Connect a model or scoring service

Choose the request format your service accepts. For a service with a different API, put a small HTTP endpoint in front of it and use [the judge format](#use-your-own-scoring-software). The same review, approval and blind test rules apply.

## Add a local model

Create `models.toml` in a private folder. Replace the example model with the exact ID returned by your running service. To offer only the services you list, put `include_builtins = false` at the top of the file, before any `[[models]]` block. This also keeps faultbook from reading `OPENAI_API_KEY`.

```toml
[[models]]
name = "Workstation"
protocol = "ollama"
model = "meter:3"
destination = "http://127.0.0.1:11434/api/chat"
price = "free"
```

[Build the frontend](../frontend/README.md#run-locally). From the repository root, start the app with your file.

```sh
export FAULTBOOK_MODELS="$HOME/models.toml"
uv run --locked python -m faultbook.api --home "$HOME/faultbook" --project preview --frontend frontend/dist
```

Open **Review**, choose **Judges**, then **Model judge**. Select the service and [preview a request](paid-judge.md#preview-a-request-without-sending-it). Check where the server sends data. A local address can still forward requests or bill an account. Faultbook never starts or downloads a model.

## Add a hosted service

Append another `[[models]]` block for each model and restart the app. This endpoint, model, input limit and pricing are fictional.

```toml
[[models]]
name = "Lab"
protocol = "chat"
model = "lab/meter:3"
destination = "https://judge.example/v1/chat/completions"
key_env = "LAB_API_KEY"
price = { input_cents = 100, output_cents = 200, max_input_tokens = 4096 }
```

Use a file you control. It chooses the destinations and which environment variables the server can send to them. Set a separate key in the server environment for each service. Omit `key_env` for a service that needs no key. `OPENAI_API_KEY` is reserved for the built-in options.

Use a distinct service name and model pair for each entry. The app saves the name, protocol, destination and model with the judge. Keep secrets out of all four. Give the full endpoint path without credentials, query parameters or fragments. Use HTTPS except on `127.0.0.1` or `[::1]`. Faultbook never follows redirects or substitutes a different model. Use a fixed model version when possible. A server can change what runs under an alias.

| Protocol | What the endpoint must accept | Key header if configured |
|---|---|---|
| `ollama` | [Chat](https://docs.ollama.com/api/chat) with “a JSON schema” in `format`, non-streaming output and a token limit in `options.num_predict` | Bearer |
| `chat` | [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) with “json_schema” in `response_format` and `max_completion_tokens` | Bearer |
| `responses` | [Responses](https://developers.openai.com/api/docs/guides/structured-outputs) with “structured `text.format`”, `store=false` and `max_output_tokens` | Bearer |
| `messages` | [Messages](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) with “your schema in `output_config.format`” and `max_tokens` | `x-api-key` |
| `judge` | A JSON request and verdict as shown below | Bearer |

Each service must return one complete JSON response with HTTP 200 and the exact requested model ID. Check the [request and reply examples](../tests/judges/test_configured.py) against your service. A shared endpoint name alone does not guarantee compatibility.

## Estimate the cost

Set `price = "free"` only if you know the service charges nothing. For a paid service, enter whole US cents per million input and output tokens. Use rates high enough to cover every applicable tier. Set `max_input_tokens` to an upper bound the service enforces, including templates and instructions. Faultbook requests at most 512 output tokens.

For the Lab example, one request reserves up to $0.00512 for 4,096 input tokens and 512 output tokens. The app settles the charge from reported token counts. The rough estimate assumes four bytes per input token and 100 output tokens. The local budget cannot enforce your service's limits. If the service has other fees or no enforceable limit, use a gateway that enforces a cap before connecting it.

## Use your own scoring software

Choose `protocol = "judge"` for a custom evaluator. It can use a model, a rules engine or any program that returns a verdict. Faultbook sends one JSON POST per eligible trace. The instructions below are shortened.

```json
{
  "model": "units-v1",
  "instructions": "Fail when the reading has no unit.",
  "evidence": {"answer": "8"},
  "max_output_tokens": 512
}
```

Treat evidence as untrusted data. Return `Pass` when the failure is absent and `Fail` when it is present. Include a nonempty reason of at most 4,000 characters. Only send a verdict for a finished evaluation.

```json
{
  "model": "units-v1",
  "reason": "The reading has no unit.",
  "verdict": "Fail",
  "usage": {"input_tokens": 40, "output_tokens": 15}
}
```

Free services may omit `usage`. A paid service must report both counts. If the service cannot finish, return an error. Faultbook stops on an unreadable reply and counts the approved maximum when the cost is unknown. [See how to resume](paid-judge.md#when-something-goes-wrong).
