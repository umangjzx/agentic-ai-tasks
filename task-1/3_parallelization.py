import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from llm import banner, llm, llm_json, obj, report, step


def run_parallel(tasks: dict) -> tuple[dict, float, float]:
    def timed(fn):
        t = time.perf_counter()
        out = fn()
        return out, time.perf_counter() - t

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        futures = {name: pool.submit(timed, fn) for name, fn in tasks.items()}
        done = {name: f.result() for name, f in futures.items()}
    wall = time.perf_counter() - start
    results = {name: out for name, (out, _) in done.items()}
    serial = sum(secs for _, secs in done.values())
    return results, wall, serial


CODE_UNDER_REVIEW = '''
import sqlite3

def get_user_orders(username):
    conn = sqlite3.connect("shop.db")
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE name = '" + username + "'")
    user = cur.fetchone()
    orders = []
    for order_id in range(0, 100000):
        cur.execute("SELECT * FROM orders WHERE id = " + str(order_id))
        row = cur.fetchone()
        if row and row[1] == user[0]:
            orders.append(row)
    return orders
'''

FINDINGS_SCHEMA = obj({
    "findings": {"type": "array", "items": obj({
        "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
        "issue": {"type": "string"},
        "fix": {"type": "string"},
    })},
})


REVIEWERS = {
    "security": "Review ONLY for security vulnerabilities (injection, secrets, "
                "unsafe input handling). Ignore style and speed.",
    "performance": "Review ONLY for performance and resource problems (algorithmic "
                   "cost, wasted queries, leaked connections). Ignore security and style.",
    "readability": "Review ONLY for readability and maintainability (naming, error "
                   "handling, structure). Ignore security and speed.",
}


def review(aspect: str, code: str) -> dict:
    return llm_json(
        f"{REVIEWERS[aspect]} Report at most 3 findings, one short sentence each."
        f"\n\n<code>\n{code}\n</code>",
        FINDINGS_SCHEMA,
        effort="medium",
    )


def sectioning(code: str) -> str:
    tasks = {aspect: (lambda a=aspect: review(a, code)) for aspect in REVIEWERS}
    results, wall, serial = run_parallel(tasks)

    for aspect, res in results.items():
        lines = [f"[{f['severity']}] {f['issue']}\n      fix: {f['fix']}"
                 for f in res["findings"]] or ["(no findings)"]
        step(f"PARALLEL reviewer: {aspect}", "\n".join(lines))
    step("TIMING", f"3 calls took {wall:.1f}s wall-clock vs {serial:.1f}s if run "
                   f"one after another ({serial / wall:.1f}x speed-up)")

    merged = "\n".join(f"{aspect.upper()}: {res['findings']}" for aspect, res in results.items())
    summary = llm(
        "You are a lead engineer. Merge these independent code-review sections into "
        "one prioritised action list (most severe first, max 5 bullets) followed by "
        f"a one-line verdict.\n\n{merged}",
        effort="medium",
    )
    step("AGGREGATOR (LLM) - final review", summary)
    return summary


VOTE_SCHEMA = obj({
    "verdict": {"type": "string", "enum": ["BLOCK", "APPROVE"]},
    "reason": {"type": "string"},
})

VOTER_LENSES = [
    "You are a strict security auditor.",
    "You are a pragmatic senior developer who dislikes blocking merges for nitpicks.",
    "You are an SRE responsible for production stability.",
]


def vote(lens: str, code: str) -> dict:
    return llm_json(
        "Should this code be allowed to merge into production? Answer BLOCK if it "
        "has any issue serious enough to stop the merge, otherwise APPROVE. "
        f"Give a one-sentence reason.\n\n<code>\n{code}\n</code>",
        VOTE_SCHEMA,
        system=lens,
        effort="low",
    )


def voting(code: str) -> str:
    tasks = {f"voter {i + 1}": (lambda l=lens: vote(l, code))
             for i, lens in enumerate(VOTER_LENSES)}
    results, wall, serial = run_parallel(tasks)

    for (name, res), lens in zip(results.items(), VOTER_LENSES):
        step(f"PARALLEL {name} - {lens}", f"{res['verdict']}: {res['reason']}")

    tally = Counter(res["verdict"] for res in results.values())
    decision = tally.most_common(1)[0][0]
    step("VOTE TALLY", f"{dict(tally)}  ->  DECISION: {decision}   "
                       f"({wall:.1f}s wall-clock vs {serial:.1f}s serial)")
    return decision


if __name__ == "__main__":
    banner("WORKFLOW 3: PARALLELIZATION")
    step("CODE UNDER REVIEW", CODE_UNDER_REVIEW.strip())

    banner("3A  SECTIONING: different sub-tasks in parallel, then aggregate")
    sectioning(CODE_UNDER_REVIEW)

    banner("3B  VOTING: same question, 3 parallel voters, majority wins")
    voting(CODE_UNDER_REVIEW)

    report()
