POLICY = {
    "meals": {"limit": 800, "unit": "per day", "needs_receipt": True,
              "notes": "Alcohol is never reimbursable."},
    "travel_local": {"limit": 1500, "unit": "per trip", "needs_receipt": True,
                     "notes": "Cab, auto or metro for client visits."},
    "flight": {"limit": 20000, "unit": "per trip", "needs_receipt": True,
               "notes": "Needs manager pre-approval. Economy class only."},
    "lodging": {"limit": 6000, "unit": "per night", "needs_receipt": True,
                "notes": "Business trips only."},
    "software": {"limit": 5000, "unit": "per month", "needs_receipt": True,
                 "notes": "Needs written manager approval."},
    "alcohol": {"limit": 0, "unit": "n/a", "needs_receipt": False,
                "notes": "Not reimbursable under any circumstances."},
}

EMPLOYEES = {
    "E101": {"name": "Asha Rao", "department": "Marketing", "manager": "Ravi Nair"},
    "E102": {"name": "Karan Mehta", "department": "Engineering", "manager": "Divya Iyer"},
    "E103": {"name": "Sneha Pillai", "department": "Sales", "manager": "Ravi Nair"},
    "E104": {"name": "Imran Sheikh", "department": "Engineering", "manager": "Divya Iyer"},
}

DEPARTMENT_BUDGET_LEFT = {
    "Marketing": 120000,
    "Engineering": 3500,
    "Sales": 60000,
}

PAST_CLAIMS = [
    {"claim_id": "C-050", "employee_id": "E103", "amount": 1350, "date": "2026-12-02",
     "category": "travel_local"},
    {"claim_id": "C-061", "employee_id": "E101", "amount": 640, "date": "2026-12-05",
     "category": "meals"},
]

CLAIMS = [
    {"claim_id": "C-101", "employee_id": "E101", "category": "meals", "amount": 420,
     "date": "2026-12-15", "description": "Working lunch with design vendor, receipt attached"},
    {"claim_id": "C-102", "employee_id": "E102", "category": "flight", "amount": 24500,
     "date": "2026-12-10",
     "description": "Bengaluru to Delhi economy flight for client workshop, receipt attached"},
    {"claim_id": "C-103", "employee_id": "E103", "category": "travel_local", "amount": 1350,
     "date": "2026-12-02", "description": "Cab to client office, receipt attached"},
    {"claim_id": "C-104", "employee_id": "E104", "category": "alcohol", "amount": 2200,
     "date": "2026-12-12", "description": "Team dinner drinks, receipt attached"},
    {"claim_id": "C-105", "employee_id": "E102", "category": "lodging", "amount": 4800,
     "date": "2026-12-11",
     "description": "One night hotel in Delhi during the client workshop, receipt attached"},
]


def get_policy(category: str) -> dict:
    entry = POLICY.get(str(category).strip().lower())
    if entry is None:
        return {"error": f"unknown category '{category}'", "known_categories": list(POLICY)}
    return {"category": category, **entry}


def get_employee(employee_id: str) -> dict:
    entry = EMPLOYEES.get(str(employee_id).strip().upper())
    if entry is None:
        return {"error": f"unknown employee '{employee_id}'"}
    return {"employee_id": employee_id, **entry}


def find_duplicates(employee_id: str, amount: float, date: str) -> dict:
    matches = [c for c in PAST_CLAIMS
               if c["employee_id"] == str(employee_id).strip().upper()
               and abs(c["amount"] - float(amount)) < 0.01 and c["date"] == str(date).strip()]
    return {"duplicate_found": bool(matches), "matching_past_claims": matches}


def get_budget(department: str) -> dict:
    left = DEPARTMENT_BUDGET_LEFT.get(str(department).strip())
    if left is None:
        return {"error": f"unknown department '{department}'"}
    return {"department": department, "budget_left_this_month": left}


READ_TOOLS = {
    "get_policy": lambda a: get_policy(a["category"]),
    "get_employee": lambda a: get_employee(a["employee_id"]),
    "find_duplicates": lambda a: find_duplicates(a["employee_id"], a["amount"], a["date"]),
    "get_budget": lambda a: get_budget(a["department"]),
}
