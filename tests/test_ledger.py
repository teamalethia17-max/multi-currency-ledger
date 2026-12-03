"""Unit tests for the multi-currency double-entry ledger."""

import pytest
from decimal import Decimal

from ledger import (
    Ledger,
    AccountType,
    Currency,
    Money,
    JournalEntry,
    FeeRule,
    FeeRouter,
    FeeType,
    UnbalancedEntryError,
    InsufficientFundsError,
    CurrencyMismatchError,
    AccountNotFoundError,
)


@pytest.fixture
def ledger():
    return Ledger(name="test", allow_overdraft=False)


@pytest.fixture
def funded_ledger(ledger):
    # User wallets as liabilities (payment platform style)
    ledger.create_account("cash", "Cash / Alice Wallet", Currency.USD, AccountType.LIABILITY)
    ledger.create_account("equity", "Owner Equity", Currency.USD, AccountType.EQUITY)
    ledger.create_account("revenue", "Revenue", Currency.USD, AccountType.INCOME)
    ledger.create_account("fees", "Fee Income", Currency.USD, AccountType.INCOME)

    # Seed via equity -> cash
    ledger.allow_overdraft = True
    entry = JournalEntry(description="Initial capital")
    entry.add_posting("equity", Money.from_str("10000", Currency.USD))   # debit equity
    entry.add_posting("cash", Money.from_str("-10000", Currency.USD))    # credit liability
    ledger.post(entry)
    ledger.allow_overdraft = False
    return ledger


def test_create_account(ledger):
    acc = ledger.create_account("a1", "Test", Currency.USD, AccountType.LIABILITY)
    assert acc.id == "a1"
    assert acc.balance == Money.zero(Currency.USD)
    assert ledger.get_account("a1") is acc


def test_duplicate_account_raises(ledger):
    ledger.create_account("a1", "Test", Currency.USD, AccountType.LIABILITY)
    with pytest.raises(Exception):
        ledger.create_account("a1", "Dup", Currency.USD, AccountType.LIABILITY)


def test_simple_transfer(funded_ledger):
    funded_ledger.create_account("bob", "Bob", Currency.USD, AccountType.LIABILITY)
    entry = funded_ledger.transfer(
        "cash", "bob", Money.from_str("250", Currency.USD), apply_fees=False
    )
    assert funded_ledger.balance("cash") == Money.from_str("9750", Currency.USD)
    assert funded_ledger.balance("bob") == Money.from_str("250", Currency.USD)
    assert entry.is_balanced()


def test_unbalanced_entry_rejected(funded_ledger):
    entry = JournalEntry(description="bad")
    entry.add_posting("cash", Money.from_str("100", Currency.USD))
    entry.add_posting("revenue", Money.from_str("-50", Currency.USD))  # unbalanced
    with pytest.raises(UnbalancedEntryError):
        funded_ledger.post(entry)


def test_insufficient_funds(funded_ledger):
    funded_ledger.create_account("bob", "Bob", Currency.USD, AccountType.LIABILITY)
    with pytest.raises(InsufficientFundsError):
        funded_ledger.transfer(
            "cash", "bob", Money.from_str("20000", Currency.USD), apply_fees=False
        )


def test_currency_mismatch(funded_ledger):
    funded_ledger.create_account("eur_cash", "EUR Cash", Currency.EUR, AccountType.LIABILITY)
    with pytest.raises(CurrencyMismatchError):
        funded_ledger.transfer(
            "cash", "eur_cash", Money.from_str("100", Currency.USD), apply_fees=False
        )


def test_fee_routing(funded_ledger):
    router = FeeRouter()
    router.add_rule(
        FeeRule(
            name="platform",
            fee_type=FeeType.PERCENTAGE,
            rate=Decimal("0.01"),  # 1%
            destination_account_id="fees",
        )
    )
    funded_ledger.fee_router = router
    funded_ledger.create_account("bob", "Bob", Currency.USD, AccountType.LIABILITY)

    entry = funded_ledger.transfer(
        "cash", "bob", Money.from_str("1000", Currency.USD), apply_fees=True
    )

    # Principal 1000 + 1% fee 10 debited from cash
    assert funded_ledger.balance("cash") == Money.from_str("8990", Currency.USD)
    assert funded_ledger.balance("bob") == Money.from_str("1000", Currency.USD)
    assert funded_ledger.balance("fees") == Money.from_str("10", Currency.USD)
    assert entry.is_balanced()
    assert len(entry.postings) == 4  # 2 principal + 2 fee


def test_fixed_fee(funded_ledger):
    router = FeeRouter()
    router.add_rule(
        FeeRule(
            name="network",
            fee_type=FeeType.FIXED,
            fixed_amount=Decimal("0.30"),
            currency=Currency.USD,
            destination_account_id="fees",
        )
    )
    funded_ledger.fee_router = router
    funded_ledger.create_account("bob", "Bob", Currency.USD, AccountType.LIABILITY)

    funded_ledger.transfer(
        "cash", "bob", Money.from_str("100", Currency.USD), apply_fees=True
    )
    assert funded_ledger.balance("fees") == Money.from_str("0.30", Currency.USD)


def test_money_arithmetic():
    a = Money.from_str("10.50", Currency.USD)
    b = Money.from_str("2.25", Currency.USD)
    assert a + b == Money.from_str("12.75", Currency.USD)
    assert a - b == Money.from_str("8.25", Currency.USD)
    assert a * Decimal("2") == Money.from_str("21.00", Currency.USD)


def test_trial_balance(funded_ledger):
    tb = funded_ledger.trial_balance()
    assert "cash" in tb
    assert tb["cash"] == Money.from_str("10000", Currency.USD)
