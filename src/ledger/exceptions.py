"""Custom exceptions for the ledger system."""


class LedgerError(Exception):
    """Base exception for all ledger-related errors."""
    pass


class AccountNotFoundError(LedgerError):
    """Raised when an account does not exist."""
    pass


class InsufficientFundsError(LedgerError):
    """Raised when an account has insufficient balance for a debit."""
    pass


class UnbalancedEntryError(LedgerError):
    """Raised when a journal entry does not balance (debits != credits)."""
    pass


class CurrencyMismatchError(LedgerError):
    """Raised when currencies are incompatible in an operation."""
    pass


class InvalidPostingError(LedgerError):
    """Raised when a posting is invalid (e.g., zero amount)."""
    pass


class FeeRoutingError(LedgerError):
    """Raised when fee routing fails."""
    pass
