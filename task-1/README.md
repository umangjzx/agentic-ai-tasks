# Task 1: Agentic Workflows from Scratch

Three of the five workflow patterns, built **from scratch**. No agent framework
is used (no LangChain, LangGraph or CrewAI). Every workflow is ordinary Python
control flow (`if`, `for`, function calls, a thread pool) around one primitive:
a single call to the Claude Messages API.

| # | Workflow | File | Use case |
|---|----------|------|----------|
| 1 | Prompt Chaining | [1_prompt_chaining.py](1_prompt_chaining.py) | Messy product note → facts → marketing copy → Hindi translation |
| 2 | Routing | [2_routing.py](2_routing.py) | Customer-support tickets sent to specialised handlers |
| 3 | Parallelization | [3_parallelization.py](3_parallelization.py) | Code review: sectioning (3 specialists) + voting (3 voters) |
| – | Shared LLM primitive | [llm.py](llm.py) | `llm()`, `llm_json()`, `.env` loader, trace printing, token stats |

## Setup and run

```powershell
ollama serve
python 1_prompt_chaining.py
python 2_routing.py
python 3_parallelization.py
```

By default the workflows run on a **local Ollama model** (`gemma3:4b`): free, no
API key, no internet. Ollama is called with plain HTTP (`urllib`) on
`localhost:11434`, so nothing besides Python itself is needed.

Switch with environment variables:

```powershell
$env:WORKFLOW_MODEL="qwen2.5:7b"
$env:WORKFLOW_PROVIDER="claude"
$env:WORKFLOW_MODEL="claude-haiku-5-5"
```

The `claude` provider needs `pip install anthropic` and `ANTHROPIC_API_KEY` in a
`.env` file.

---

## 1. Prompt Chaining

```
input → [LLM 1: extract facts as JSON] → GATE 1 → [LLM 2: write copy] → GATE 2 → [LLM 3: translate] → output
                                          │ fail                         │ fail
                                          ▼                              ▼
                                        STOP                     [LLM 2b: fix-up]
```

* The task is split into a **fixed sequence** of small steps. Each step's output
  is the next step's input.
* **Gates** are plain-Python checks between the steps:
  * Gate 1 stops the chain if no product or too few features were found, so no
    later calls are wasted.
  * Gate 2 checks the word limit and that the product name is present. If it
    fails, a fix-up call runs, up to 2 times.
* Step 1 uses **structured output** (a JSON schema), so the next step gets
  reliable fields instead of free text.
* The demo runs a good note (the full chain) and a junk note (stopped at gate 1).

## 2. Routing

```
                         ┌─→ billing handler   (effort: low)
ticket → [ROUTER LLM] ───┼─→ technical handler (effort: high)
         category,       ├─→ account handler   (effort: low)
         confidence,     ├─→ general handler   (effort: low)
         sentiment       └─→ HUMAN escalation  (confidence < 0.6 or angry)
```

* One classifier call returns `{category, confidence, sentiment, reason}`. The
  category is constrained to an enum by a JSON schema.
* Each route has its **own system prompt and its own reasoning effort**. Hard
  technical tickets get more reasoning; simple ones stay cheap and fast.
* A code guardrail on top of the LLM sends low-confidence or angry tickets to a
  human instead of an automatic reply.
* The demo sends 5 tickets, and each ends up on a different route.

## 3. Parallelization

**A) Sectioning:** independent sub-tasks run at the same time, then an aggregator combines them.
```
code ─┬─→ security reviewer    ─┐
      ├─→ performance reviewer ─┼─→ aggregator LLM → prioritised review
      └─→ readability reviewer ─┘
```
**B) Voting:** the same question goes to several voters, and a majority vote decides.
```
code ─┬─→ voter 1 (security auditor) ─┐
      ├─→ voter 2 (pragmatic dev)     ─┼─→ Counter().most_common → BLOCK / APPROVE
      └─→ voter 3 (SRE)               ─┘
```
* Concurrency uses `concurrent.futures.ThreadPoolExecutor`. API calls spend most
  of their time waiting on the network, so threads overlap that waiting.
* The script measures and prints the speed-up. In a sample run, 3 reviewers took
  7.2 s wall-clock against 19.7 s one after another (2.7×).

## Design notes

* **One primitive.** All LLM access goes through `llm.py`. The workflows contain
  only orchestration logic, so each pattern can be read on its own.
* **Code decides, the LLM generates.** Gates, routing thresholds and the vote
  count are deterministic Python. The LLM is used only where language
  understanding is needed.
* **Structured outputs** (`output_config.format` with a JSON schema) are used
  wherever code has to read the LLM's answer, so there is no fragile string parsing.
* **Transparency.** Every step prints its input and output, and each script ends
  with call count, tokens and API time.
