import pytest
from langgraph.checkpoint.memory import InMemorySaver

from desk.books import Books
from desk.brains import RuleBrain
from desk.graph import Desk
from desk.samples import fill


@pytest.fixture
def books():
    return Books(":memory:")


@pytest.fixture
def cases(books):
    """Maps each kind of problem to its invoice."""
    return {kind: invoice for invoice, kind in fill(books).items()}


@pytest.fixture
def desk(books, cases):
    return Desk(books, RuleBrain(), InMemorySaver(), retry_wait=0)
