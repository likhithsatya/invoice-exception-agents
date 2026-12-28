"""The company's rules, in code. No model can change a fact or go past a limit in this file."""

from dataclasses import asdict, dataclass

ACTIONS = {
    "approve": "Pay the invoice as billed.",
    "hold": "Wait for goods to arrive or for missing paperwork.",
    "dispute": "Ask the vendor for a corrected invoice.",
    "reject": "Refuse the invoice.",
    "escalate": "Send it to the finance manager.",
}
PRICE_TOLERANCE = 0.02
ESCALATE_ABOVE_CENTS = 1_000_000

# The safest action for each problem, listed from most to least serious.
RESPONSE = {
    "duplicate": "reject",
    "bank_changed": "escalate",
    "vendor_mismatch": "escalate",
    "investigation_failed": "escalate",
    "unknown_order": "hold",
    "price_over": "dispute",
    "over_billed": "dispute",
    "not_received": "hold",
    "large_amount": "escalate",
}


@dataclass(frozen=True)
class Finding:
    code: str
    text: str

    def dict(self) -> dict:
        return asdict(self)


def recommended(codes: set[str]) -> str:
    return next((action for code, action in RESPONSE.items() if code in codes), "approve")


def guard(action: str, codes: set[str], checks_done: set[str], checks_needed: set[str]) -> tuple[str, str]:
    """Check a proposal against the rules. Returns the action to show the person, and why it changed, if it did."""
    if missing := checks_needed - checks_done:
        return "escalate", f"These checks did not finish: {', '.join(sorted(missing))}."
    if action not in ACTIONS:
        return recommended(codes), "The proposal was not a known action."
    problems = [code for code in RESPONSE if code in codes]
    if action == "approve" and problems:
        return recommended(codes), f"Policy forbids payment while this is unresolved: {', '.join(problems)}."
    if {"bank_changed", "vendor_mismatch"} & codes and action not in ("escalate", "reject"):
        return "escalate", "Possible payment fraud always goes to the finance manager."
    return action, ""
