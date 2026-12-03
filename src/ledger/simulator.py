"""
Interactive fee-routing and multi-currency ledger simulator.

Run with:
    python -m ledger.simulator
"""

from __future__ import annotations

from decimal import Decimal
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box

from .models import AccountType, Currency, Money
from .ledger import Ledger
from .fees import FeeRule, FeeRouter, FeeType


console = Console()


def build_demo_ledger() -> Ledger:
    """Create a realistic multi-currency ledger with fee rules."""
    router = FeeRouter()

    # Platform fee: 1.2% on USD transfers
    router.add_rule(
        FeeRule(
            name="platform_fee_usd",
            fee_type=FeeType.PERCENTAGE,
            rate=Decimal("0.012"),
            destination_account_id="fees:platform:usd",
            priority=10,
            condition=lambda entry, amount: amount.currency == Currency.USD,
        )
    )

    # Platform fee: 1.2% on EUR transfers
    router.add_rule(
        FeeRule(
            name="platform_fee_eur",
            fee_type=FeeType.PERCENTAGE,
            rate=Decimal("0.012"),
            destination_account_id="fees:platform:eur",
            priority=10,
            condition=lambda entry, amount: amount.currency == Currency.EUR,
        )
    )

    # Network / rail fee: fixed $0.25 USD (only applies to USD)
    router.add_rule(
        FeeRule(
            name="network_fee_usd",
            fee_type=FeeType.FIXED,
            fixed_amount=Decimal("0.25"),
            currency=Currency.USD,
            destination_account_id="fees:network:usd",
            priority=20,
            condition=lambda entry, amount: amount.currency == Currency.USD,
        )
    )

    # Premium fee for large USD transfers (> $10_000): extra 0.3%
    router.add_rule(
        FeeRule(
            name="large_transfer_surcharge",
            fee_type=FeeType.PERCENTAGE,
            rate=Decimal("0.003"),
            destination_account_id="fees:platform:usd",
            priority=30,
            condition=lambda entry, amount: (
                amount.currency == Currency.USD and amount.amount > Decimal("10000")
            ),
        )
    )

    ledger = Ledger(name="Demo Multi-Currency Ledger", fee_router=router, allow_overdraft=True)

    # System / fee accounts (per currency)
    ledger.create_account("fees:platform:usd", "Platform Fee Revenue USD", Currency.USD, AccountType.INCOME)
    ledger.create_account("fees:platform:eur", "Platform Fee Revenue EUR", Currency.EUR, AccountType.INCOME)
    ledger.create_account("fees:network:usd", "Network Fee Revenue USD", Currency.USD, AccountType.INCOME)
    ledger.create_account("external:funding", "External Funding", Currency.USD, AccountType.LIABILITY)
    ledger.create_account("external:funding:eur", "External Funding EUR", Currency.EUR, AccountType.LIABILITY)
    ledger.create_account("external:funding:btc", "External Funding BTC", Currency.BTC, AccountType.LIABILITY)

    # User wallets (liability model — standard for payment platforms)
    ledger.create_account("user:alice:usd", "Alice USD Wallet", Currency.USD, AccountType.LIABILITY)
    ledger.create_account("user:alice:eur", "Alice EUR Wallet", Currency.EUR, AccountType.LIABILITY)
    ledger.create_account("user:bob:usd", "Bob USD Wallet", Currency.USD, AccountType.LIABILITY)
    ledger.create_account("user:carol:btc", "Carol BTC Wallet", Currency.BTC, AccountType.LIABILITY)
    ledger.create_account("user:dave:usd", "Dave USD Wallet", Currency.USD, AccountType.LIABILITY)

    return ledger


def print_balances(ledger: Ledger) -> None:
    table = Table(title="Account Balances", box=box.ROUNDED)
    table.add_column("Account ID", style="cyan")
    table.add_column("Name")
    table.add_column("Type")
    table.add_column("Currency")
    table.add_column("Balance", justify="right", style="green")

    for acc in ledger.list_accounts():
        table.add_row(
            acc.id,
            acc.name,
            acc.account_type.value,
            acc.currency.value,
            str(acc.balance.amount),
        )
    console.print(table)


