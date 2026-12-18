import json
import sys
from datetime import datetime
from pathlib import Path

from llm import banner, llm_json, obj, report, step
from tools import CLAIMS, READ_TOOLS

AUTO_APPROVE_LIMIT = 500
MAX_STEPS = 12
MAX_HUMAN_ROUNDS = 2
AUDIT_FILE = Path(__file__).resolve().parent / "audit_log.jsonl"

READ_ACTIONS = list(READ_TOOLS)
FINAL_ACTIONS = ["approve_payment", "reject_claim", "request_info"]

STEP_SCHEMA = obj({
    "thought": {"type": "string"},
    "action": {"type": "string", "enum": READ_ACTIONS + FINAL_ACTIONS},
    "category": {"type": "string"},
    "employee_id": {"type": "string"},
    "amount": {"type": "number"},
    "date": {"type": "string"},
    "department": {"type": "string"},
    "text": {"type": "string"},
})

SYSTEM_PROMPT = (
    "You are ReimburseGuard, an expense-claim assistant. You handle ONE claim at a time "
    "and decide what to do with it by calling tools.\n"
    "Read-only tools: get_policy(category), get_employee(employee_id), "
    "find_duplicates(employee_id, amount, date), get_budget(department).\n"
    "Final actions (choose exactly one when you are ready): "
    "approve_payment(amount, text = short note), reject_claim(text = reason), "
    "request_info(text = question for the employee).\n"
    "Rules:\n"
    "1. Before any final action, call get_policy, get_employee, find_duplicates and get_budget, "
    "one per step (use the department returned by get_employee for get_budget).\n"
    "2. Use only facts from tool results. Never invent numbers.\n"
    "3. Never pay more than the policy limit. If the claim is above the limit, approve only "
    "the limit amount and say so in the note.\n"
    "4. Categories that are not reimbursable must be rejected.\n"
    "5. If a human gives feedback on your proposal, take it into account and propose again.\n"
    "Give one action per step. Put your short reasoning in 'thought'. Fill unused fields "
    "with an empty string or 0."
)


def think(claim: dict, history: list[str]) -> dict:
    past = "\n".join(history) if history else "(nothing yet)"
    prompt = (
        f"{SYSTEM_PROMPT}\n\n<claim>\n{json.dumps(claim, indent=2)}\n</claim>\n\n"
        f"<history>\n{past}\n</history>\n\nChoose the next action."
    )
    return llm_json(prompt, STEP_SCHEMA, effort="medium", max_tokens=600)


def fill_arguments(decision: dict, claim: dict) -> dict:
    return {
        "category": decision["category"] or claim["category"],
        "employee_id": decision["employee_id"] or claim["employee_id"],
        "amount": decision["amount"] or claim["amount"],
        "date": decision["date"] or claim["date"],
        "department": decision["department"],
    }


def risk_flags(proposal: dict, facts: dict, claim: dict) -> list[str]:
    flags = []
    if proposal["action"] != "approve_payment":
        return flags
    amount = proposal["amount"]
    if amount > AUTO_APPROVE_LIMIT:
        flags.append(f"amount Rs {amount:,.0f} is above the auto-approve limit of Rs {AUTO_APPROVE_LIMIT}")
    if facts.get("find_duplicates", {}).get("duplicate_found"):
        flags.append("possible duplicate of a past claim")
    limit = facts.get("get_policy", {}).get("limit")
    if limit is not None and amount > limit:
        flags.append(f"amount is above the policy limit of Rs {limit:,.0f}")
    if claim["amount"] > amount:
        flags.append(f"agent is paying less than the claimed Rs {claim['amount']:,.0f}")
    left = facts.get("get_budget", {}).get("budget_left_this_month")
    if left is not None and amount > left:
        flags.append(f"department budget left is only Rs {left:,.0f}")
    return flags


def missing_checks(facts: dict) -> list[str]:
    needed = ["get_policy", "get_employee", "find_duplicates", "get_budget"]
    return [name for name in needed if name not in facts]


