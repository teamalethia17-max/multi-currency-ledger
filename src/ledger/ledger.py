"""
Core double-entry ledger engine.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional
from datetime import datetime, timezone
from collections import defaultdict

from .models import (
    Account,
    AccountType,
    Currency,
    Money,
    Posting,
    JournalEntry,
)
from .fees import FeeRouter, FeeRule
from .exceptions import (
    AccountNotFoundError,
    InsufficientFundsError,
    UnbalancedEntryError,
    CurrencyMismatchError,
    LedgerError,
)


class Ledger:
    """
    Multi-currency double-entry ledger.

    Features:
    - Strict double-entry (every entry must balance per currency)
    - Multi-currency accounts (each account has a single native currency)
    - Optional fee routing via FeeRouter
    - Full audit trail of journal entries
    - Balance queries and trial balance
    - Soft protection against overdrafts (can be disabled)
    """

    def __init__(
        self,
        name: str = "default",
        allow_overdraft: bool = False,
        fee_router: Optional[FeeRouter] = None,
    ):
        self.name = name
        self.allow_overdraft = allow_overdraft
        self.fee_router = fee_router or FeeRouter()
        self._accounts: dict[str, Account] = {}
        self._entries: list[JournalEntry] = []
        self._entry_index: dict[str, JournalEntry] = {}
        self.created_at = datetime.now(timezone.utc)

    # ------------------------------------------------------------------
    # Account management
    # ------------------------------------------------------------------

    def create_account(
        self,
        account_id: str,
        name: str,
        currency: Currency | str,
        account_type: AccountType | str,
        metadata: Optional[dict] = None,
    ) -> Account:
        if account_id in self._accounts:
            raise LedgerError(f"Account '{account_id}' already exists")

        if isinstance(currency, str):
            currency = Currency(currency)
        if isinstance(account_type, str):
            account_type = AccountType(account_type)

        account = Account(
            id=account_id,
            name=name,
            currency=currency,
            account_type=account_type,
            metadata=metadata or {},
        )
        self._accounts[account_id] = account
        return account

    def get_account(self, account_id: str) -> Account:
        try:
            return self._accounts[account_id]
        except KeyError:
            raise AccountNotFoundError(f"Account '{account_id}' not found")

    def list_accounts(self, currency: Optional[Currency] = None) -> list[Account]:
        accounts = list(self._accounts.values())
        if currency:
            accounts = [a for a in accounts if a.currency == currency]
        return sorted(accounts, key=lambda a: a.id)

    # ------------------------------------------------------------------
    # Posting / Journal entry
    # ------------------------------------------------------------------

    def post(self, entry: JournalEntry, check_balance: bool = True) -> JournalEntry:
        """
        Validate and commit a journal entry to the ledger.
        """
        entry.validate()  # raises UnbalancedEntryError / InvalidPostingError

        # Pre-flight: verify accounts exist and currencies match
        for posting in entry.postings:
            account = self.get_account(posting.account_id)
            if account.currency != posting.amount.currency:
                raise CurrencyMismatchError(
                    f"Account '{account.id}' is {account.currency}, "
                    f"but posting is {posting.amount.currency}"
                )

        # Optional overdraft / insufficient-balance protection
        if not self.allow_overdraft:
            for posting in entry.postings:
                account = self.get_account(posting.account_id)
                if account.account_type == AccountType.ASSET and posting.is_debit:
                    projected = account.balance + posting.absolute_amount
                elif account.account_type == AccountType.LIABILITY and posting.is_debit:
                    # Debiting a liability decreases it — prevent going negative
                    projected = account.balance - posting.absolute_amount
                    if projected.is_negative():
                        raise InsufficientFundsError(
                            f"Account '{account.id}' has insufficient funds. "
                            f"Balance: {account.balance}, required: {posting.absolute_amount}"
                        )

        # Apply the postings
        for posting in entry.postings:
            account = self.get_account(posting.account_id)
            if posting.is_debit:
                account.debit(posting.absolute_amount)
            else:
                account.credit(posting.absolute_amount)

        self._entries.append(entry)
        self._entry_index[entry.id] = entry
        return entry

    def transfer(
        self,
        from_account_id: str,
        to_account_id: str,
        amount: Money,
        description: str = "",
        reference: str = "",
        apply_fees: bool = True,
        metadata: Optional[dict] = None,
    ) -> JournalEntry:
        """
        Convenience method for a simple two-legged transfer with optional fee routing.
        """
        from_acc = self.get_account(from_account_id)
        to_acc = self.get_account(to_account_id)

        if from_acc.currency != amount.currency:
            raise CurrencyMismatchError(
                f"Source account currency {from_acc.currency} != amount {amount.currency}"
            )
        if to_acc.currency != amount.currency:
            raise CurrencyMismatchError(
                f"Destination account currency {to_acc.currency} != amount {amount.currency}"
            )

        entry = JournalEntry(
            description=description or f"Transfer {amount} from {from_account_id} to {to_account_id}",
            reference=reference,
            metadata=metadata or {},
        )

        # Principal legs
        # Convention: debit the source, credit the destination.
        # When accounts are Liabilities (typical for user wallets in a payment platform)
        # this decreases the source liability and increases the destination liability.
        entry.add_posting(from_account_id, amount, "Principal debit")          # debit source
        entry.add_posting(to_account_id, -amount, "Principal credit")          # credit dest

        # Fee routing
        if apply_fees and self.fee_router.rules:
            fee_postings = self.fee_router.apply(
                entry=entry,
                base_amount=amount,
                primary_debit_account_id=from_account_id,
                primary_credit_account_id=to_account_id,
            )
            entry.postings.extend(fee_postings)

        return self.post(entry)

    def deposit(
        self,
        account_id: str,
        amount: Money,
        funding_account_id: str = "external:funding",
        description: str = "",
        apply_fees: bool = True,
    ) -> JournalEntry:
        """
        Deposit funds into an account. Creates the funding account if needed
        (as a liability or equity source).
        """
        if funding_account_id not in self._accounts:
            self.create_account(
                funding_account_id,
                "External Funding Source",
                amount.currency,
                AccountType.LIABILITY,
            )

        return self.transfer(
            from_account_id=funding_account_id,
            to_account_id=account_id,
            amount=amount,
            description=description or f"Deposit {amount}",
            apply_fees=apply_fees,
        )

    def withdraw(
        self,
        account_id: str,
        amount: Money,
        destination_account_id: str = "external:withdrawal",
        description: str = "",
        apply_fees: bool = True,
    ) -> JournalEntry:
        if destination_account_id not in self._accounts:
            self.create_account(
                destination_account_id,
                "External Withdrawal Destination",
                amount.currency,
                AccountType.LIABILITY,
            )

        return self.transfer(
            from_account_id=account_id,
            to_account_id=destination_account_id,
            amount=amount,
            description=description or f"Withdrawal {amount}",
            apply_fees=apply_fees,
        )

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def balance(self, account_id: str) -> Money:
        return self.get_account(account_id).balance

    def trial_balance(self) -> dict[str, Money]:
        """Return current balance of every account."""
        return {aid: acc.balance for aid, acc in self._accounts.items()}

    def get_entry(self, entry_id: str) -> JournalEntry:
        try:
            return self._entry_index[entry_id]
        except KeyError:
            raise LedgerError(f"Journal entry '{entry_id}' not found")

    def list_entries(
        self,
        account_id: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[JournalEntry]:
        entries = self._entries
        if account_id:
            entries = [
                e for e in entries
                if any(p.account_id == account_id for p in e.postings)
            ]
        if limit:
            entries = entries[-limit:]
        return entries

    def account_statement(self, account_id: str) -> list[dict]:
        """Return a simple statement of all postings affecting an account."""
        self.get_account(account_id)  # validate exists
        rows = []
        running = Money.zero(self.get_account(account_id).currency)

        account = self.get_account(account_id)
        for entry in self._entries:
            for p in entry.postings:
                if p.account_id == account_id:
                    # Mirror the Account.debit / Account.credit logic
                    if account.account_type in (AccountType.ASSET, AccountType.EXPENSE):
                        if p.is_debit:
                            running = running + p.absolute_amount
                        else:
                            running = running - p.absolute_amount
                    else:
                        if p.is_debit:
                            running = running - p.absolute_amount
                        else:
                            running = running + p.absolute_amount
                    rows.append({
                        "entry_id": entry.id,
                        "timestamp": entry.created_at.isoformat(),
                        "description": p.description or entry.description,
                        "debit": str(p.absolute_amount) if p.is_debit else "",
                        "credit": str(p.absolute_amount) if p.is_credit else "",
                        "balance": str(running),
                        "reference": entry.reference,
                    })
        return rows

    # ------------------------------------------------------------------
    # FX helper (simple explicit conversion entry)
    # ------------------------------------------------------------------

    def exchange(
        self,
        from_account_id: str,
        to_account_id: str,
        from_amount: Money,
        to_amount: Money,
        description: str = "",
        reference: str = "",
    ) -> JournalEntry:
        """
        Explicit currency exchange.
        Debits the source account (from_amount) and credits the destination (to_amount).
        The two legs are in different currencies; callers needing strict multi-currency
        balancing should also post against an FX clearing / gain-loss account.
        """
        from_acc = self.get_account(from_account_id)
        to_acc = self.get_account(to_account_id)

        if from_acc.currency != from_amount.currency:
            raise CurrencyMismatchError("Source amount currency mismatch")
        if to_acc.currency != to_amount.currency:
            raise CurrencyMismatchError("Destination amount currency mismatch")

        entry = JournalEntry(
            description=description or f"FX {from_amount} → {to_amount}",
            reference=reference,
        )
        entry.add_posting(from_account_id, from_amount, "FX sell")
        entry.add_posting(to_account_id, -to_amount, "FX buy")

        for posting in entry.postings:
            account = self.get_account(posting.account_id)
            if account.currency != posting.amount.currency:
                raise CurrencyMismatchError(
                    f"Account '{account.id}' is {account.currency}, "
                    f"but posting is {posting.amount.currency}"
                )
            if not self.allow_overdraft and posting.is_debit:
                if account.account_type == AccountType.LIABILITY:
                    projected = account.balance - posting.absolute_amount
                    if projected.is_negative():
                        raise InsufficientFundsError(
                            f"Account '{account.id}' insufficient for FX"
                        )

        for posting in entry.postings:
            account = self.get_account(posting.account_id)
            if posting.is_debit:
                account.debit(posting.absolute_amount)
            else:
                account.credit(posting.absolute_amount)

        self._entries.append(entry)
        self._entry_index[entry.id] = entry
        return entry

    def __repr__(self) -> str:
        return (
            f"<Ledger name={self.name!r} accounts={len(self._accounts)} "
            f"entries={len(self._entries)}>"
        )
