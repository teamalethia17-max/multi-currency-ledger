"""
Fee routing engine.

Supports percentage and fixed fees, with flexible destination accounts
and optional minimum/maximum fee clamps. Fees are expressed as additional
postings that keep the overall journal entry balanced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable, Optional
from enum import Enum

from .models import Money, Currency, Posting, JournalEntry, Account
from .exceptions import FeeRoutingError


class FeeType(str, Enum):
    PERCENTAGE = "percentage"
    FIXED = "fixed"
    HYBRID = "hybrid"  # percentage + fixed


@dataclass
class FeeRule:
    """
    A rule that describes how a fee should be calculated and routed.

    Examples:
        - 1.5% platform fee on every transfer, paid by the sender
        - Fixed $0.30 network fee
        - 0.5% + $0.10 processing fee, min $0.50, max $25
    """
    name: str
    fee_type: FeeType
    rate: Decimal = Decimal("0")          # for percentage (e.g. 0.015 = 1.5%)
    fixed_amount: Decimal = Decimal("0")  # for fixed fees
    currency: Currency = Currency.USD     # currency of the fixed component
    min_fee: Optional[Decimal] = None
    max_fee: Optional[Decimal] = None

    # Where the fee goes (credit this account)
    destination_account_id: str = ""

    # Who pays the fee (debit this account). If None, the fee is deducted
    # from the principal amount of the primary debit.
    payer_account_id: Optional[str] = None

    # Optional predicate: only apply this rule when the condition returns True
    condition: Optional[Callable[[JournalEntry, Money], bool]] = None

    # Priority (lower number = applied first)
    priority: int = 100

    metadata: dict = field(default_factory=dict)

    def calculate(self, base_amount: Money) -> Money:
        """Calculate the fee amount for a given base amount."""
        if base_amount.currency != self.currency and self.fee_type != FeeType.PERCENTAGE:
            if self.fee_type == FeeType.FIXED:
                raise FeeRoutingError(
                    f"Fixed fee currency {self.currency} does not match base {base_amount.currency}"
                )

        fee_amount = Decimal("0")

        if self.fee_type in (FeeType.PERCENTAGE, FeeType.HYBRID):
            fee_amount += base_amount.amount * self.rate

        if self.fee_type in (FeeType.FIXED, FeeType.HYBRID):
            if base_amount.currency != self.currency:
                raise FeeRoutingError(
                    f"Cannot apply fixed fee of {self.currency} to {base_amount.currency} base"
                )
            fee_amount += self.fixed_amount

        # Apply clamps
        if self.min_fee is not None and fee_amount < self.min_fee:
            fee_amount = self.min_fee
        if self.max_fee is not None and fee_amount > self.max_fee:
            fee_amount = self.max_fee

        return Money(fee_amount, base_amount.currency)

    def should_apply(self, entry: JournalEntry, base_amount: Money) -> bool:
        if self.condition is None:
            return True
        return self.condition(entry, base_amount)


@dataclass
class FeeRouter:
    """
    Collects fee rules and applies them to journal entries, producing
    additional balanced postings for the fees.
    """
    rules: list[FeeRule] = field(default_factory=list)

    def add_rule(self, rule: FeeRule) -> None:
        self.rules.append(rule)
        self.rules.sort(key=lambda r: r.priority)

    def remove_rule(self, name: str) -> None:
        self.rules = [r for r in self.rules if r.name != name]

    def apply(
        self,
        entry: JournalEntry,
        base_amount: Money,
        primary_debit_account_id: str,
        primary_credit_account_id: str,
    ) -> list[Posting]:
        """
        Calculate all applicable fees and return the list of additional
        postings that should be added to the journal entry.

        The returned postings are already balanced among themselves
        (fee payer debit + fee destination credit).
        """
        fee_postings: list[Posting] = []

        for rule in self.rules:
            if not rule.should_apply(entry, base_amount):
                continue

            if not rule.destination_account_id:
                raise FeeRoutingError(f"Fee rule '{rule.name}' has no destination account")

            fee = rule.calculate(base_amount)
            if fee.is_zero():
                continue

            # Who pays?
            payer_id = rule.payer_account_id or primary_debit_account_id

            # Debit the payer (they lose the fee)
            fee_postings.append(
                Posting(
                    account_id=payer_id,
                    amount=fee,  # positive = debit
                    description=f"Fee: {rule.name}",
                )
            )
            # Credit the fee destination
            fee_postings.append(
                Posting(
                    account_id=rule.destination_account_id,
                    amount=-fee,  # negative = credit
                    description=f"Fee received: {rule.name}",
                )
            )

        return fee_postings

    def preview_fees(self, base_amount: Money, entry: Optional[JournalEntry] = None) -> list[tuple[str, Money]]:
        """Return a list of (rule_name, fee_amount) for inspection."""
        dummy = entry or JournalEntry(description="preview")
        results = []
        for rule in self.rules:
            if rule.should_apply(dummy, base_amount):
                fee = rule.calculate(base_amount)
                if not fee.is_zero():
                    results.append((rule.name, fee))
        return results
