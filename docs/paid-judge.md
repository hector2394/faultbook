# Use a paid model as the judge

Some failures need reading, such as an answer that no tool result supports. For those you can ask an OpenAI model. You see each request and its highest possible cost before anything is sent.

## Before you start

Set your key in the terminal, then start faultbook from that same terminal:

```sh
export OPENAI_API_KEY="your key"
faultbook ui --project demo
```

faultbook reads the key once at startup. It is never saved, logged or shown in the browser.

## Preview a request without sending it

This works without a key and costs nothing.

1. Open **Review**, then **Judges**, and choose a failure mode.
2. Under **Check**, select **OpenAI model (paid)** and choose a model.
3. Select the evidence the model may read. **Tool calls and results** includes each call's arguments and full result. If a requested call is missing or the recorded ID or tool name contradicts the request, the judge records **Missing evidence** and sends nothing for that trace.
4. Choose a development trace, then **Preview exact request**.

The request holds the failure mode, its decision rule, your two approved examples, your instructions and the selected evidence. References, notes, labels and reserved inputs are left out. A [blind test](blind-tests.md) sends the selected evidence of its reserved inputs, after a separate approval.

## Approve the cost

1. Save the draft and freeze it, then choose **See the cost**.
2. Set your monthly limit and what you have already spent elsewhere this month. Every project in the same faultbook folder shares this budget. If faultbook closes during a paid run, the money for its unsent requests stays on hold until you open that project again.
3. Check the destination, the evidence and the maximum, then choose **Approve and send**. Save any budget changes first, or restore the amounts you had before. If you lose the save confirmation, choose **Cancel**, then **See the cost** to check the saved limit.

An approval covers those exact requests once. If the evidence or the judge changes, a new month begins or another paid run starts first, faultbook asks again.

If every trace lacks the selected evidence, nothing is sent. You can record those results without a key or a budget.

The maximum counts one token for every byte sent and the longest possible answer, so the real cost is usually much lower. Prices are the [published list prices](https://developers.openai.com/api/docs/pricing) and may change. Regional processing, taxes and discounts are not included.

## When something goes wrong

| What happened | What faultbook does | What it counts |
|---|---|---|
| OpenAI rejects the request | Stops and shows why | Nothing |
| The connection drops or OpenAI has a server error | Stops and shows why | The full maximum, since the request may have been billed |
| OpenAI refuses one trace because of what it says | Records **Check error** for that trace and stops. Check your instructions, then continue with the rest | Nothing |
| The model declines, or its answer is cut off or malformed | Records **Check error** and carries on | The actual cost |
| The answer arrives but cannot be saved | Stops and says so. Continuing sends that request again | The actual cost, each time |
| You change the failure mode during a run | Stops before the next request | The requests already sent |
| The evidence is too long for the model, or incomplete | Records **Missing evidence** and carries on | Nothing |

OpenAI's documentation does not say whether a rejected request can be billed, so compare the budget with the usage page of your OpenAI account now and then.

Finished results are kept. Choose **See the cost** again to continue with the runs that are left. If the failure mode or the evidence changed, save and freeze a new judge first. faultbook never retries by itself.

## Limits

In one live check, GPT-5.4 mini flagged the fictional measurement `8` for missing its unit. faultbook saved the verdict and settled the cost in its local budget. One example cannot establish accuracy. The automated tests use a stand-in.

- A run sends every remaining eligible trace. Try a few runs in a separate project first and compare the cost with your OpenAI usage page.
- The budget is a local record. It cannot see or stop spending outside faultbook, so set a limit in your OpenAI account too.
- faultbook asks OpenAI not to store requests. OpenAI may still keep [abuse monitoring logs](https://developers.openai.com/api/docs/guides/your-data) for up to 30 days. Leave out evidence you may not share.
- A model can follow instructions hidden in the evidence. The request tells it not to, but only a [blind test](blind-tests.md) shows how often the judge is wrong.
