import time
from concurrent.futures import ThreadPoolExecutor

from llm import banner, llm, llm_json, obj, report, step

MIN_SUBTASKS = 2
MAX_SUBTASKS = 5

PLAN_SCHEMA = obj({
    "subtasks": {"type": "array", "items": obj({
        "title": {"type": "string"},
        "instructions": {"type": "string"},
    })},
})


def plan(goal: str) -> list[dict]:
    reply = llm_json(
        "You are an orchestrator. Break the goal below into between "
        f"{MIN_SUBTASKS} and {MAX_SUBTASKS} independent subtasks that different workers can "
        "do at the same time. Choose the subtasks yourself, based on what this goal needs. "
        "Each subtask has a short title and one or two sentences of instructions.\n\n"
        f"<goal>\n{goal}\n</goal>",
        PLAN_SCHEMA,
        effort="medium",
    )
    subtasks = reply["subtasks"][:MAX_SUBTASKS]
    if len(subtasks) < MIN_SUBTASKS:
        subtasks = [{"title": "Whole goal", "instructions": goal}]
    return subtasks


def work(goal: str, subtask: dict) -> str:
    return llm(
        f"Overall goal: {goal}\n\nYou are one worker. Your subtask is '{subtask['title']}'.\n"
        f"Instructions: {subtask['instructions']}\n\n"
        "Do only your subtask. Answer in at most 80 words, as short bullet points.",
        effort="low",
        max_tokens=600,
    )


def synthesize(goal: str, results: list[tuple[dict, str]]) -> str:
    sections = "\n\n".join(f"## {sub['title']}\n{text}" for sub, text in results)
    return llm(
        f"Goal: {goal}\n\nWorkers have finished their parts:\n\n{sections}\n\n"
        "Combine the parts into one clear, well-organised plan. Remove repetition and fix any "
        "clashes between the parts. Keep it under 200 words.",
        effort="medium",
        max_tokens=900,
    )


def run_orchestrator(goal: str) -> dict:
    step("GOAL", goal)

    subtasks = plan(goal)
    listing = "\n".join(f"{i}. {s['title']}: {s['instructions']}" for i, s in enumerate(subtasks, 1))
    step(f"ORCHESTRATOR planned {len(subtasks)} subtasks (LLM decided at run time)", listing)

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(subtasks)) as pool:
        futures = [pool.submit(work, goal, sub) for sub in subtasks]
        outputs = [f.result() for f in futures]
    wall = time.perf_counter() - started
    results = list(zip(subtasks, outputs))

    for i, (sub, text) in enumerate(results, 1):
        step(f"WORKER {i}: {sub['title']}", text)
    step("WORKERS finished", f"{len(subtasks)} workers ran in parallel in {wall:.1f}s")

    final = synthesize(goal, results)
    step("SYNTHESIZER: combined plan (LLM)", final)
    return {"subtasks": len(subtasks), "final": final}


if __name__ == "__main__":
    banner("WORKFLOW 4: ORCHESTRATOR-WORKERS")
    run_orchestrator("Plan a one-day college tech fest for 300 students with a Rs 50,000 budget.")
    report()
