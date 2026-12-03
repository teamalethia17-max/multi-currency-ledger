"""
Multi-Currency Double-Entry Ledger with Fee Routing
====================================================

A precise, production-oriented double-entry accounting engine that supports
multiple currencies and flexible fee routing rules.
"""

from .models import Account, AccountType, Currency, Money, Posting, JournalEntry
from .ledger import Ledger
from .fees import FeeRule, FeeRouter, FeeType
from .exceptions import (
    LedgerError,
    InsufficientFundsError,
    UnbalancedEntryError,
    CurrencyMismatchError,
    AccountNotFoundError,
)

__version__ = "0.1.0"
__all__ = [
    "Account",
    "AccountType",
    "Currency",
    "Money",
    "Posting",
    "JournalEntry",
    "Ledger",
    "FeeRule",
    "FeeRouter",
    "FeeType",
    "LedgerError",
    "InsufficientFundsError",
    "UnbalancedEntryError",
    "CurrencyMismatchError",
    "AccountNotFoundError",
]
