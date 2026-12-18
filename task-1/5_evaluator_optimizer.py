from llm import banner, llm, llm_json, obj, report, step

MAX_ROUNDS = 3
MAX_WORDS = 90

CRITERIA = [
    "Tone is polite and professional.",
    "Gives one specific, honest reason from the request.",
    "Proposes a concrete new date or deadline taken from the request.",
    "Ends with a thank-you.",
]

EVAL_SCHEMA = obj({
    "criteria": {"type": "array", "items": obj({
        "name": {"type": "string"},
        "passed": {"type": "boolean"},
        "comment": {"type": "string"},
    })},
    "feedback": {"type": "string"},
})


def generate(task: str, draft: str | None = None, feedback: str | None = None) -> str:
    if draft is None:
        return llm(
            f"{task}\n\nWrite only the email (subject line and body). Keep it under "
            f"{MAX_WORDS} words in total.",
            effort="low",
            max_tokens=500,
        )
    return llm(
        f"Task: {task}\n\nHere is your previous draft:\n{draft}\n\n"
        f"A reviewer gave this feedback:\n{feedback}\n\n"
        f"Rewrite the email to fix every point. Write only the email, under {MAX_WORDS} words in total.",
        effort="low",
        max_tokens=500,
    )


def evaluate(task: str, draft: str) -> dict:
    rubric = "\n".join(f"{i}. {c}" for i, c in enumerate(CRITERIA, 1))
    reply = llm_json(
        "You are a strict reviewer. Judge the draft against each criterion, one by one. "
        "Mark a criterion passed only if the draft clearly meets it. In 'feedback', give "
        "short, concrete instructions for fixing whatever failed (empty if nothing failed).\n\n"
        f"<request>\n{task}\n</request>\n\n<criteria>\n{rubric}\n</criteria>\n\n<draft>\n{draft}\n</draft>",
        EVAL_SCHEMA,
        effort="medium",
    )
    words = len(draft.split())
    failed = [c for c in reply["criteria"] if not c["passed"]]
    problems = [f"{c['name']}: {c['comment']}" for c in failed]
    if words > MAX_WORDS:
        problems.append(f"Draft has {words} words; the limit is {MAX_WORDS}. Make it shorter.")
    return {"words": words, "criteria": reply["criteria"], "problems": problems,
            "feedback": reply["feedback"], "passed": not problems}


def run_loop(task: str) -> dict:
    step("TASK", task)
    step("RUBRIC (decided by code, judged by the evaluator)",
         "\n".join(f"- {c}" for c in CRITERIA) + f"\n- At most {MAX_WORDS} words (counted by code)")

    draft = generate(task)
    verdict = {}
    for round_number in range(1, MAX_ROUNDS + 1):
        step(f"ROUND {round_number}: GENERATOR draft ({len(draft.split())} words)", draft)
        verdict = evaluate(task, draft)

        lines = [f"[{'pass' if c['passed'] else 'FAIL'}] {c['name']}  {c['comment']}"
                 for c in verdict["criteria"]]
        lines.append(f"[{'pass' if verdict['words'] <= MAX_WORDS else 'FAIL'}] word limit: "
                     f"{verdict['words']} / {MAX_WORDS}")
        status = "PASSED" if verdict["passed"] else "FAILED"
        step(f"ROUND {round_number}: EVALUATOR {status}", "\n".join(lines))

        if verdict["passed"]:
            step("ACCEPTED", f"All criteria met after {round_number} round(s).")
            return {"draft": draft, "rounds": round_number, "passed": True}

        if round_number == MAX_ROUNDS:
            break
        feedback = "\n".join(verdict["problems"]) + f"\n{verdict['feedback']}"
        step(f"ROUND {round_number}: feedback sent to the generator", feedback.strip())
        draft = generate(task, draft, feedback)

    step("STOPPED: round limit reached", f"Best available draft after {MAX_ROUNDS} rounds. Not all criteria met.")
    return {"draft": draft, "rounds": MAX_ROUNDS, "passed": False}


if __name__ == "__main__":
    banner("WORKFLOW 5: EVALUATOR-OPTIMIZER")
    run_loop(
        "Write an email to my professor asking for a 3-day extension on the AI assignment "
        "because I had a fever and could not work. I can submit it by Friday 19 December."
    )
    report()
