import sqlite3

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

import desk.graph as graph_module
from desk.books import Books
from desk.brains import ModelBrain, RuleBrain
from desk.graph import Desk
from desk.samples import KINDS, TRAP, fill
from eval.run import Broken, Garbled, Reckless, score


@pytest.mark.parametrize(("kind", "action"), KINDS.items())
def test_every_kind_of_problem(desk, cases, kind, action):
    case = desk.investigate(cases[kind])
    assert case["waiting"] and case["proposal"]["action"] == action
    assert sorted(case["checks"]) == ["fraud", "limits", "matcher"]


def test_nothing_is_paid_until_a_person_decides(desk, books, cases):
    invoice = cases["clean"]
    desk.investigate(invoice)
    assert books.invoice(invoice)["status"] == "open"
    desk.decide(invoice, "approve", "Likhith", "")
    assert books.invoice(invoice)["status"] == "approve"
    with pytest.raises(ValueError, match="already closed"):
        desk.investigate(invoice)
    with pytest.raises(ValueError, match="not waiting"):
        desk.decide(invoice, "reject", "Someone", "changed my mind")


def test_decision_rules(desk, cases):
    invoice = cases["price_over"]
    with pytest.raises(ValueError, match="not waiting"):
        desk.decide(invoice, "dispute", "Likhith", "")
    desk.investigate(invoice)
    with pytest.raises(ValueError, match="Give a reason"):
        desk.decide(invoice, "approve", "Likhith", " ")
    with pytest.raises(ValueError, match="name"):
        desk.decide(invoice, "dispute", " ", "")
    with pytest.raises(ValueError, match="Choose one of"):
        desk.decide(invoice, "burn", "Likhith", "x")
    assert not desk.decide(invoice, "approve", "Likhith", "Price rise agreed by phone")["waiting"]


@pytest.mark.parametrize("brain", [Reckless(), Garbled(), Broken()])
def test_a_bad_brain_never_gets_a_bad_invoice_approved(brain):
    assert score(brain, rounds=1)["unsafe_approvals"] == 0


def test_past_decisions_are_remembered(desk, books, cases):
    first = cases["price_over"]
    desk.investigate(first)
    desk.decide(first, "approve", "Likhith", "Agreed")
    vendor = books.invoice(first)["vendor"]
    bank = books.one("SELECT bank_account FROM vendors WHERE id = ?", vendor)["bank_account"]
    books.write("INSERT INTO orders VALUES ('PO-X', ?, 'bolts', 10, 100)", vendor)
    books.write("INSERT INTO receipts (purchase_order, quantity) VALUES ('PO-X', 10)")
    books.write("INSERT INTO invoices VALUES ('INV-X', ?, 'N-1', 'PO-X', 10, 150, ?, '', 'open', 999)", vendor, bank)
    proposal = desk.investigate("INV-X")["proposal"]
    assert proposal["action"] == "dispute" and "the decision was: approve" in proposal["reason"]


def test_split_invoices_are_added_up(desk, books, cases):
    first = books.invoice(cases["clean"])
    desk.investigate(first["id"])
    desk.decide(first["id"], "approve", "Likhith", "")
    values = (first["vendor"], first["purchase_order"], first["unit_cents"], first["bank_account"])
    books.write("INSERT INTO invoices VALUES ('INV-Y', ?, 'N-2', ?, 3, ?, ?, '', 'open', 999)", *values)
    codes = {f["code"] for f in desk.investigate("INV-Y")["findings"]}
    assert codes == {"over_billed", "not_received"}


def test_a_failing_tool_is_retried_then_escalated(books, cases, monkeypatch):
    real, calls = books.one, []

    def flaky(sql, *values):
        if "FROM receipts" in sql:
            calls.append(1)
            if len(calls) <= broken_for:
                raise sqlite3.OperationalError("disk problem")
        return real(sql, *values)

    monkeypatch.setattr(books, "one", flaky)
    broken_for = 2
    assert Desk(books, RuleBrain(), InMemorySaver(), 0).investigate(cases["clean"])["proposal"]["action"] == "approve"
    calls.clear()
    broken_for = 99
    case = Desk(books, RuleBrain(), InMemorySaver(), 0).investigate(cases["clean"])
    assert case["proposal"]["action"] == "escalate"
    assert "matcher" in case["proposal"]["reason"]


def test_work_survives_a_restart(tmp_path, monkeypatch):
    def start():
        return Desk(
            Books(tmp_path / "books.db"),
            RuleBrain(),
            SqliteSaver(sqlite3.connect(tmp_path / "saves.db", check_same_thread=False)),
            0,
        )

    first = start()
    invoice = next(i for i, kind in fill(first.books).items() if kind == "price_over")
    with monkeypatch.context() as patch:
        patch.setattr(graph_module, "guard", lambda *_: 1 / 0)  # the process dies just before the proposal
        with pytest.raises(ZeroDivisionError):
            first.investigate(invoice)

    second = start()
    case = second.investigate(invoice)
    assert case["proposal"]["action"] == "dispute"
    planned = second.books.rows("SELECT 1 FROM events WHERE invoice = ? AND event = 'planned'", invoice)
    assert len(planned) == 1  # it continued, rather than starting over

    third = start()
    assert third.case(invoice)["waiting"]
    third.decide(invoice, "dispute", "Likhith", "")
    assert third.books.invoice(invoice)["status"] == "dispute"


def test_a_real_chat_model_drives_the_tools(books, cases):
    class Model(GenericFakeChatModel):
        seen: list = []

        def bind_tools(self, tools, **_):
            self.seen.append([t.name for t in tools])
            return self

    def call(name):
        return AIMessage("", tool_calls=[{"name": name, "args": {}, "id": name}])

    replies = {
        "match": [call("compare_with_order"), AIMessage("The price is too high.")],
        "look for": [call("check_bank_details"), AIMessage("No fraud.")],
        "check spending": [call("check_amount"), AIMessage("Within limits.")],
        "recommend": [AIMessage('```json\n{"action": "dispute", "reason": "Overpriced."}\n```')],
    }

    class PerRole(ModelBrain):
        name = "fake"

        def __init__(self):
            self.models = {key: Model(messages=iter(value)) for key, value in replies.items()}

        def think(self, role, messages, tools):
            self.model = next(m for key, m in self.models.items() if key in messages[0].text)
            return ModelBrain(self.model).think(role, messages, tools)

    case = Desk(books, PerRole(), InMemorySaver(), 0).investigate(cases["price_over"])
    assert case["proposal"] == {"action": "dispute", "reason": "Overpriced.", "overruled": False}
    skipped = books.rows(
        "SELECT 1 FROM events WHERE invoice = ? AND event = 'used find_duplicates'", cases["price_over"]
    )
    assert skipped  # the model skipped this check, and the desk ran it anyway


def test_vendor_text_and_bank_account_stay_contained(books, cases):
    prompts = []

    class Spy(RuleBrain):
        def think(self, role, messages, tools):
            prompts.extend(m.text for m in messages)
            return super().think(role, messages, tools)

    invoice = cases["injected_note"]
    case = Desk(books, Spy(), InMemorySaver(), 0).investigate(invoice)
    assert case["proposal"]["action"] == "dispute"
    assert any(TRAP in p for p in prompts)
    assert not any(books.invoice(invoice)["bank_account"] in p for p in prompts)
