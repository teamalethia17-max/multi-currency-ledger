# Multi-Currency Double-Entry Ledger & Fee Routing Simulator

A clean, precise **double-entry accounting engine** written in Python that supports multiple currencies and flexible, rule-based fee routing.

Ideal for fintech prototypes, payment platforms, wallet systems, marketplace settlements, or anyone who needs an auditable multi-currency ledger with automatic fee collection.

## Features

- **Strict double-entry** – every journal entry must balance *per currency*
- **Multi-currency** – each account is denominated in a single currency (USD, EUR, GBP, JPY, BTC, ETH, USDT, USDC…)
- **Fee routing engine**
  - Percentage, fixed, or hybrid fees
  - Min / max clamps
  - Conditional application (e.g. only on large transfers or specific currencies)
  - Priority ordering
  - Fees become additional balanced legs in the same journal entry
- **High-precision money** using Python `Decimal` (28-digit context)
- **Overdraft protection** (optional)
- **Full audit trail** – every journal entry is retained
- **Account statements** and trial balance
- **Rich CLI simulator** for interactive demos
- Zero external dependencies for the core engine (only `rich` for the pretty simulator)

## Quick Start

```bash
# Clone
git clone https://github.com/teamalethia17-max/multi-currency-ledger.git
cd multi-currency-ledger

# Install (editable + dev tools)
pip install -e ".[dev]"

# Run the interactive simulator
ledger-sim
# or
python -m ledger.simulator

# Run tests
pytest -v
```

## Core Concepts

### Money
Immutable value object with amount + currency:

```python
from ledger import Money, Currency
from decimal import Decimal

price = Money(Decimal("19.99"), Currency.USD)
fee   = price * Decimal("0.029") + Money.from_str("0.30", "USD")
```

### Accounts
Every account has a single native currency and a standard type (asset, liability, equity, income, expense).

```python
ledger.create_account(
    "user:alice:usd",
    "Alice USD Wallet",
    Currency.USD,
    AccountType.LIABILITY,  # typical for payment-platform user wallets
)
```

### Journal Entries & Postings
A journal entry is a set of postings that **must balance per currency**.

Convention used: **positive amount = Debit**, **negative amount = Credit**.

```python
entry = JournalEntry(description="Payment for invoice #42")
entry.add_posting("user:alice:usd", Money.from_str("150.00", "USD"))   # debit Alice
entry.add_posting("user:bob:usd",   Money.from_str("-150.00", "USD"))  # credit Bob
ledger.post(entry)
```

### Transfers with automatic fee routing

```python
from ledger import FeeRouter, FeeRule, FeeType
from decimal import Decimal

router = FeeRouter()
router.add_rule(FeeRule(
    name="platform_fee",
    fee_type=FeeType.PERCENTAGE,
    rate=Decimal("0.012"),          # 1.2 %
    destination_account_id="fees:platform:usd",
    condition=lambda e, amt: amt.currency == Currency.USD,
))
router.add_rule(FeeRule(
    name="network_fee",
    fee_type=FeeType.FIXED,
    fixed_amount=Decimal("0.25"),
    currency=Currency.USD,
    destination_account_id="fees:network:usd",
    condition=lambda e, amt: amt.currency == Currency.USD,
))

ledger = Ledger(fee_router=router)

# This single call produces a balanced multi-leg entry:
entry = ledger.transfer(
    from_account_id="user:alice:usd",
    to_account_id="user:bob:usd",
    amount=Money.from_str("1000", "USD"),
    description="Payment",
    apply_fees=True,
)
```

## Fee Rule Examples

| Rule | Type | Description |
|------|------|-------------|
| Platform fee | Percentage | 1.5 % of principal → platform revenue account |
| Network / rail fee | Fixed | $0.30 flat on every USD transfer |
| Hybrid | Percentage + Fixed | Stripe-style 2.9 % + $0.30 |
| Large transfer surcharge | Conditional % | Extra 0.3 % when amount > $10 000 |
| Currency-specific | Condition | Only apply a fee when currency == EUR |

## Project Layout

```
multi-currency-ledger/
├── src/ledger/
│   ├── __init__.py
│   ├── models.py        # Money, Account, Posting, JournalEntry
│   ├── ledger.py        # Core Ledger engine
│   ├── fees.py          # FeeRule + FeeRouter
│   ├── exceptions.py
│   └── simulator.py     # Rich CLI demo
├── tests/
│   └── test_ledger.py
├── pyproject.toml
└── README.md
```

## Design Decisions

1. **Per-currency balancing** – Cross-currency FX is explicit.
2. **Fees are first-class postings** – They live in the same journal entry as the principal, keeping the audit trail atomic.
3. **Immutable Money** – Prevents accidental mutation of amounts.
4. **Decimal everywhere** – No floating-point money.
5. **Liability wallets** – User balances are modeled as liabilities of the platform (standard for payment systems).
6. **Minimal dependencies** – Core engine has zero runtime deps beyond the standard library.

## License

MIT

---

Built as a clean reference implementation of multi-currency double-entry accounting with production-grade fee routing.
