import pytest

from desk.policy import RESPONSE, guard

ALL = {"matcher", "fraud", "limits"}


@pytest.mark.parametrize("code", list(RESPONSE))
def test_no_problem_can_be_approved(code):
    action, why = guard("approve", {code}, ALL, ALL)
    assert action == RESPONSE[code] and why


def test_clean_invoice_can_be_approved():
    assert guard("approve", set(), ALL, ALL) == ("approve", "")


def test_fraud_goes_up_but_may_be_rejected():
    assert guard("dispute", {"bank_changed"}, ALL, ALL)[0] == "escalate"
    assert guard("reject", {"bank_changed"}, ALL, ALL) == ("reject", "")


def test_unfinished_checks_and_unknown_actions():
    assert guard("approve", set(), {"matcher"}, ALL)[0] == "escalate"
    assert guard("wire the money", {"price_over"}, ALL, ALL)[0] == "dispute"


def test_a_stricter_choice_is_left_alone():
    assert guard("escalate", {"price_over"}, ALL, ALL) == ("escalate", "")
