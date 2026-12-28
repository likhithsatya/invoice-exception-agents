"""What the agents can do. Each tool reads the books and returns findings that code worked out, not a model."""

from langchain_core.tools import BaseTool, tool

from desk.books import Books
from desk.policy import ESCALATE_ABOVE_CENTS, PRICE_TOLERANCE, Finding


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def billed_before(books: Books, invoice: dict) -> int:
    """Units already paid for on the same order, so splitting an invoice doesn't hide over-billing."""
    sql = """SELECT COALESCE(SUM(quantity), 0) AS n FROM invoices
             WHERE purchase_order = ? AND status = 'approve' AND id <> ?"""
    return books.one(sql, invoice["purchase_order"], invoice["id"])["n"]


def build_tools(books: Books, invoice_id: str) -> dict[str, list[BaseTool]]:
    """Tools are bound to one invoice, so an agent can't be talked into looking at or changing another."""

    @tool
    def compare_with_order() -> list[dict]:
        """Compare the invoice's vendor, price and quantity with its purchase order."""
        invoice = books.invoice(invoice_id)
        order = books.one("SELECT * FROM orders WHERE id = ?", invoice["purchase_order"])
        if not order:
            return [Finding("unknown_order", f"Purchase order {invoice['purchase_order']} does not exist.").dict()]
        found = []
        if order["vendor"] != invoice["vendor"]:
            found.append(Finding("vendor_mismatch", f"Order {order['id']} belongs to a different vendor."))
        if invoice["unit_cents"] > order["unit_cents"] * (1 + PRICE_TOLERANCE):
            billed, agreed = money(invoice["unit_cents"]), money(order["unit_cents"])
            found.append(Finding("price_over", f"Billed {billed} each. The order says {agreed}."))
        earlier = billed_before(books, invoice)
        if invoice["quantity"] + earlier > order["quantity"]:
            text = f"Billed {invoice['quantity'] + earlier} in total. The order was for {order['quantity']}."
            found.append(Finding("over_billed", text))
        return [f.dict() for f in found]

    @tool
    def compare_with_receipts() -> list[dict]:
        """Check that the warehouse received the goods this invoice bills for."""
        invoice = books.invoice(invoice_id)
        order = invoice["purchase_order"]
        received = books.one("SELECT COALESCE(SUM(quantity), 0) AS n FROM receipts WHERE purchase_order = ?", order)[
            "n"
        ]
        billed = invoice["quantity"] + billed_before(books, invoice)
        if received >= billed:
            return []
        return [Finding("not_received", f"Billed for {billed} so far. The warehouse has received {received}.").dict()]

    @tool
    def find_duplicates() -> list[dict]:
        """Look for an earlier invoice from this vendor with the same number, or the same order, quantity and price."""
        me = books.invoice(invoice_id)
        twins = books.rows(
            """SELECT id, vendor_number FROM invoices WHERE vendor = ? AND received < ? AND status <> 'reject'
               AND (vendor_number = ? OR (purchase_order = ? AND quantity = ? AND unit_cents = ?))""",
            me["vendor"], me["received"], me["vendor_number"], me["purchase_order"], me["quantity"], me["unit_cents"],
        )  # fmt: skip
        return [
            Finding("duplicate", f"Matches earlier invoice {t['id']} ({t['vendor_number']}).").dict() for t in twins
        ]

    @tool
    def check_bank_details() -> list[dict]:
        """Compare the bank account on the invoice with the one on file for the vendor."""
        invoice = books.invoice(invoice_id)
        on_file = books.one("SELECT bank_account FROM vendors WHERE id = ?", invoice["vendor"])["bank_account"]
        if invoice["bank_account"] == on_file:
            return []
        text = f"The account ends in {invoice['bank_account'][-4:]}. The one on file ends in {on_file[-4:]}."
        return [Finding("bank_changed", text).dict()]

    @tool
    def check_amount() -> list[dict]:
        """Check whether the total needs the finance manager."""
        invoice = books.invoice(invoice_id)
        total = invoice["quantity"] * invoice["unit_cents"]
        if total <= ESCALATE_ABOVE_CENTS:
            return []
        return [
            Finding("large_amount", f"The total is {money(total)}. The limit is {money(ESCALATE_ABOVE_CENTS)}.").dict()
        ]

    return {
        "matcher": [compare_with_order, compare_with_receipts],
        "fraud": [find_duplicates, check_bank_details],
        "limits": [check_amount],
    }
