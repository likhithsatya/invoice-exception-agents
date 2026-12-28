import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite import SqliteSaver
from pydantic import BaseModel, Field

from desk.books import Books
from desk.brains import Brain, from_env
from desk.graph import Desk
from desk.policy import ACTIONS
from desk.samples import fill

STATIC = Path(__file__).parent / "static"


class Decision(BaseModel):
    action: str = Field(examples=["dispute"])
    person: str = Field(min_length=1, max_length=80)
    reason: str = Field("", max_length=500)


def check_key(x_api_key: Annotated[str, Header()] = "") -> None:
    expected = os.getenv("DESK_API_KEY", "")
    if expected and not secrets.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, "Send the right key in the X-API-Key header.")


def create_app(folder: Path | None = None, brain: Brain | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        data = folder or Path(os.getenv("DESK_DATA", "data"))
        books = Books(data / "books.db")
        if not books.rows("SELECT 1 FROM invoices LIMIT 1"):
            fill(books)
        connection = sqlite3.connect(data / "checkpoints.db", check_same_thread=False)
        app.state.brain = brain or from_env()
        app.state.desk = Desk(books, app.state.brain, SqliteSaver(connection))
        yield
        connection.close()

    app = FastAPI(title="Invoice Exception Desk", version="1.0.0", lifespan=lifespan)
    secured = [Depends(check_key)]

    @app.exception_handler(KeyError)
    async def missing(_request: Request, error: KeyError):
        return _problem(404, str(error.args[0]))

    @app.exception_handler(ValueError)
    async def refused(_request: Request, error: ValueError):
        return _problem(409, str(error))

    @app.get("/health")
    def health(request: Request) -> dict:
        return {"status": "ok", "brain": request.app.state.brain.name, "actions": ACTIONS}

    @app.get("/invoices", dependencies=secured)
    def invoices(request: Request) -> list[dict]:
        return request.app.state.desk.books.rows(
            """SELECT i.id, v.name AS vendor, i.purchase_order, i.quantity * i.unit_cents AS total_cents, i.status,
               d.person FROM invoices i JOIN vendors v ON v.id = i.vendor LEFT JOIN decisions d ON d.invoice = i.id
               ORDER BY i.received"""
        )

    @app.get("/invoices/{invoice}", dependencies=secured)
    def detail(request: Request, invoice: str) -> dict:
        desk = request.app.state.desk
        record = desk.books.invoice(invoice)
        record["bank_account"] = "ends " + record["bank_account"][-4:]
        sql = "SELECT agent, event, detail, ms, at FROM events WHERE invoice = ? ORDER BY id"
        decision = desk.books.one("SELECT * FROM decisions WHERE invoice = ?", invoice)
        return {
            "invoice": record,
            "case": desk.case(invoice),
            "events": desk.books.rows(sql, invoice),
            "decision": decision,
        }

    @app.post("/invoices/{invoice}/investigate", dependencies=secured)
    def investigate(request: Request, invoice: str) -> dict:
        return request.app.state.desk.investigate(invoice)

    @app.post("/invoices/{invoice}/decision", dependencies=secured)
    def decide(request: Request, invoice: str, body: Decision) -> dict:
        return request.app.state.desk.decide(invoice, body.action, body.person, body.reason)

    @app.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def _problem(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status)


app = create_app()