def print_entry(entry) -> None:
    table = Table(title=f"Journal Entry {entry.id[:8]}…", box=box.SIMPLE)
    table.add_column("Account")
    table.add_column("Debit", justify="right", style="red")
    table.add_column("Credit", justify="right", style="green")
    table.add_column("Description")

    for p in entry.postings:
        debit = str(p.absolute_amount) if p.is_debit else ""
        credit = str(p.absolute_amount) if p.is_credit else ""
        table.add_row(p.account_id, debit, credit, p.description)

    console.print(Panel(table, title=entry.description, subtitle=entry.reference or ""))


def run_simulation() -> None:
    console.print(Panel.fit(
        "[bold]Multi-Currency Double-Entry Ledger & Fee Routing Simulator[/bold]\n"
        "Demonstrates balanced multi-leg entries with automatic fee routing.",
        border_style="blue",
    ))

    ledger = build_demo_ledger()

    # 1. Fund Alice
    console.rule("[bold]1. Deposit $5,000 to Alice")
    entry = ledger.deposit(
        "user:alice:usd",
        Money.from_str("5000", Currency.USD),
        funding_account_id="external:funding",
        description="Initial funding for Alice",
        apply_fees=False,
    )
    print_entry(entry)

    # 2. Fund Bob
    console.rule("[bold]2. Deposit $2,000 to Bob")
    entry = ledger.deposit(
        "user:bob:usd",
        Money.from_str("2000", Currency.USD),
        funding_account_id="external:funding",
        apply_fees=False,
    )
    print_entry(entry)

    # 3. Alice → Bob transfer (fees apply)
    console.rule("[bold]3. Alice sends $1,250 to Bob (fees applied)")
    entry = ledger.transfer(
        from_account_id="user:alice:usd",
        to_account_id="user:bob:usd",
        amount=Money.from_str("1250", Currency.USD),
        description="Payment for services",
        reference="INV-1001",
        apply_fees=True,
    )
    print_entry(entry)

    # Preview fees for a large transfer
    console.rule("[bold]4. Fee preview for a $15,000 transfer")
    preview = ledger.fee_router.preview_fees(Money.from_str("15000", Currency.USD))
    for name, fee in preview:
        console.print(f"  • {name}: [yellow]{fee}[/yellow]")

    # 5. Large transfer (triggers surcharge)
    console.rule("[bold]5. Alice sends $12,000 to Dave (large transfer surcharge)")
    ledger.deposit(
        "user:alice:usd",
        Money.from_str("10000", Currency.USD),
        funding_account_id="external:funding",
        apply_fees=False,
    )
    entry = ledger.transfer(
        from_account_id="user:alice:usd",
        to_account_id="user:dave:usd",
        amount=Money.from_str("12000", Currency.USD),
        description="Large settlement",
        reference="SETTLE-42",
        apply_fees=True,
    )
    print_entry(entry)

    # 6. EUR funding and transfer (no USD network fee)
    console.rule("[bold]6. Multi-currency: Fund Alice EUR and transfer")
    ledger.deposit(
        "user:alice:eur",
        Money.from_str("3000", Currency.EUR),
        funding_account_id="external:funding:eur",
        apply_fees=False,
    )
    ledger.create_account("user:bob:eur", "Bob EUR Wallet", Currency.EUR, AccountType.LIABILITY)
    entry = ledger.transfer(
        from_account_id="user:alice:eur",
        to_account_id="user:bob:eur",
        amount=Money.from_str("800", Currency.EUR),
        description="EUR payment",
        apply_fees=True,
    )
    print_entry(entry)

    # Final balances
    console.rule("[bold]Final Trial Balance")
    print_balances(ledger)

    # Show Alice's statement
    console.rule("[bold]Alice USD Statement")
    stmt = ledger.account_statement("user:alice:usd")
    table = Table(box=box.SIMPLE)
    table.add_column("Time")
    table.add_column("Description")
    table.add_column("Debit", justify="right")
    table.add_column("Credit", justify="right")
    table.add_column("Balance", justify="right")
    for row in stmt:
        table.add_row(
            row["timestamp"][:19],
            row["description"][:40],
            row["debit"],
            row["credit"],
            row["balance"],
        )
    console.print(table)

    console.print("\n[bold green]Simulation complete.[/bold green] "
                  "All entries are double-entry balanced per currency.")


if __name__ == "__main__":
    run_simulation()
