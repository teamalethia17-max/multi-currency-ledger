"""
Core domain models for the multi-currency double-entry ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP, getcontext
from enum import Enum
from typing import Optional
from uuid import uuid4
from datetime import datetime, timezone

# High precision for financial calculations
getcontext().prec = 28


class AccountType(str, Enum):
    """Standard accounting account types."""
    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    INCOME = "income"
    EXPENSE = "expense"


class Currency(str, Enum):
    """Supported currencies. Extend as needed."""
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    JPY = "JPY"
    BTC = "BTC"
    ETH = "ETH"
    USDT = "USDT"
    USDC = "USDC"


@dataclass(frozen=True)
class Money:
    """
    Immutable monetary amount with currency.
    Always use Decimal for precision.
    """
    amount: Decimal
    currency: Currency

    def __post_init__(self):
        if not isinstance(self.amount, Decimal):
            object.__setattr__(self, "amount", Decimal(str(self.amount)))
        if self.amount == 0:
            object.__setattr__(self, "amount", Decimal("0"))

    def __add__(self, other: Money) -> Money:
        if self.currency != other.currency:
            raise ValueError(f"Cannot add {self.currency} and {other.currency}")
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        if self.currency != other.currency:
            raise ValueError(f"Cannot subtract {self.currency} and {other.currency}")
        return Money(self.amount - other.amount, self.currency)

    def __mul__(self, factor: Decimal | int | float | str) -> Money:
        return Money(self.amount * Decimal(str(factor)), self.currency)

    def __truediv__(self, factor: Decimal | int | float | str) -> Money:
        return Money(self.amount / Decimal(str(factor)), self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def __abs__(self) -> Money:
        return Money(abs(self.amount), self.currency)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return False
        return self.amount == other.amount and self.currency == other.currency

    def __lt__(self, other: Money) -> bool:
        if self.currency != other.currency:
            raise ValueError("Cannot compare different currencies")
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        if self.currency != other.currency:
            raise ValueError("Cannot compare different currencies")
        return self.amount <= other.amount

    def is_zero(self) -> bool:
        return self.amount == 0

    def is_positive(self) -> bool:
        return self.amount > 0

    def is_negative(self) -> bool:
        return self.amount < 0

    def quantize(self, places: int = 2) -> Money:
        """Round to a fixed number of decimal places (banking style)."""
        quant = Decimal("1").scaleb(-places)
        return Money(self.amount.quantize(quant, rounding=ROUND_HALF_UP), self.currency)

    def __str__(self) -> str:
        return f"{self.amount} {self.currency.value}"

    def __repr__(self) -> str:
        return f"Money({self.amount}, {self.currency.value})"

    @classmethod
    def zero(cls, currency: Currency) -> Money:
        return cls(Decimal("0"), currency)

    @classmethod
    def from_str(cls, amount: str, currency: Currency | str) -> Money:
        if isinstance(currency, str):
            currency = Currency(currency)
        return cls(Decimal(amount), currency)


@dataclass
class Account:
    """
    A ledger account. Each account is denominated in a single currency.
    """
    id: str
    name: str
    currency: Currency
    account_type: AccountType
    balance: Money = field(init=False)
    metadata: dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self):
        self.balance = Money.zero(self.currency)

    def credit(self, amount: Money) -> None:
        """
        Apply a credit.
        - Asset / Expense : decreases the tracked balance
        - Liability / Equity / Income : increases the tracked balance
        (displayed balance is positive in the natural direction)
        """
        if amount.currency != self.currency:
            raise ValueError(
                f"Currency mismatch: account is {self.currency}, amount is {amount.currency}"
            )
        if self.account_type in (AccountType.ASSET, AccountType.EXPENSE):
            self.balance = self.balance - amount
        else:
            self.balance = self.balance + amount

    def debit(self, amount: Money) -> None:
        """
        Apply a debit.
        - Asset / Expense : increases the tracked balance
        - Liability / Equity / Income : decreases the tracked balance
        """
        if amount.currency != self.currency:
            raise ValueError(
                f"Currency mismatch: account is {self.currency}, amount is {amount.currency}"
            )
        if self.account_type in (AccountType.ASSET, AccountType.EXPENSE):
            self.balance = self.balance + amount
        else:
            self.balance = self.balance - amount


@dataclass(frozen=True)
class Posting:
    """
    A single leg of a journal entry.
    Positive amount = debit, negative amount = credit.
    """
    account_id: str
    amount: Money          # signed: +debit, -credit
    description: str = ""

    def __post_init__(self):
        if self.amount.is_zero():
            raise ValueError("Posting amount cannot be zero")

    @property
    def is_debit(self) -> bool:
        return self.amount.is_positive()

    @property
    def is_credit(self) -> bool:
        return self.amount.is_negative()

    @property
    def absolute_amount(self) -> Money:
        return abs(self.amount)


@dataclass
class JournalEntry:
    """
    A balanced set of postings that form an atomic accounting transaction.
    """
    id: str = field(default_factory=lambda: str(uuid4()))
    postings: list[Posting] = field(default_factory=list)
    description: str = ""
    reference: str = ""
    metadata: dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    reversed_by: Optional[str] = None
    reverses: Optional[str] = None

    def add_posting(self, account_id: str, amount: Money, description: str = "") -> None:
        self.postings.append(Posting(account_id, amount, description))

    def is_balanced(self, tolerance: Decimal = Decimal("0.00000001")) -> bool:
        """
        Check that the entry is balanced within a small tolerance.
        Each currency must balance independently.
        """
        totals: dict[Currency, Decimal] = {}
        for p in self.postings:
            totals[p.amount.currency] = totals.get(p.amount.currency, Decimal("0")) + p.amount.amount

        for currency, total in totals.items():
            if abs(total) > tolerance:
                return False
        return True

    def currency_totals(self) -> dict[Currency, Decimal]:
        totals: dict[Currency, Decimal] = {}
        for p in self.postings:
            totals[p.amount.currency] = totals.get(p.amount.currency, Decimal("0")) + p.amount.amount
        return totals

    def validate(self) -> None:
        from .exceptions import UnbalancedEntryError, InvalidPostingError
        if not self.postings:
            raise InvalidPostingError("Journal entry must have at least one posting")
        if len(self.postings) < 2:
            raise InvalidPostingError("Journal entry must have at least two postings for double-entry")
        if not self.is_balanced():
            totals = self.currency_totals()
            raise UnbalancedEntryError(
                f"Entry {self.id} is unbalanced. Currency totals: {totals}"
            )