def read_choice(message: str, valid: set[str]) -> str:
    while True:
        try:
            answer = input(message).strip().lower()
        except EOFError:
            raise SystemExit("\nNo human is available to answer. Stopping: nothing was executed for this claim.")
        if answer in valid:
            return answer
        print(f"  Please type one of: {', '.join(sorted(valid))}")


def read_amount(message: str, maximum: float) -> float:
    while True:
        try:
            raw = input(message).strip()
        except EOFError:
            raise SystemExit("\nNo human is available to answer. Stopping: nothing was executed for this claim.")
        try:
            value = float(raw)
        except ValueError:
            print("  Please type a number.")
            continue
        if 0 < value <= maximum:
            return value
        print(f"  Amount must be more than 0 and at most {maximum:,.0f}.")


def ask_human(claim: dict, proposal: dict, flags: list[str]) -> dict:
    print("\n" + "!" * 78)
    print(f"  HUMAN APPROVAL NEEDED  -  claim {claim['claim_id']}")
    print("!" * 78)
    print(f"  Claim    : {claim['category']}, Rs {claim['amount']:,.0f} by {claim['employee_id']} - {claim['description']}")
    action = proposal["action"]
    if action == "approve_payment":
        print(f"  Agent proposes : PAY Rs {proposal['amount']:,.0f}")
    elif action == "reject_claim":
        print("  Agent proposes : REJECT the claim")
    else:
        print("  Agent proposes : ASK THE EMPLOYEE FOR MORE INFORMATION")
    print(f"  Detail   : {proposal['text']}")
    print(f"  Agent's reasoning: {proposal['thought']}")
    if flags:
        print("  Why a human is needed:")
        for flag in flags:
            print(f"    - {flag}")
    else:
        print("  Why a human is needed: rejections and employee messages always need approval")

    if action == "approve_payment":
        menu = "\n  [a] approve   [e] edit amount   [f] send feedback to agent   [s] skip / escalate to manager\n  Your choice: "
        valid = {"a", "e", "f", "s"}
    else:
        menu = "\n  [a] approve   [f] send feedback to agent   [s] skip / escalate to manager\n  Your choice: "
        valid = {"a", "f", "s"}
    choice = read_choice(menu, valid)

    if choice == "a":
        return {"kind": "approved", "amount": proposal["amount"]}
    if choice == "e":
        amount = read_amount("  New amount to pay: Rs ", claim["amount"])
        return {"kind": "edited", "amount": amount}
    if choice == "f":
        try:
            feedback = input("  Your feedback for the agent: ").strip()
        except EOFError:
            raise SystemExit("\nNo human is available to answer. Stopping.")
        return {"kind": "feedback", "feedback": feedback or "Please reconsider."}
    return {"kind": "skipped"}


def write_audit(record: dict) -> None:
    record["time"] = datetime.now().isoformat(timespec="seconds")
    with AUDIT_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def execute(claim: dict, proposal: dict, decided_by: str, amount: float | None = None) -> str:
    action = proposal["action"]
    if action == "approve_payment":
        paid = amount if amount is not None else proposal["amount"]
        outcome = f"PAID Rs {paid:,.0f}"
    elif action == "reject_claim":
        outcome = "REJECTED"
    else:
        outcome = "MORE INFO REQUESTED"
    write_audit({"claim_id": claim["claim_id"], "outcome": outcome, "decided_by": decided_by,
                 "agent_proposal": proposal})
    step(f"EXECUTED ({decided_by})", f"{claim['claim_id']}: {outcome}")
    return outcome


def escalate(claim: dict, reason: str) -> str:
    write_audit({"claim_id": claim["claim_id"], "outcome": "ESCALATED TO MANAGER",
                 "decided_by": "human", "reason": reason})
    step("ESCALATED TO MANAGER", f"{claim['claim_id']}: {reason}")
    return "ESCALATED TO MANAGER"


