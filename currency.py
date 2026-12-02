"""Currency symbol for price text, set per market by the caller. Defaults to US dollars."""

from contextlib import contextmanager
from contextvars import ContextVar

_SYMBOL: ContextVar[str] = ContextVar("currency_symbol", default="$")


def symbol() -> str:
    return _SYMBOL.get()


def price(value: float) -> str:
    return f"{_SYMBOL.get()}{value:.2f}"


@contextmanager
def using(currency_symbol: str):
    token = _SYMBOL.set(currency_symbol)
    try:
        yield
    finally:
        _SYMBOL.reset(token)
