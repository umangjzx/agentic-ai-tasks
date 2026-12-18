# Task 2: ReimburseGuard AI

**Human-Approved Agentic Expense Claim System**: an agent with a human in the loop.

An employee submits an expense claim. The agent investigates it with tools, then
proposes one of three actions: pay, reject, or ask the employee for more
information. Whether a human must approve is decided by **code**, not by the model.

## Files

| File | Purpose |
|------|---------|
| [agent.py](agent.py) | The agent loop, the approval gate, the human prompt and the audit log |
| [tools.py](tools.py) | Company policy, employees, past claims, sample claims and the four read-only tools |
| [llm.py](llm.py) | LLM call (local Ollama by default, Claude optional) |

## How it works

```
claim -> agent loop (think -> call tool -> read result -> think ...)
             tools: get_policy, get_employee, find_duplicates, get_budget
         -> agent proposes: approve_payment / reject_claim / request_info
         -> GATE (plain Python)
              low risk  (pay <= Rs 500, no flags) -> executes automatically
              anything else -> pauses for a human: approve / edit amount / feedback / escalate
         -> audit_log.jsonl records every proposal and human decision
```

Rules enforced in code, so the model cannot skip them:

* No final decision until all four checks have been called.
* Every rejection and every message to an employee needs human approval.
* A payment needs a human if it is above Rs 500, a possible duplicate, above the
  policy limit, below the claimed amount, or larger than the department's budget left.
* The human can approve, edit the amount, send feedback (the agent then proposes again),
  or escalate to a manager. Two rounds of disagreement escalate automatically.
* If no human answers, nothing is executed.

## Run

```powershell
ollama serve
python agent.py
python agent.py C-102
```

Sample claims: C-101 small lunch, C-102 flight over the limit, C-103 duplicate cab,
C-104 alcohol, C-105 hotel with the department budget nearly used up.

The model defaults to local `qwen2.5:7b`, which follows human feedback and handles the payment path reliably (`gemma3:4b` often ignored feedback). Small models can make poor decisions, which
is exactly why the gate and the human approval exist. To use Claude instead, set
`WORKFLOW_PROVIDER=claude` and `WORKFLOW_MODEL=claude-haiku-5-5` (needs
`pip install anthropic` and `ANTHROPIC_API_KEY`).