def process_claim(claim: dict) -> dict:
    banner(f"CLAIM {claim['claim_id']}: {claim['category']}  Rs {claim['amount']:,.0f}  ({claim['employee_id']})")
    print(f"  {claim['description']}")

    history: list[str] = []
    facts: dict = {}
    seen_calls: set[str] = set()
    human_rounds = 0
    human_touched = False

    for number in range(1, MAX_STEPS + 1):
        decision = think(claim, history)
        action = decision["action"]
        step(f"AGENT step {number}: {action}", f"thought: {decision['thought']}")

        if action in READ_ACTIONS:
            args = fill_arguments(decision, claim)
            if action == "get_budget" and not args["department"]:
                history.append("OBSERVATION: get_budget needs a department. Call get_employee first.")
                continue
            key = action + json.dumps(args, sort_keys=True)
            if key in seen_calls:
                history.append(f"OBSERVATION: you already called {action}. Use the earlier result and decide.")
                continue
            seen_calls.add(key)
            result = READ_TOOLS[action](args)
            facts[action] = result
            history.append(f"ACTION: {action}\nOBSERVATION: {json.dumps(result)}")
            print(f"  tool result: {json.dumps(result)}")
            continue

        proposal = {
            "action": action,
            "amount": decision["amount"] or claim["amount"],
            "text": decision["text"],
            "thought": decision["thought"],
        }

        missing = missing_checks(facts)
        if missing:
            history.append(f"OBSERVATION: {action} is not allowed yet. Still to call, in this order: "
                           f"{', '.join(missing)}. Call {missing[0]} next.")
            print(f"  (gate) {action} blocked, checks still missing: {', '.join(missing)}")
            continue

        flags = risk_flags(proposal, facts, claim)
        needs_human = action != "approve_payment" or bool(flags)

        if not needs_human:
            step("GATE: low risk", "Within auto-approve limit, no flags. No human needed.")
            outcome = execute(claim, proposal, "agent (auto)")
            return {"claim": claim, "outcome": outcome, "human": human_touched}

        verdict = ask_human(claim, proposal, flags)
        human_touched = True
        write_audit({"claim_id": claim["claim_id"], "event": "human_verdict",
                     "verdict": verdict, "flags": flags, "agent_proposal": proposal})

        if verdict["kind"] in ("approved", "edited"):
            who = "human (approved)" if verdict["kind"] == "approved" else "human (edited amount)"
            outcome = execute(claim, proposal, who, verdict.get("amount"))
            return {"claim": claim, "outcome": outcome, "human": True}

        if verdict["kind"] == "skipped":
            return {"claim": claim, "outcome": escalate(claim, "human chose to escalate"), "human": True}

        human_rounds += 1
        history.append(f"ACTION: {action} (proposed)\nHUMAN FEEDBACK: {verdict['feedback']}")
        if human_rounds >= MAX_HUMAN_ROUNDS:
            return {"claim": claim, "outcome": escalate(claim, "human disagreed twice with the agent"),
                    "human": True}

    return {"claim": claim, "outcome": escalate(claim, "agent hit the step limit"), "human": human_touched}


def main() -> None:
    wanted = set(sys.argv[1:])
    claims = [c for c in CLAIMS if not wanted or c["claim_id"] in wanted]
    banner("REIMBURSEGUARD AI: HUMAN-APPROVED EXPENSE CLAIM AGENT")
    print(f"  Auto-approve limit: Rs {AUTO_APPROVE_LIMIT}. Everything else waits for a human.")
    print(f"  Audit log: {AUDIT_FILE}")

    results = [process_claim(claim) for claim in claims]

    banner("SUMMARY")
    for r in results:
        who = "human involved" if r["human"] else "agent only"
        print(f"  {r['claim']['claim_id']}  Rs {r['claim']['amount']:>7,.0f}  {r['claim']['category']:<13} "
              f"{r['outcome']:<22} ({who})")
    report()


if __name__ == "__main__":
    main()
