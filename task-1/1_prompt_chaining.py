from llm import banner, llm, llm_json, obj, report, step

MAX_WORDS = 70
MIN_FEATURES = 3

FACTS_SCHEMA = obj({
    "product_name": {"type": "string"},
    "target_customer": {"type": "string"},
    "features": {"type": "array", "items": {"type": "string"}},
    "price": {"type": "string"},
})


class ChainStopped(Exception):
    pass


def extract_facts(raw_note: str) -> dict:
    return llm_json(
        "Extract the product facts from this internal note. List each concrete, "
        "customer-facing feature as its own short item. Use 'unknown' for missing "
        f"values.\n\n<note>\n{raw_note}\n</note>",
        FACTS_SCHEMA,
    )


def gate_facts(facts: dict) -> None:
    if facts["product_name"].lower() == "unknown":
        raise ChainStopped("No product name found in the note.")
    if len(facts["features"]) < MIN_FEATURES:
        raise ChainStopped(f"Only {len(facts['features'])} features; need {MIN_FEATURES}.")


def write_copy(facts: dict) -> str:
    return llm(
        f"Write a punchy marketing blurb (max {MAX_WORDS} words, one paragraph, "
        "no headings, no emojis) for the product below. Speak to the target "
        "customer and mention the product name and price.\n\n"
        f"Product: {facts['product_name']}\n"
        f"Target customer: {facts['target_customer']}\n"
        f"Price: {facts['price']}\n"
        "Features:\n- " + "\n- ".join(facts["features"]),
        effort="medium",
    )


def gate_copy(copy: str, facts: dict) -> list[str]:
    problems = []
    words = len(copy.split())
    if words > MAX_WORDS:
        problems.append(f"too long ({words} words, limit {MAX_WORDS})")
    if facts["product_name"].lower() not in copy.lower():
        problems.append("product name is missing")
    return problems


def fix_copy(copy: str, problems: list[str], facts: dict) -> str:
    return llm(
        f"Rewrite this marketing blurb to fix these problems: {'; '.join(problems)}. "
        f"It must stay under {MAX_WORDS} words and include the exact name "
        f"'{facts['product_name']}'. Return only the blurb.\n\n{copy}"
    )


def translate(copy: str, language: str = "Hindi") -> str:
    return llm(
        f"Translate this marketing blurb into natural, fluent {language}. Keep the "
        f"product name in English. Return only the translation.\n\n{copy}"
    )


def run_chain(raw_note: str) -> dict:
    step("INPUT: raw product note", raw_note.strip())

    facts = extract_facts(raw_note)
    step("STEP 1  extract facts (LLM -> JSON)",
         "\n".join(f"{k}: {v}" for k, v in facts.items()))
    gate_facts(facts)
    step("GATE 1  passed", f"{len(facts['features'])} features found")

    copy = write_copy(facts)
    step("STEP 2  write marketing copy (LLM)", copy)

    for attempt in range(2):
        problems = gate_copy(copy, facts)
        if not problems:
            step("GATE 2  passed", f"{len(copy.split())} words, product name present")
            break
        step(f"GATE 2  failed -> STEP 2b fix-up #{attempt + 1}", "; ".join(problems))
        copy = fix_copy(copy, problems, facts)
        step("STEP 2b fixed copy (LLM)", copy)
    else:
        raise ChainStopped("Copy still fails the quality gate after fix-ups.")

    hindi = translate(copy)
    step("STEP 3  translate to Hindi (LLM)", hindi)
    return {"facts": facts, "english": copy, "hindi": hindi}


if __name__ == "__main__":
    banner("WORKFLOW 1: PROMPT CHAINING")

    note = """
    pm notes - DO NOT SHARE. new thing launching q1 is called AquaPulse Smart Bottle.
    for gym ppl / students who forget to drink water. 750ml steel, keeps cold 24h.
    LED ring on cap glows every hour as reminder. app syncs over bluetooth & tracks
    daily intake. battery ~30 days on usb-c. dishwasher safe (w/o cap). rs 1,999.
    competitor is ~2.5k so we're cheaper. maybe launch on amazon first??
    """
    try:
        run_chain(note)
    except ChainStopped as reason:
        step("CHAIN STOPPED by a gate", str(reason))

    banner("Same chain, bad input -> gate 1 stops it early (saves later calls)")
    try:
        run_chain("reminder: buy milk and call the plumber tomorrow")
    except ChainStopped as reason:
        step("CHAIN STOPPED by a gate", str(reason))

    report()
