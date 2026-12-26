# Use a model as the judge

Suppose an agent gave a plausible answer, but none of its tool results supported it. You can ask a model to check the answer against those results. Preview a development request and check who will receive it before approving a run.

## Before you start

For a local model, another hosted service or your own scoring software, [configure a service](model-services.md). You can leave the built-in models unused.

To use a built-in OpenAI model, set `OPENAI_API_KEY` in your environment and start faultbook from the same terminal.

```sh
faultbook ui --project demo
```

Faultbook reads keys at startup. Keep them out of model names, URLs, project files and instructions. The browser only needs the name of a missing variable.

## Preview a request without sending it

This works without a key and costs nothing.

1. Open **Review**, then **Judges**, and choose a failure mode.
2. Under **Check**, select **Model judge**. Choose a model and check the destination below it.
3. Select the evidence the model may read. **Tool calls and results** includes each call's arguments and full result. If a requested call is missing or the recorded ID or tool name contradicts the request, the judge records **Missing evidence** and sends nothing for that trace.
4. Choose a development trace, then **Preview exact request**.

The request holds the failure mode, its decision rule, your two approved examples, your instructions and the selected evidence. References, notes, labels and reserved inputs are left out. A [blind test](blind-tests.md) sends the selected evidence of its reserved inputs, after a separate approval.

## Approve the cost

1. Save the draft and freeze it, then choose **See the cost**.
2. For a paid model, set your monthly limit and what you have spent elsewhere this month. Every project in the same faultbook folder shares this budget. If faultbook closes during a paid run, the money for unsent requests stays on hold until you open that project again. Services configured as free skip the budget.
3. Check the destination, the evidence and the maximum, then choose **Approve and send**. Save any budget changes first, or restore the amounts you had before. If you lose the save confirmation, choose **Cancel**, then **See the cost** to check the saved limit.

An approval covers those exact requests once. Faultbook asks again if the evidence or judge changes, a new month begins, another model run starts first or the server restarts. A frozen revision keeps its original service, destination and model. If the service changes, restore its settings or save and freeze a new draft.

If every trace lacks the selected evidence, nothing is sent. You can record those results without a key or a budget.

The built-in estimate allows one token per byte, formatting overhead and a full answer. Check the [rates in the app](../src/faultbook/judges/paid/prices.py) against the published input and output prices per million tokens for [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) (“$0.75” and “$4.50”) and [GPT-5.4](https://developers.openai.com/api/docs/models/gpt-5.4) (“$2.50” and “$15.00”). Longer prompts can cost more. Regional processing, taxes and discounts are excluded. [Configured services](model-services.md#estimate-the-cost) use the rates and limits you supply.

## When something goes wrong

| What happened | What faultbook does | What it counts |
|---|---|---|
| The connection fails before sending or the built-in service rejects the request | Stops and shows why | Nothing |
| A configured service returns an error, the connection drops after sending or a paid service omits usage | Stops and shows why | The approved maximum for that request, since it may have been billed |
| OpenAI refuses one trace because of what it says | Records **Check error** for that trace and stops. Check your instructions, then continue with the rest | Nothing |
| A readable reply contains a refusal, a cut-off answer or a malformed verdict | Records **Check error** and carries on | The price of the reported usage |
| A configured service replies with a different model | Stops before accepting the verdict | The approved maximum or the reported usage at the selected rates, whichever is higher |
| A built-in judge replies with a different model, or any request exceeds its approved maximum | Stops before accepting the verdict | The price of the reported usage at the selected rates |
| The answer arrives but cannot be saved | Stops and says so. Continuing sends that request again | The price of the reported usage each time |
| You change the failure mode during a run | Stops before the next request | The requests already sent |
| Evidence is missing or the built-in service rejects an oversized input | Records **Missing evidence** and carries on | Nothing |

Each request has a two-minute deadline, including connection time. If the deadline expires after sending, faultbook counts the maximum for that request. Compare the budget with your service's billing records. Even a rate-limit error from a gateway can arrive after it ran the model.

Finished results are kept. Choose **See the cost** again to continue with the runs that are left. If the failure mode or the evidence changed, save and freeze a new judge first. faultbook never retries by itself.

## Limits

In one live check, GPT-5.4 mini flagged the fictional measurement `8` for missing its unit. faultbook saved the verdict and settled the cost in its local budget. One example cannot establish accuracy. The automated tests use a stand-in.

- A run sends every remaining eligible trace. Try a few synthetic examples in a separate project first.
- The budget is a local record. Set a limit at the service too, if available.
- Built-in requests set `store` to `false`. OpenAI says [abuse monitoring logs](https://developers.openai.com/api/docs/guides/your-data) are “retained for up to 30 days” by default, with exceptions. Check retention and forwarding for every service, including a local server. Leave out evidence you may not share.
- A model can follow instructions hidden in the evidence. The request tells it not to, but only a [blind test](blind-tests.md) shows how often the judge is wrong.
