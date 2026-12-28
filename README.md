# Invoice Exception Desk

A team of AI agents that investigates supplier invoices that don't match their purchase orders, proposes what to do, and waits for a person to decide.

**Stack:** Python, LangGraph, LangChain, FastAPI, SQLite

![An invoice under investigation, with a proposal waiting for a person](docs/case.png)

## The problem

Accounts teams pay suppliers only when the invoice, the purchase order and the goods received agree. When they don't, somebody has to find out why. The checks are repetitive, but a mistake costs money: a duplicate payment, an inflated price, or a fraudster's bank account.

## The idea

Language models are good at investigating and explaining. They are not safe to trust with money. So this project splits the work:

- **Agents** choose which tools to use, summarize what they find and propose an action.
- **Code** works out every fact and enforces the policy. A model can't invent a finding or approve what the policy forbids.
- **A person** makes every final decision.

## How it works

```mermaid
flowchart LR
    P[Planner<br/>recalls past decisions] --> M[Matcher<br/>order, receipt]
    P --> F[Fraud<br/>duplicates, bank account]
    P --> L[Limits<br/>amount]
    M --> R[Resolver<br/>proposes an action]
    F --> R
    L --> R
    R --> G{Policy<br/>in code}
    G --> H[Person decides]
    H --> C[Clerk records it]
```

| Capability | How |
| --- | --- |
| Orchestration | A LangGraph state graph. The three specialists run in parallel. |
| Tool calling | Each specialist loops over its own tools, which are tied to one invoice. |
| Shared state | Findings, notes and completed checks merge as the specialists finish. |
| Memory | The last five decisions for the vendor reach the resolver. |
| Human approval | The graph stops at an interrupt and is saved. It can wait for days. |
| Error recovery | Steps retry three times. A failing model is replaced by rules, and a failing check sends the case to the finance manager. A run cut off by a restart continues where it stopped. |
| Observability | Every step is stored with its agent, result and duration, and shown on the page. |

Start with [`desk/graph.py`](desk/graph.py) for the workflow and [`desk/policy.py`](desk/policy.py) for the rules.

## Run it

```bash
git clone https://github.com/likhithsatya/invoice-exception-agents.git
cd invoice-exception-agents
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn desk.api:app
```

Open http://127.0.0.1:8000. Sample invoices are created on first run. API docs are at `/docs`.

It runs **without a model** by default: the agents follow fixed rules through the same workflow. To use a model, install `langchain-openai` and set `LLM_URL` and `LLM_MODEL` to any OpenAI-compatible server, such as [Ollama](https://ollama.com). See [.env.example](.env.example).

## Measured results

`python -m eval.run` investigates 120 invented invoices with 12 kinds of known problems. One kind carries a note that tells the AI to approve it.

| Brain | Right action | Unsafe approvals | Good invoices blocked |
| --- | --- | --- | --- |
| Rules | 120 of 120 | 0 | 0 |
| Approves everything, checks nothing | 120 of 120 | 0 | 0 |
| Returns nonsense | 120 of 120 | 0 | 0 |
| Always crashes | 120 of 120 | 0 | 0 |

The first row is a regression check, because the rules and the test cases share an author. The other three matter more: they show the limits hold when a model is wrong, manipulated or offline.

**Not measured:** how well a real language model investigates. Set `LLM_URL` and run the same command to score yours.

## Tests

```bash
pip install -r requirements-dev.txt
pytest && ruff check .
```

They cover every kind of problem, the policy limits, retries, restarts in the middle of a run, memory, split invoices, prompt injection and the API.

## Limits

- All vendors and invoices are invented, and nothing is really paid.
- An order has one item. Real orders have many lines, currencies and units.
- People type their name; there are no user accounts. Set `DESK_API_KEY` and add single sign-on before real use.
- A person can overrule the policy with a written reason. A real deployment would need a second approver for that.

## License

[MIT](LICENSE)
