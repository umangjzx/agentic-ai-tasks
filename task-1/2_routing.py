from llm import banner, llm, llm_json, obj, report, step


ROUTES = {
    "billing": {
        "description": "charges, refunds, invoices, payment methods, plan prices",
        "effort": "low",
        "system": (
            "You are a billing specialist at CloudNote, a SaaS note app. Plans: "
            "Free, Pro (Rs 299/month), Team (Rs 799/user/month). Refunds are allowed "
            "within 14 days of a charge. Be precise about amounts and next steps. "
            "Never promise a refund outside policy: offer to escalate instead."
        ),
    },
    "technical": {
        "description": "bugs, errors, crashes, sync problems, integrations, API",
        "effort": "high",
        "system": (
            "You are a senior support engineer at CloudNote. Diagnose the problem "
            "step by step: list the most likely causes first, then give numbered "
            "troubleshooting steps the user can follow, and say what information "
            "to send back if the steps do not help."
        ),
    },
    "account": {
        "description": "login, password reset, 2FA, email change, deleting an account",
        "effort": "low",
        "system": (
            "You are an account-security agent at CloudNote. Give clear steps. "
            "Never ask for a password or a 2FA code. For account deletion, explain "
            "that it is permanent after 30 days."
        ),
    },
    "general": {
        "description": "product questions, feature requests, feedback, anything else",
        "effort": "low",
        "system": (
            "You are a friendly CloudNote product guide. Answer briefly and warmly. "
            "If it is a feature request, thank the user and say it was logged."
        ),
    },
}

ROUTER_SCHEMA = obj({
    "category": {"type": "string", "enum": list(ROUTES)},
    "confidence": {"type": "number"},
    "sentiment": {"type": "string", "enum": ["positive", "neutral", "frustrated", "angry"]},
    "reason": {"type": "string"},
})

CONFIDENCE_THRESHOLD = 0.6


def classify(ticket: str) -> dict:
    menu = "\n".join(f"- {name}: {r['description']}" for name, r in ROUTES.items())
    return llm_json(
        "Classify this customer support ticket into exactly one category.\n"
        f"Categories:\n{menu}\n\n"
        "confidence is your probability (0 to 1) that the category is right. "
        "reason is one short sentence.\n\n"
        f"<ticket>\n{ticket}\n</ticket>",
        ROUTER_SCHEMA,
        effort="low",
    )


def handle(ticket: str, route_name: str) -> str:
    route = ROUTES[route_name]
    return llm(
        f"Reply to this customer in under 120 words.\n\n<ticket>\n{ticket}\n</ticket>",
        system=route["system"],
        effort=route["effort"],
    )


def route_ticket(ticket: str) -> dict:
    step("TICKET", ticket)
    decision = classify(ticket)
    step("ROUTER decision (LLM -> JSON)",
         f"category={decision['category']}  confidence={decision['confidence']:.2f}  "
         f"sentiment={decision['sentiment']}\nreason: {decision['reason']}")

    if decision["confidence"] < CONFIDENCE_THRESHOLD or decision["sentiment"] == "angry":
        step("ROUTE -> HUMAN ESCALATION",
             "Low confidence or angry customer: sent to the human support queue.")
        return {"route": "human", **decision}

    route = ROUTES[decision["category"]]
    answer = handle(ticket, decision["category"])
    step(f"ROUTE -> {decision['category'].upper()} handler (effort={route['effort']})", answer)
    return {"route": decision["category"], "answer": answer, **decision}


if __name__ == "__main__":
    banner("WORKFLOW 2: ROUTING")
    tickets = [
        "Hi, I was charged Rs 299 twice this month on my Pro plan. Can I get one back?",
        "Since yesterday's update the Windows app crashes with error 0xC0000005 "
        "whenever I open a note that has an image in it. Sync on my phone still works.",
        "I lost my phone and now I can't get past the 2FA screen. How do I log in?",
        "Would love a dark mode for the web version! Great app otherwise.",
        "THIS IS THE THIRD TIME I'M WRITING. Your app deleted all my notes and "
        "nobody is answering. Fix it NOW or I'm leaving.",
    ]
    results = [route_ticket(t) for t in tickets]

    banner("SUMMARY: where each ticket went")
    for i, r in enumerate(results, 1):
        print(f"  ticket {i}: {r['route']:<10} (router said {r['category']}, "
              f"conf {r['confidence']:.2f}, {r['sentiment']})")
    report()
