"""Experiment 4 repo: ledger (an accounting ledger service). Invoices and credit notes share copy-pasted methods."""
from edit_types import Repo, Task

LEDGER_MONEY = r'''"""Money and date helpers shared by the ledger.

Amounts are ``Decimal`` values rounded half-up to whole cents. Dates travel through the ledger as ISO
strings (``YYYY-MM-DD``); the helpers here are the only place they are turned into ``datetime.date``.
"""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def to_decimal(value):
    """Exact Decimal for an int, str or Decimal. Floats go through repr so 0.1 stays 0.1."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        value = repr(value)
    try:
        return Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        raise ValueError(f"not a number: {value!r}") from None


def to_amount(value):
    """Round to cents, half-up, the way invoices are rounded."""
    return to_decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_amount(amount):
    """1234.5 -> '1,234.50'. Negative amounts go in parentheses, as accountants write them."""
    amount = to_amount(amount)
    text = f"{abs(amount):,.2f}"
    return f"({text})" if amount < 0 else text


def parse_date(text):
    """Validate an ISO date string and return it normalised."""
    try:
        return date.fromisoformat(text).isoformat()
    except (TypeError, ValueError):
        raise ValueError(f"not an ISO date: {text!r}") from None


def add_days(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def days_between(start, end):
    """Whole days from start to end; negative when end is earlier."""
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def month_bounds(name):
    """'2026-02' -> ('2026-02-01', '2026-02-28')."""
    try:
        year, month = (int(part) for part in name.split("-"))
        first = date(year, month, 1)
    except ValueError:
        raise ValueError(f"not a period name (YYYY-MM): {name!r}") from None
    following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return first.isoformat(), (following - timedelta(days=1)).isoformat()
'''

LEDGER_CORE = r'''"""Double-entry ledger: chart of accounts, journal entries, sales documents, periods and reports.

Amounts are ``Decimal`` values rounded to cents (see ``ledger.money``). Dates are ISO strings
(``YYYY-MM-DD``); they sort correctly as text, so period and report filters compare them directly.
"""
from ledger.money import ZERO, add_days, fmt_amount, month_bounds, parse_date, to_amount, to_decimal

ACCOUNT_TYPES = ("asset", "liability", "equity", "income", "expense")
DEBIT_NORMAL = ("asset", "expense")

# Control accounts the sales documents and period close post to. They must exist in the chart.
RECEIVABLES = "1200"
SALES_TAX = "2200"
RETAINED_EARNINGS = "3200"
SALES_RETURNS = "4900"

MAX_TAX_RATE = to_decimal("0.25")
DEFAULT_TERMS_DAYS = 30


class LedgerError(Exception):
    """Base class for every error the ledger raises."""


class ValidationError(LedgerError):
    """A document or entry failed validation and was not posted."""


class UnbalancedEntryError(ValidationError):
    """The debits and credits of a journal entry differ."""


class PeriodClosedError(LedgerError):
    """The date falls in an accounting period that has been closed."""


# ---------------------------------------------------------------------------------------------------------
# Accounts and journal entries


class Account:
    """One account in the chart. ``code`` is the key everything else refers to."""

    def __init__(self, code, name, account_type, parent=None):
        if account_type not in ACCOUNT_TYPES:
            raise LedgerError(f"unknown account type {account_type!r} for {code}")
        if not (code.isdigit() and len(code) == 4):
            raise LedgerError(f"account code must be four digits, got {code!r}")
        self.code = code
        self.name = name
        self.type = account_type
        self.parent = parent
        self.active = True

    @property
    def debit_normal(self):
        return self.type in DEBIT_NORMAL

    def signed(self, debit, credit):
        """Movement on this account's normal side: positive means the balance grows."""
        return debit - credit if self.debit_normal else credit - debit

    def __repr__(self):
        return f"Account({self.code} {self.name!r}, {self.type})"


class JournalLine:
    """One side of a journal entry. Exactly one of debit and credit is non-zero."""

    def __init__(self, account, debit=ZERO, credit=ZERO, memo=""):
        self.account = account
        self.debit = to_amount(debit)
        self.credit = to_amount(credit)
        self.memo = memo


class JournalEntry:
    """A dated set of lines whose debits equal its credits.

    Entries are built in memory and enter the books through ``Ledger.post_entry``, which sets
    ``posted``. A posted entry is never edited; mistakes are corrected with a reversal.
    """

    def __init__(self, entry_id, date, memo=""):
        self.id = entry_id
        self.date = parse_date(date)
        self.memo = memo
        self.lines = []
        self.posted = False
        self.reversal_of = None
        self.reversed_by = None

    def add_line(self, account, debit=ZERO, credit=ZERO, memo=""):
        if self.posted:
            raise LedgerError(f"entry #{self.id} is posted and can't change")
        line = JournalLine(account, debit, credit, memo)
        if line.debit < 0 or line.credit < 0:
            raise ValidationError(f"entry #{self.id}: amounts must not be negative")
        if line.debit and line.credit:
            raise ValidationError(f"entry #{self.id}: a line is either a debit or a credit")
        if not line.debit and not line.credit:
            raise ValidationError(f"entry #{self.id}: line for {account} has no amount")
        self.lines.append(line)
        return line

    def total_debits(self):
        return sum((line.debit for line in self.lines), ZERO)

    def total_credits(self):
        return sum((line.credit for line in self.lines), ZERO)

    def is_balanced(self):
        return self.total_debits() == self.total_credits()

    def touches(self, code):
        return any(line.account == code for line in self.lines)

    def __repr__(self):
        return f"JournalEntry(#{self.id} {self.date} {self.memo!r}, {len(self.lines)} lines)"


class Period:
    """A calendar month such as ``2026-01``. A closed period accepts no new entries."""

    def __init__(self, name):
        self.name = name
        self.start, self.end = month_bounds(name)
        self.closed = False
        self.closing_entry_ids = []  # the closing entry, plus any reversals from reopening

    def contains(self, day):
        return self.start <= day <= self.end


# ---------------------------------------------------------------------------------------------------------
# Sales documents


class DocumentLine:
    """A line on an invoice or a credit note."""

    def __init__(self, description, quantity, unit_price, account, tax_rate=ZERO):
        self.description = description
        self.quantity = to_decimal(quantity)
        self.unit_price = to_amount(unit_price)
        self.account = account
        self.tax_rate = to_decimal(tax_rate)

    def net(self):
        return to_amount(self.quantity * self.unit_price)

    def tax(self):
        return to_amount(self.net() * self.tax_rate)


class Invoice:
    """A sales invoice. Posting it debits receivables and credits income and sales tax."""

    def __init__(self, number, customer, date, terms_days=DEFAULT_TERMS_DAYS):
        self.number = number
        self.customer = customer
        self.date = parse_date(date)
        self.due_date = add_days(self.date, terms_days)
        self.lines = []
        self.status = "draft"
        self.entry_id = None
        self.void_reason = ""

    def add_line(self, description, quantity, unit_price, account, tax_rate=ZERO):
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}; lines can only be added to a draft")
        line = DocumentLine(description, quantity, unit_price, account, tax_rate)
        self.lines.append(line)
        return line

    def subtotal(self):
        return sum((line.net() for line in self.lines), ZERO)

    def tax_total(self):
        return sum((line.tax() for line in self.lines), ZERO)

    def total(self):
        return self.subtotal() + self.tax_total()

    def income_by_account(self):
        """Net amount per income account, in account-code order."""
        totals = {}
        for line in self.lines:
            totals[line.account] = totals.get(line.account, ZERO) + line.net()
        return dict(sorted(totals.items()))

    def describe(self):
        """One-line summary for the audit log and the customer portal."""
        return f"Invoice {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"

    def validate(self, ledger):
        """Check the document against the ledger before posting. Raises ValidationError."""
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}, not draft")
        if not self.lines:
            raise ValidationError(f"{self.number} has no lines")
        if not self.customer:
            raise ValidationError(f"{self.number} has no customer")
        for i, line in enumerate(self.lines, 1):
            if line.quantity <= 0:
                raise ValidationError(f"{self.number} line {i}: quantity must be positive")
            if line.unit_price < 0:
                raise ValidationError(f"{self.number} line {i}: unit price must not be negative")
            if not ZERO <= line.tax_rate <= MAX_TAX_RATE:
                raise ValidationError(f"{self.number} line {i}: tax rate {line.tax_rate} is out of range")
            account = ledger.get_account(line.account)
            if account.type != "income":
                raise ValidationError(f"{self.number} line {i}: {account.code} is not an income account")
            if not account.active:
                raise ValidationError(f"{self.number} line {i}: account {account.code} is inactive")
        ledger.require_open(self.date)
        return True

    def void(self, ledger, on, reason):
        """Cancel a posted document by reversing its journal entry on date ``on``."""
        if self.status != "posted":
            raise ValidationError(f"{self.number} is {self.status}; only posted documents can be voided")
        if not reason.strip():
            raise ValidationError(f"{self.number}: give a reason for the void")
        reversal = ledger.reverse_entry(self.entry_id, on, f"Void {self.number}: {reason}")
        self.status = "void"
        self.void_reason = reason
        ledger.audit.append(("void", self.number, reversal.id))
        return reversal

    def post(self, ledger):
        """Validate the invoice, then post it: debit receivables, credit income and sales tax."""
        self.validate(ledger)
        entry = JournalEntry(ledger.next_entry_id(), self.date, f"Invoice {self.number}")
        entry.add_line(RECEIVABLES, debit=self.total(), memo=self.customer)
        for account, amount in self.income_by_account().items():
            if amount:
                entry.add_line(account, credit=amount)
        if self.tax_total():
            entry.add_line(SALES_TAX, credit=self.tax_total())
        ledger.post_entry(entry)
        self.entry_id = entry.id
        self.status = "posted"
        ledger.audit.append(("post_invoice", self.number, entry.id))
        return entry


class CreditNote:
    """A credit note, optionally applied to an invoice. Posting it reverses income and tax."""

    def __init__(self, number, customer, date, invoice_number=None):
        self.number = number
        self.customer = customer
        self.date = parse_date(date)
        self.invoice_number = invoice_number
        self.lines = []
        self.status = "draft"
        self.entry_id = None
        self.void_reason = ""

    def add_line(self, description, quantity, unit_price, account, tax_rate=ZERO):
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}; lines can only be added to a draft")
        line = DocumentLine(description, quantity, unit_price, account, tax_rate)
        self.lines.append(line)
        return line

    def subtotal(self):
        return sum((line.net() for line in self.lines), ZERO)

    def tax_total(self):
        return sum((line.tax() for line in self.lines), ZERO)

    def total(self):
        return self.subtotal() + self.tax_total()

    def income_by_account(self):
        """Net amount per income account, in account-code order."""
        totals = {}
        for line in self.lines:
            totals[line.account] = totals.get(line.account, ZERO) + line.net()
        return dict(sorted(totals.items()))

    def describe(self):
        """One-line summary for the audit log and the customer portal."""
        return f"Credit note {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"

    def validate(self, ledger):
        """Check the document against the ledger before posting. Raises ValidationError."""
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}, not draft")
        if not self.lines:
            raise ValidationError(f"{self.number} has no lines")
        if not self.customer:
            raise ValidationError(f"{self.number} has no customer")
        for i, line in enumerate(self.lines, 1):
            if line.quantity <= 0:
                raise ValidationError(f"{self.number} line {i}: quantity must be positive")
            if line.unit_price < 0:
                raise ValidationError(f"{self.number} line {i}: unit price must not be negative")
            if not ZERO <= line.tax_rate <= MAX_TAX_RATE:
                raise ValidationError(f"{self.number} line {i}: tax rate {line.tax_rate} is out of range")
            account = ledger.get_account(line.account)
            if account.type != "income":
                raise ValidationError(f"{self.number} line {i}: {account.code} is not an income account")
            if not account.active:
                raise ValidationError(f"{self.number} line {i}: account {account.code} is inactive")
        ledger.require_open(self.date)
        return True

    def void(self, ledger, on, reason):
        """Cancel a posted document by reversing its journal entry on date ``on``."""
        if self.status != "posted":
            raise ValidationError(f"{self.number} is {self.status}; only posted documents can be voided")
        if not reason.strip():
            raise ValidationError(f"{self.number}: give a reason for the void")
        reversal = ledger.reverse_entry(self.entry_id, on, f"Void {self.number}: {reason}")
        self.status = "void"
        self.void_reason = reason
        ledger.audit.append(("void", self.number, reversal.id))
        return reversal

    def post(self, ledger):
        """Validate the credit note, then post it: debit income and sales tax, credit receivables."""
        self.validate(ledger)
        if self.invoice_number is not None and self.total() > ledger.outstanding(self.invoice_number):
            raise ValidationError(f"{self.number} is more than is outstanding on {self.invoice_number}")
        entry = JournalEntry(ledger.next_entry_id(), self.date, f"Credit note {self.number}")
        entry.add_line(RECEIVABLES, credit=self.total(), memo=self.customer)
        for account, amount in self.income_by_account().items():
            if amount:
                entry.add_line(account, debit=amount)
        if self.tax_total():
            entry.add_line(SALES_TAX, debit=self.tax_total())
        ledger.post_entry(entry)
        self.entry_id = entry.id
        self.status = "posted"
        ledger.audit.append(("post_credit_note", self.number, entry.id))
        return entry


# ---------------------------------------------------------------------------------------------------------
# The books


class Ledger:
    """The books: chart of accounts, posted entries, periods and sales documents."""

    def __init__(self, company=""):
        self.company = company
        self.accounts = {}
        self.entries = []
        self.periods = {}
        self.invoices = {}
        self.credit_notes = {}
        self.audit = []
        self._next_id = 1

    # -- chart of accounts

    def add_account(self, code, name, account_type, parent=None):
        if code in self.accounts:
            raise LedgerError(f"account {code} already exists")
        if parent is not None and parent not in self.accounts:
            raise LedgerError(f"parent account {parent} does not exist")
        account = Account(code, name, account_type, parent)
        self.accounts[code] = account
        return account

    def get_account(self, code):
        try:
            return self.accounts[code]
        except KeyError:
            raise LedgerError(f"unknown account {code}") from None

    def accounts_of_type(self, account_type):
        return [self.accounts[code] for code in sorted(self.accounts) if self.accounts[code].type == account_type]

    def deactivate_account(self, code):
        account = self.get_account(code)
        if not account.active:
            raise LedgerError(f"account {code} is already inactive")
        account.active = False
        self.audit.append(("deactivate", code))

    def activate_account(self, code):
        account = self.get_account(code)
        if account.active:
            raise LedgerError(f"account {code} is already active")
        account.active = True
        self.audit.append(("activate", code))

    # -- periods

    def open_period(self, name):
        if name in self.periods:
            raise LedgerError(f"period {name} already exists")
        self.periods[name] = Period(name)
        return self.periods[name]

    def get_period(self, name):
        try:
            return self.periods[name]
        except KeyError:
            raise LedgerError(f"unknown period {name}") from None

    def period_for(self, day):
        for period in self.periods.values():
            if period.contains(day):
                return period
        return None

    def require_open(self, day):
        period = self.period_for(day)
        if period is None:
            raise LedgerError(f"no period has been opened for {day}")
        if period.closed:
            raise PeriodClosedError(f"period {period.name} is closed; {day} can't take new entries")

    def closing_entry_ids(self):
        return {entry_id for period in self.periods.values() for entry_id in period.closing_entry_ids}

    # -- journal entries

    def next_entry_id(self):
        entry_id = self._next_id
        self._next_id += 1
        return entry_id

    def get_entry(self, entry_id):
        for entry in self.entries:
            if entry.id == entry_id:
                return entry
        raise LedgerError(f"unknown entry #{entry_id}")

    def post_entry(self, entry, allow_inactive=False):
        """Validate a journal entry and add it to the books.

        ``allow_inactive`` lets reversals and closing entries touch accounts that were deactivated
        after the original posting. Ordinary entries may not post to inactive accounts.
        """
        if entry.posted:
            raise LedgerError(f"entry #{entry.id} is already posted")
        if len(entry.lines) < 2:
            raise ValidationError(f"entry #{entry.id} needs at least two lines")
        if not entry.is_balanced():
            raise UnbalancedEntryError(
                f"entry #{entry.id} is unbalanced: debits {fmt_amount(entry.total_debits())}, "
                f"credits {fmt_amount(entry.total_credits())}")
        for line in entry.lines:
            account = self.get_account(line.account)
            if not account.active and not allow_inactive:
                raise ValidationError(f"entry #{entry.id}: account {account.code} is inactive")
        self.require_open(entry.date)
        entry.posted = True
        self.entries.append(entry)
        return entry

    def reverse_entry(self, entry_id, on, memo=""):
        """Post the mirror image of an entry on date ``on`` and link the two."""
        original = self.get_entry(entry_id)
        if original.reversed_by is not None:
            raise LedgerError(f"entry #{entry_id} was already reversed by #{original.reversed_by}")
        if original.reversal_of is not None:
            raise LedgerError(f"entry #{entry_id} is itself a reversal")
        reversal = JournalEntry(self.next_entry_id(), on, memo or f"Reversal of #{entry_id}")
        for line in original.lines:
            reversal.add_line(line.account, debit=line.credit, credit=line.debit, memo=line.memo)
        reversal.reversal_of = entry_id
        self.post_entry(reversal, allow_inactive=True)
        original.reversed_by = reversal.id
        return reversal

    # -- balances

    def balance(self, code, start=None, end=None, skip_closing=False):
        """Balance of one account on its normal side, over entries dated start..end (both inclusive)."""
        account = self.get_account(code)
        skipped = self.closing_entry_ids() if skip_closing else set()
        total = ZERO
        for entry in self.entries:
            if start is not None and entry.date < start:
                continue
            if end is not None and entry.date > end:
                continue
            if entry.id in skipped:
                continue
            for line in entry.lines:
                if line.account == code:
                    total += account.signed(line.debit, line.credit)
        return total

    def debit_turnover(self, code, start, end):
        """Sum of the debits posted to ``code`` between start and end, both inclusive."""
        self.get_account(code)
        return sum((line.debit for entry in self.entries if start <= entry.date <= end
                    for line in entry.lines if line.account == code), ZERO)

    def credit_turnover(self, code, start, end):
        """Sum of the credits posted to ``code`` between start and end, both inclusive."""
        self.get_account(code)
        return sum((line.credit for entry in self.entries if start <= entry.date <= end
                    for line in entry.lines if line.account == code), ZERO)

    def trial_balance(self, as_of=None):
        """(code, debit, credit) for every account; each balance sits on the side it falls."""
        rows = []
        for code in sorted(self.accounts):
            net = ZERO
            for entry in self.entries:
                if as_of is not None and entry.date > as_of:
                    continue
                for line in entry.lines:
                    if line.account == code:
                        net += line.debit - line.credit
            rows.append((code, net if net > 0 else ZERO, -net if net < 0 else ZERO))
        return rows

    # -- sales documents

    def add_invoice(self, invoice):
        if invoice.number in self.invoices:
            raise LedgerError(f"invoice {invoice.number} already exists")
        self.invoices[invoice.number] = invoice
        return invoice

    def add_credit_note(self, note):
        if note.number in self.credit_notes:
            raise LedgerError(f"credit note {note.number} already exists")
        if note.invoice_number is not None:
            invoice = self.get_invoice(note.invoice_number)
            if invoice.customer != note.customer:
                raise LedgerError(f"{note.number} is for {note.customer}, but {invoice.number} is for {invoice.customer}")
            if invoice.status != "posted":
                raise LedgerError(f"{note.number} can't be applied to {invoice.status} invoice {invoice.number}")
        self.credit_notes[note.number] = note
        return note

    def get_invoice(self, number):
        try:
            return self.invoices[number]
        except KeyError:
            raise LedgerError(f"unknown invoice {number}") from None

    def get_credit_note(self, number):
        try:
            return self.credit_notes[number]
        except KeyError:
            raise LedgerError(f"unknown credit note {number}") from None

    def applied_credit(self, invoice_number):
        """Total of the posted credit notes applied to an invoice."""
        return sum((note.total() for note in self.credit_notes.values()
                    if note.invoice_number == invoice_number and note.status == "posted"), ZERO)

    def outstanding(self, invoice_number):
        invoice = self.get_invoice(invoice_number)
        if invoice.status != "posted":
            return ZERO
        return invoice.total() - self.applied_credit(invoice_number)

    def customer_balance(self, customer):
        owed = sum((inv.total() for inv in self.invoices.values()
                    if inv.customer == customer and inv.status == "posted"), ZERO)
        credited = sum((note.total() for note in self.credit_notes.values()
                        if note.customer == customer and note.status == "posted"), ZERO)
        return owed - credited

    # -- period close

    def close_period(self, name):
        """Close a month: move its income and expense balances into retained earnings.

        Posts one closing entry dated the last day of the period, then marks the period closed.
        Earlier periods must be closed first so retained earnings build up in order.
        """
        period = self.get_period(name)
        if period.closed:
            raise PeriodClosedError(f"period {name} is already closed")
        for other in self.periods.values():
            if other.start < period.start and not other.closed:
                raise LedgerError(f"close {other.name} before {name}")
        drafts = sorted(inv.number for inv in self.invoices.values()
                        if inv.status == "draft" and period.contains(inv.date))
        if drafts:
            raise LedgerError(f"period {name} still has draft invoices: {', '.join(drafts)}")
        entry = JournalEntry(self.next_entry_id(), period.end, f"Close {name}")
        net = ZERO
        for account in self.accounts_of_type("income") + self.accounts_of_type("expense"):
            amount = self.balance(account.code, period.start, period.end)
            if not amount:
                continue
            # Zero the account by posting its balance to the side opposite its normal one.
            if account.debit_normal == (amount > 0):
                entry.add_line(account.code, credit=abs(amount), memo="period close")
            else:
                entry.add_line(account.code, debit=abs(amount), memo="period close")
            net += amount if account.type == "income" else -amount
        if net > 0:
            entry.add_line(RETAINED_EARNINGS, credit=net, memo="net income")
        elif net < 0:
            entry.add_line(RETAINED_EARNINGS, debit=-net, memo="net loss")
        if entry.lines:
            self.post_entry(entry, allow_inactive=True)
            period.closing_entry_ids.append(entry.id)
        period.closed = True
        self.audit.append(("close_period", name))
        return entry if entry.lines else None

    def reopen_period(self, name):
        """Reopen the latest closed period and reverse its closing entry."""
        period = self.get_period(name)
        if not period.closed:
            raise LedgerError(f"period {name} is not closed")
        for other in self.periods.values():
            if other.start > period.start and other.closed:
                raise LedgerError(f"reopen {other.name} before {name}")
        period.closed = False
        if period.closing_entry_ids:
            reversal = self.reverse_entry(period.closing_entry_ids[0], period.end, f"Reopen {name}")
            period.closing_entry_ids.append(reversal.id)
        self.audit.append(("reopen_period", name))


def standard_ledger(company=""):
    """A ledger with the default small-business chart of accounts."""
    books = Ledger(company)
    for code, name, account_type in (
        ("1000", "Cash", "asset"),
        ("1200", "Accounts receivable", "asset"),
        ("1500", "Equipment", "asset"),
        ("2000", "Accounts payable", "liability"),
        ("2200", "Sales tax payable", "liability"),
        ("3000", "Owner capital", "equity"),
        ("3200", "Retained earnings", "equity"),
        ("4000", "Product sales", "income"),
        ("4100", "Service income", "income"),
        ("4900", "Sales returns", "income"),
        ("5000", "Cost of goods sold", "expense"),
        ("6000", "Rent", "expense"),
        ("6100", "Wages", "expense"),
    ):
        books.add_account(code, name, account_type)
    return books


# ---------------------------------------------------------------------------------------------------------
# Reports


class ReportBuilder:
    """Plain-text reports over a ledger. Every method returns one string."""

    WIDTH = 60

    def __init__(self, ledger, show_zero=False):
        self.ledger = ledger
        self.show_zero = show_zero

    def _title(self, text):
        heading = f"{self.ledger.company} — {text}" if self.ledger.company else text
        return [heading, "=" * len(heading)]

    def _row(self, code, name, amount):
        label = f"{code}  {name}"
        return f"{label:<{self.WIDTH - 14}}{fmt_amount(amount):>14}"

    def _total(self, label, amount):
        return f"{label:<{self.WIDTH - 14}}{fmt_amount(amount):>14}"

    def trial_balance(self, as_of=None):
        lines = self._title(f"Trial balance as of {as_of}" if as_of else "Trial balance")
        lines.append(f"{'Account':<{self.WIDTH - 28}}{'Debit':>14}{'Credit':>14}")
        total_debit = total_credit = ZERO
        for code, debit, credit in self.ledger.trial_balance(as_of):
            if not (debit or credit) and not self.show_zero:
                continue
            label = f"{code}  {self.ledger.get_account(code).name}"
            lines.append(f"{label:<{self.WIDTH - 28}}{fmt_amount(debit):>14}{fmt_amount(credit):>14}")
            total_debit += debit
            total_credit += credit
        lines.append("-" * self.WIDTH)
        lines.append(f"{'Total':<{self.WIDTH - 28}}{fmt_amount(total_debit):>14}{fmt_amount(total_credit):>14}")
        return "\n".join(lines)

    def income_statement(self, start, end):
        """Income and expenses for start..end. Closing entries are ignored, so closed months still show."""
        lines = self._title(f"Income statement {start} to {end}")
        lines.append("Income")
        total_income = ZERO
        for account in self.ledger.accounts_of_type("income"):
            amount = self.ledger.balance(account.code, start, end, skip_closing=True)
            if amount or self.show_zero:
                lines.append(self._row(account.code, account.name, amount))
            total_income += amount
        lines.append(self._total("Total income", total_income))
        lines.append("Expenses")
        total_expenses = ZERO
        for account in self.ledger.accounts_of_type("expense"):
            amount = self.ledger.balance(account.code, start, end, skip_closing=True)
            if amount or self.show_zero:
                lines.append(self._row(account.code, account.name, amount))
            total_expenses += amount
        lines.append(self._total("Total expenses", total_expenses))
        lines.append("-" * self.WIDTH)
        lines.append(self._total("Net income", total_income - total_expenses))
        return "\n".join(lines)

    def balance_sheet(self, as_of):
        """Assets against liabilities and equity. Unclosed profit shows as current earnings."""
        lines = self._title(f"Balance sheet as of {as_of}")
        totals = {}
        for account_type, heading in (("asset", "Assets"), ("liability", "Liabilities"), ("equity", "Equity")):
            lines.append(heading)
            total = ZERO
            for account in self.ledger.accounts_of_type(account_type):
                amount = self.ledger.balance(account.code, end=as_of)
                if amount or self.show_zero:
                    lines.append(self._row(account.code, account.name, amount))
                total += amount
            if account_type == "equity":
                earnings = sum((self.ledger.balance(a.code, end=as_of) for a in self.ledger.accounts_of_type("income")), ZERO)
                earnings -= sum((self.ledger.balance(a.code, end=as_of) for a in self.ledger.accounts_of_type("expense")), ZERO)
                if earnings or self.show_zero:
                    lines.append(self._total("Current earnings", earnings))
                total += earnings
            lines.append(self._total(f"Total {heading.lower()}", total))
            totals[account_type] = total
        lines.append("-" * self.WIDTH)
        lines.append(self._total("Liabilities and equity", totals["liability"] + totals["equity"]))
        return "\n".join(lines)

    def journal(self, start=None, end=None):
        """Every posted entry dated start..end with its lines, in posting order."""
        lines = self._title("Journal")
        selected = []
        for entry in self.ledger.entries:
            if start is not None and entry.date < start:
                continue
            if end is not None and entry.date > end:
                continue
            selected.append(entry)
        for entry in selected:
            lines.append(f"{entry.date}  #{entry.id:<4} {entry.memo}")
            for line in entry.lines:
                debit = fmt_amount(line.debit) if line.debit else ""
                credit = fmt_amount(line.credit) if line.credit else ""
                lines.append(f"    {line.account}  {debit:>14}{credit:>14}  {line.memo}".rstrip())
        lines.append(f"{len(selected)} entries")
        return "\n".join(lines)

    def account_statement(self, code, start=None, end=None):
        """Movements on one account dated start..end, with a running balance on its normal side."""
        account = self.ledger.get_account(code)
        lines = self._title(f"Account {code} {account.name}")
        selected = []
        for entry in self.ledger.entries:
            if start is not None and entry.date < start:
                continue
            if end is not None and entry.date > end:
                continue
            selected.append(entry)
        running = self.ledger.balance(code, end=add_days(start, -1)) if start is not None else ZERO
        lines.append(self._total("Opening balance", running))
        for entry in selected:
            for line in entry.lines:
                if line.account != code:
                    continue
                running += account.signed(line.debit, line.credit)
                lines.append(f"{entry.date}  #{entry.id:<4} {entry.memo[:24]:<24}{fmt_amount(running):>14}")
        lines.append(self._total("Closing balance", running))
        return "\n".join(lines)

    def customer_statement(self, customer):
        """Posted invoices and credit notes for one customer, oldest first, with a running balance."""
        rows = []
        for invoice in self.ledger.invoices.values():
            if invoice.customer == customer and invoice.status == "posted":
                rows.append((invoice.date, invoice.number, invoice.total(), ""))
        for note in self.ledger.credit_notes.values():
            if note.customer == customer and note.status == "posted":
                rows.append((note.date, note.number, -note.total(), f"against {note.invoice_number}" if note.invoice_number else ""))
        rows.sort()
        lines = self._title(f"Statement for {customer}")
        running = ZERO
        for day, number, amount, detail in rows:
            running += amount
            lines.append(f"{day}  {number:<10}{fmt_amount(amount):>14}{fmt_amount(running):>14}  {detail}".rstrip())
        lines.append(self._total("Balance due", running))
        return "\n".join(lines)

'''

LEDGER_PUBLIC = r'''
from ledger.core import (CreditNote, Invoice, JournalEntry, LedgerError, PeriodClosedError, ReportBuilder,
                         ValidationError, standard_ledger)
from ledger.money import fmt_amount, to_amount


def _books():
    books = standard_ledger("Acme")
    books.open_period("2026-01")
    books.open_period("2026-02")
    return books


def _invoice(books, number="INV-1", customer="globex", date="2026-01-10"):
    inv = books.add_invoice(Invoice(number, customer, date))
    inv.add_line("Widgets", 10, "12.50", "4000", tax_rate="0.10")
    inv.add_line("Setup", 1, "200", "4100")
    return inv


def _rent(books, date="2026-01-20", amount="100"):
    entry = JournalEntry(books.next_entry_id(), date, "Rent")
    entry.add_line("6000", debit=amount)
    entry.add_line("1000", credit=amount)
    return books.post_entry(entry)


def test_invoice_posts_balanced_entry():
    books = _books()
    entry = _invoice(books).post(books)
    assert entry.is_balanced()
    assert books.balance("1200") == to_amount("337.50")
    assert books.balance("4000") == to_amount("125")
    assert books.balance("2200") == to_amount("12.50")


def test_credit_note_reduces_receivable():
    books = _books()
    _invoice(books).post(books)
    note = books.add_credit_note(CreditNote("CN-1", "globex", "2026-01-15", invoice_number="INV-1"))
    note.add_line("Damaged widgets", 2, "12.50", "4000", tax_rate="0.10")
    note.post(books)
    assert books.balance("1200") == to_amount("310.00")
    assert books.customer_balance("globex") == to_amount("310.00")


def test_close_period_moves_profit_to_retained_earnings():
    books = _books()
    _invoice(books).post(books)
    _rent(books)
    books.close_period("2026-01")
    assert books.balance("3200") == to_amount("225")
    assert books.balance("4000") == 0
    try:
        _rent(books, "2026-01-25")
    except PeriodClosedError:
        return
    raise AssertionError("posting into a closed period should fail")


def test_income_statement_survives_close():
    books = _books()
    _invoice(books).post(books)
    _rent(books)
    books.close_period("2026-01")
    text = ReportBuilder(books).income_statement("2026-01-01", "2026-01-31")
    assert "225.00" in text.splitlines()[-1]


def test_trial_balance_totals_match():
    books = _books()
    _invoice(books).post(books)
    last = ReportBuilder(books).trial_balance().splitlines()[-1]
    assert last.split()[1:] == ["337.50", "337.50"]


def test_fmt_amount():
    assert fmt_amount("1234.5") == "1,234.50"
    assert fmt_amount("-3") == "(3.00)"
'''

REPO = Repo("ledger", {"ledger/__init__.py": '"""A small double-entry accounting ledger."""\n',
                       "ledger/money.py": LEDGER_MONEY, "ledger/core.py": LEDGER_CORE}, LEDGER_PUBLIC)

# Shared header for every task's test modules: imports and plain helper functions.
H = r'''
from ledger.core import (SALES_RETURNS, CreditNote, Invoice, JournalEntry, LedgerError, PeriodClosedError,
                         ReportBuilder, ValidationError, standard_ledger)
from ledger.money import to_amount


def _books():
    books = standard_ledger("Acme")
    books.open_period("2026-01")
    books.open_period("2026-02")
    return books


def _invoice(books, number="INV-1", customer="globex", date="2026-01-10"):
    inv = books.add_invoice(Invoice(number, customer, date))
    inv.add_line("Widgets", 10, "12.50", "4000", tax_rate="0.10")
    inv.add_line("Setup", 1, "200", "4100")
    return inv


def _credit(books, number="CN-1", invoice_number="INV-1", date="2026-01-15", account="4000", price="12.50"):
    note = books.add_credit_note(CreditNote(number, "globex", date, invoice_number=invoice_number))
    note.add_line("Damaged widgets", 2, price, account, tax_rate="0.10")
    return note


def _rent(books, date="2026-01-20", amount="100"):
    entry = JournalEntry(books.next_entry_id(), date, "Rent")
    entry.add_line("6000", debit=amount)
    entry.add_line("1000", credit=amount)
    return books.post_entry(entry)


def _raises(exc, fn, *args):
    try:
        fn(*args)
    except exc as e:
        return str(e) or True
    return False
'''


TASKS = [
    # ---------------------------------------------------------------------------------------------------
    Task(
        id="ledger-invoice-free-lines",
        repo="ledger",
        prompt=("Invoices with free lines keep confusing customers, so finance wants them blocked. In "
                "`ledger/core.py`, `Invoice.validate` should reject any invoice line whose unit price is zero "
                "or negative, with the message `<number> line <i>: unit price must be positive`. Credit notes "
                "keep accepting zero-priced lines (we use them to document goodwill items)."),
        stressors=["dup", "long"],
        reference=[("ledger/core.py",
                    '''        return f"Invoice {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"

    def validate(self, ledger):
        """Check the document against the ledger before posting. Raises ValidationError."""
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}, not draft")
        if not self.lines:
            raise ValidationError(f"{self.number} has no lines")
        if not self.customer:
            raise ValidationError(f"{self.number} has no customer")
        for i, line in enumerate(self.lines, 1):
            if line.quantity <= 0:
                raise ValidationError(f"{self.number} line {i}: quantity must be positive")
            if line.unit_price < 0:
                raise ValidationError(f"{self.number} line {i}: unit price must not be negative")
''',
                    '''        return f"Invoice {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"

    def validate(self, ledger):
        """Check the document against the ledger before posting. Raises ValidationError."""
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}, not draft")
        if not self.lines:
            raise ValidationError(f"{self.number} has no lines")
        if not self.customer:
            raise ValidationError(f"{self.number} has no customer")
        for i, line in enumerate(self.lines, 1):
            if line.quantity <= 0:
                raise ValidationError(f"{self.number} line {i}: quantity must be positive")
            if line.unit_price <= 0:
                raise ValidationError(f"{self.number} line {i}: unit price must be positive")
''')],
        dup_snippet='''        for i, line in enumerate(self.lines, 1):
            if line.quantity <= 0:
                raise ValidationError(f"{self.number} line {i}: quantity must be positive")
            if line.unit_price < 0:
                raise ValidationError(f"{self.number} line {i}: unit price must not be negative")
            if not ZERO <= line.tax_rate <= MAX_TAX_RATE:
''',
        public=H + r'''
def test_invoice_rejects_free_line():
    books = _books()
    inv = _invoice(books)
    inv.add_line("Free sample", 1, "0", "4000")
    assert _raises(ValidationError, inv.validate, books)
''',
        hidden=H + r'''
def test_free_line_message():
    books = _books()
    inv = _invoice(books)
    inv.add_line("Free sample", 1, "0", "4000")
    msg = _raises(ValidationError, inv.validate, books)
    assert msg == "INV-1 line 3: unit price must be positive", msg


def test_free_line_blocks_post():
    books = _books()
    inv = _invoice(books)
    inv.add_line("Free sample", 1, "0", "4000")
    assert _raises(ValidationError, inv.post, books)
    assert inv.status == "draft"
    assert books.entries == []


def test_negative_price_uses_new_message():
    books = _books()
    inv = books.add_invoice(Invoice("INV-2", "globex", "2026-01-11"))
    inv.add_line("Refund", 1, "-5", "4000")
    assert _raises(ValidationError, inv.validate, books) == "INV-2 line 1: unit price must be positive"


def test_free_first_line():
    books = _books()
    inv = books.add_invoice(Invoice("INV-3", "globex", "2026-01-11"))
    inv.add_line("Free sample", 2, "0.00", "4100")
    assert "unit price must be positive" in _raises(ValidationError, inv.validate, books)
''',
        regression=H + r'''
def test_credit_note_free_line_still_allowed():
    books = _books()
    _invoice(books).post(books)
    note = _credit(books)
    note.add_line("Goodwill gift", 1, "0", "4000")
    assert note.validate(books) is True
    note.post(books)
    assert books.balance("1200") == to_amount("310.00")


def test_credit_note_negative_price_message_unchanged():
    books = _books()
    _invoice(books).post(books)
    note = _credit(books, price="-1")
    assert _raises(ValidationError, note.validate, books) == "CN-1 line 1: unit price must not be negative"


def test_invoice_zero_quantity_still_rejected():
    books = _books()
    inv = books.add_invoice(Invoice("INV-2", "globex", "2026-01-11"))
    inv.add_line("Nothing", 0, "5", "4000")
    assert _raises(ValidationError, inv.validate, books) == "INV-2 line 1: quantity must be positive"


def test_normal_invoice_posts():
    books = _books()
    _invoice(books).post(books)
    assert books.balance("1200") == to_amount("337.50")


def test_credit_note_tax_rate_check_unchanged():
    books = _books()
    _invoice(books).post(books)
    note = books.add_credit_note(CreditNote("CN-1", "globex", "2026-01-15", invoice_number="INV-1"))
    note.add_line("Odd", 1, "1", "4000", tax_rate="0.5")
    assert "tax rate 0.5 is out of range" in _raises(ValidationError, note.validate, books)
''',
    ),
    # ---------------------------------------------------------------------------------------------------
    Task(
        id="ledger-credit-retired-accounts",
        repo="ledger",
        prompt=("When we retire a product line we deactivate its income account, but customers still return "
                "goods they bought before, and right now we can't issue credit notes for them. In "
                "`ledger/core.py`, make `CreditNote` validate and post even when a line's income account is "
                "inactive. Invoices must keep rejecting inactive accounts, and ordinary journal entries must "
                "too."),
        stressors=["dup", "near", "long"],
        reference=[
            ("ledger/core.py",
             '''        return f"Credit note {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"

    def validate(self, ledger):
        """Check the document against the ledger before posting. Raises ValidationError."""
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}, not draft")
        if not self.lines:
            raise ValidationError(f"{self.number} has no lines")
        if not self.customer:
            raise ValidationError(f"{self.number} has no customer")
        for i, line in enumerate(self.lines, 1):
            if line.quantity <= 0:
                raise ValidationError(f"{self.number} line {i}: quantity must be positive")
            if line.unit_price < 0:
                raise ValidationError(f"{self.number} line {i}: unit price must not be negative")
            if not ZERO <= line.tax_rate <= MAX_TAX_RATE:
                raise ValidationError(f"{self.number} line {i}: tax rate {line.tax_rate} is out of range")
            account = ledger.get_account(line.account)
            if account.type != "income":
                raise ValidationError(f"{self.number} line {i}: {account.code} is not an income account")
            if not account.active:
                raise ValidationError(f"{self.number} line {i}: account {account.code} is inactive")
        ledger.require_open(self.date)
''',
             '''        return f"Credit note {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"

    def validate(self, ledger):
        """Check the document against the ledger before posting. Raises ValidationError."""
        if self.status != "draft":
            raise ValidationError(f"{self.number} is {self.status}, not draft")
        if not self.lines:
            raise ValidationError(f"{self.number} has no lines")
        if not self.customer:
            raise ValidationError(f"{self.number} has no customer")
        for i, line in enumerate(self.lines, 1):
            if line.quantity <= 0:
                raise ValidationError(f"{self.number} line {i}: quantity must be positive")
            if line.unit_price < 0:
                raise ValidationError(f"{self.number} line {i}: unit price must not be negative")
            if not ZERO <= line.tax_rate <= MAX_TAX_RATE:
                raise ValidationError(f"{self.number} line {i}: tax rate {line.tax_rate} is out of range")
            account = ledger.get_account(line.account)
            if account.type != "income":
                raise ValidationError(f"{self.number} line {i}: {account.code} is not an income account")
        ledger.require_open(self.date)
'''),
            ("ledger/core.py",
             '''        ledger.post_entry(entry)
        self.entry_id = entry.id
        self.status = "posted"
        ledger.audit.append(("post_credit_note", self.number, entry.id))
''',
             '''        ledger.post_entry(entry, allow_inactive=True)
        self.entry_id = entry.id
        self.status = "posted"
        ledger.audit.append(("post_credit_note", self.number, entry.id))
'''),
        ],
        dup_snippet='''            account = ledger.get_account(line.account)
            if account.type != "income":
                raise ValidationError(f"{self.number} line {i}: {account.code} is not an income account")
            if not account.active:
                raise ValidationError(f"{self.number} line {i}: account {account.code} is inactive")
        ledger.require_open(self.date)
''',
        near_pair=('''        ledger.post_entry(entry)
        self.entry_id = entry.id
        self.status = "posted"
        ledger.audit.append(("post_credit_note", self.number, entry.id))
''', '''        ledger.post_entry(entry)
        self.entry_id = entry.id
        self.status = "posted"
        ledger.audit.append(("post_invoice", self.number, entry.id))
'''),
        public=H + r'''
def test_credit_note_on_retired_account():
    books = _books()
    _invoice(books).post(books)
    books.deactivate_account("4000")
    _credit(books).post(books)
    assert books.balance("1200") == to_amount("310.00")
''',
        hidden=H + r'''
def test_retired_account_validates():
    books = _books()
    _invoice(books).post(books)
    books.deactivate_account("4000")
    assert _credit(books).validate(books) is True


def test_retired_account_posts_and_reverses_income():
    books = _books()
    _invoice(books).post(books)
    books.deactivate_account("4000")
    note = _credit(books)
    entry = note.post(books)
    assert note.status == "posted"
    assert entry.is_balanced()
    assert books.balance("4000") == to_amount("100.00")
    assert books.balance("2200") == to_amount("10.00")
    assert books.audit[-1] == ("post_credit_note", "CN-1", entry.id)


def test_retired_account_credit_on_customer_balance():
    books = _books()
    _invoice(books).post(books)
    books.deactivate_account("4100")
    note = books.add_credit_note(CreditNote("CN-1", "globex", "2026-01-16", invoice_number="INV-1"))
    note.add_line("Setup refund", 1, "50", "4100")
    note.post(books)
    assert books.customer_balance("globex") == to_amount("287.50")
''',
        regression=H + r'''
def test_invoice_rejects_inactive_income_account():
    books = _books()
    books.deactivate_account("4000")
    inv = _invoice(books)
    assert _raises(ValidationError, inv.validate, books) == "INV-1 line 1: account 4000 is inactive"


def test_invoice_post_rejects_inactive_receivables():
    books = _books()
    books.deactivate_account("1200")
    inv = _invoice(books)
    assert _raises(ValidationError, inv.post, books) == "entry #1: account 1200 is inactive"
    assert inv.status == "draft"


def test_invoice_audit_entry():
    books = _books()
    entry = _invoice(books).post(books)
    assert books.audit[-1] == ("post_invoice", "INV-1", entry.id)


def test_plain_entry_rejects_inactive():
    books = _books()
    books.deactivate_account("6000")
    assert _raises(ValidationError, _rent, books) == "entry #1: account 6000 is inactive"


def test_credit_note_still_rejects_non_income_account():
    books = _books()
    _invoice(books).post(books)
    note = _credit(books, account="1000")
    assert "1000 is not an income account" in _raises(ValidationError, note.validate, books)
''',
    ),
    # ---------------------------------------------------------------------------------------------------
    Task(
        id="ledger-credit-sales-returns",
        repo="ledger",
        prompt=("Our accountant wants returns visible on their own line in the income statement. In "
                "`ledger/core.py`, `CreditNote.post` should debit the whole net amount (the credit note's "
                "subtotal) to the Sales returns account `SALES_RETURNS` (4900) in a single line, instead of "
                "debiting each income account the lines name. Sales tax and receivables are posted as "
                "before, and invoices still credit their income accounts directly."),
        stressors=["near", "long"],
        reference=[("ledger/core.py",
                    '''        for account, amount in self.income_by_account().items():
            if amount:
                entry.add_line(account, debit=amount)
''',
                    '''        if self.subtotal():
            entry.add_line(SALES_RETURNS, debit=self.subtotal())
''')],
        near_pair=('''        for account, amount in self.income_by_account().items():
            if amount:
                entry.add_line(account, debit=amount)
''', '''        for account, amount in self.income_by_account().items():
            if amount:
                entry.add_line(account, credit=amount)
'''),
        public=H + r'''
def test_credit_note_hits_sales_returns():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    assert books.balance(SALES_RETURNS) == to_amount("-25.00")
''',
        hidden=H + r'''
def test_income_account_untouched_by_credit():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    assert books.balance("4000") == to_amount("125.00")


def test_single_returns_line():
    books = _books()
    _invoice(books).post(books)
    note = books.add_credit_note(CreditNote("CN-1", "globex", "2026-01-15", invoice_number="INV-1"))
    note.add_line("Widgets", 2, "12.50", "4000", tax_rate="0.10")
    note.add_line("Setup", 1, "50", "4100")
    entry = note.post(books)
    returns = [line for line in entry.lines if line.account == SALES_RETURNS]
    assert len(returns) == 1 and returns[0].debit == to_amount("75.00")
    assert not entry.touches("4000") and not entry.touches("4100")
    assert entry.is_balanced()


def test_tax_and_receivables_unchanged():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    assert books.balance("2200") == to_amount("10.00")
    assert books.balance("1200") == to_amount("310.00")


def test_income_statement_shows_returns():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    text = ReportBuilder(books).income_statement("2026-01-01", "2026-01-31")
    assert "4900  Sales returns" in text and "(25.00)" in text
    assert "300.00" in text.splitlines()[-1]
''',
        regression=H + r'''
def test_invoice_credits_income_accounts():
    books = _books()
    entry = _invoice(books).post(books)
    assert [(l.account, l.credit) for l in entry.lines if l.credit] == [
        ("4000", to_amount("125.00")), ("4100", to_amount("200.00")), ("2200", to_amount("12.50"))]
    assert books.balance(SALES_RETURNS) == 0


def test_invoice_skips_zero_income():
    books = _books()
    inv = books.add_invoice(Invoice("INV-9", "globex", "2026-01-10"))
    inv.add_line("Widgets", 1, "10", "4000")
    inv.add_line("Gift", 1, "0", "4100")
    entry = inv.post(books)
    assert not entry.touches("4100")


def test_credit_note_over_outstanding_rejected():
    books = _books()
    _invoice(books).post(books)
    note = _credit(books, price="500")
    assert "more than is outstanding" in _raises(ValidationError, note.post, books)


def test_close_after_credit_note_balances():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    books.close_period("2026-01")
    assert books.balance("3200") == to_amount("300.00")
''',
    ),
    # ---------------------------------------------------------------------------------------------------
    Task(
        id="ledger-void-credited-invoice",
        repo="ledger",
        prompt=("Voiding an invoice that has credit notes applied to it leaves those credit notes pointing at "
                "a void invoice and credits the customer twice. In `ledger/core.py`, `Invoice.void` should "
                "raise `ValidationError` while any posted credit note is applied to the invoice, before "
                "anything is reversed. Once those credit notes are voided, the invoice can be voided as "
                "usual. Voiding a credit note itself doesn't change."),
        stressors=["dup", "long"],
        reference=[("ledger/core.py",
                    '''        if not reason.strip():
            raise ValidationError(f"{self.number}: give a reason for the void")
        reversal = ledger.reverse_entry(self.entry_id, on, f"Void {self.number}: {reason}")
        self.status = "void"
        self.void_reason = reason
        ledger.audit.append(("void", self.number, reversal.id))
        return reversal

    def post(self, ledger):
        """Validate the invoice, then post it: debit receivables, credit income and sales tax."""
''',
                    '''        if not reason.strip():
            raise ValidationError(f"{self.number}: give a reason for the void")
        if ledger.applied_credit(self.number):
            raise ValidationError(f"{self.number} has credit notes applied; void them first")
        reversal = ledger.reverse_entry(self.entry_id, on, f"Void {self.number}: {reason}")
        self.status = "void"
        self.void_reason = reason
        ledger.audit.append(("void", self.number, reversal.id))
        return reversal

    def post(self, ledger):
        """Validate the invoice, then post it: debit receivables, credit income and sales tax."""
''')],
        dup_snippet='''        if not reason.strip():
            raise ValidationError(f"{self.number}: give a reason for the void")
        reversal = ledger.reverse_entry(self.entry_id, on, f"Void {self.number}: {reason}")
        self.status = "void"
        self.void_reason = reason
        ledger.audit.append(("void", self.number, reversal.id))
''',
        public=H + r'''
def test_cannot_void_credited_invoice():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    _credit(books).post(books)
    assert _raises(ValidationError, inv.void, books, "2026-01-20", "wrong customer")
''',
        hidden=H + r'''
def test_credited_invoice_stays_posted():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    _credit(books).post(books)
    n_entries = len(books.entries)
    _raises(ValidationError, inv.void, books, "2026-01-20", "wrong customer")
    assert inv.status == "posted"
    assert len(books.entries) == n_entries
    assert books.balance("1200") == to_amount("310.00")


def test_void_after_voiding_credit_notes():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    note = _credit(books)
    note.post(books)
    note.void(books, "2026-01-18", "issued by mistake")
    inv.void(books, "2026-01-20", "wrong customer")
    assert inv.status == "void"
    assert books.balance("1200") == 0


def test_two_credit_notes_block_until_both_voided():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    first, second = _credit(books, "CN-1"), _credit(books, "CN-2")
    first.post(books)
    second.post(books)
    first.void(books, "2026-01-18", "dup")
    assert _raises(ValidationError, inv.void, books, "2026-01-20", "wrong customer")
    second.void(books, "2026-01-18", "dup")
    inv.void(books, "2026-01-20", "wrong customer")
    assert inv.status == "void"


def test_draft_credit_note_does_not_block():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    _credit(books)  # registered but never posted
    inv.void(books, "2026-01-20", "wrong customer")
    assert inv.status == "void"
''',
        regression=H + r'''
def test_plain_invoice_void():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    reversal = inv.void(books, "2026-01-20", "wrong customer")
    assert inv.status == "void" and inv.void_reason == "wrong customer"
    assert books.audit[-1] == ("void", "INV-1", reversal.id)
    assert books.balance("1200") == 0


def test_credit_note_void_unchanged():
    books = _books()
    _invoice(books).post(books)
    note = _credit(books)
    note.post(books)
    reversal = note.void(books, "2026-01-18", "issued by mistake")
    assert note.status == "void"
    assert books.audit[-1] == ("void", "CN-1", reversal.id)
    assert books.balance("1200") == to_amount("337.50")


def test_void_needs_reason():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    assert _raises(ValidationError, inv.void, books, "2026-01-20", "  ") == "INV-1: give a reason for the void"


def test_void_draft_rejected():
    books = _books()
    inv = _invoice(books)
    msg = _raises(ValidationError, inv.void, books, "2026-01-20", "x")
    assert msg == "INV-1 is draft; only posted documents can be voided"
''',
    ),
    # ---------------------------------------------------------------------------------------------------
    Task(
        id="ledger-invoice-due-dates",
        repo="ledger",
        prompt=("Customers keep asking when their invoices are due. In `ledger/core.py`, add the due date to "
                "`Invoice.describe()`, so a posted invoice reads `Invoice INV-1 — globex — 337.50 (posted, due "
                "2026-02-09)`. Also, in `ReportBuilder.customer_statement`, invoice rows should show "
                "`due 2026-02-09` in the detail column at the end of the row, the way credit-note rows show "
                "`against INV-1`. Credit-note summaries and rows stay as they are."),
        stressors=["far", "near", "uni", "long"],
        reference=[
            ("ledger/core.py",
             '''        return f"Invoice {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"''',
             '''        return f"Invoice {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status}, due {self.due_date})"'''),
            ("ledger/core.py",
             '''                rows.append((invoice.date, invoice.number, invoice.total(), ""))''',
             '''                rows.append((invoice.date, invoice.number, invoice.total(), f"due {invoice.due_date}"))'''),
        ],
        near_pair=('''        return f"Invoice {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"
''', '''        return f"Credit note {self.number} — {self.customer} — {fmt_amount(self.total())} ({self.status})"
'''),
        public=H + r'''
def test_describe_shows_due_date():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    assert inv.describe() == "Invoice INV-1 — globex — 337.50 (posted, due 2026-02-09)"
''',
        hidden=H + r'''
def test_describe_draft_with_terms():
    books = _books()
    inv = books.add_invoice(Invoice("INV-7", "initech", "2026-01-31", terms_days=14))
    inv.add_line("Consulting", 2, "100", "4100")
    assert inv.describe() == "Invoice INV-7 — initech — 200.00 (draft, due 2026-02-14)"


def test_statement_invoice_row_has_due():
    books = _books()
    _invoice(books).post(books)
    rows = ReportBuilder(books).customer_statement("globex").splitlines()
    assert rows[2].startswith("2026-01-10  INV-1")
    assert rows[2].endswith("337.50  due 2026-02-09"), rows[2]


def test_statement_mixed_rows():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    rows = ReportBuilder(books).customer_statement("globex").splitlines()
    assert rows[2].endswith("due 2026-02-09")
    assert rows[3].endswith("310.00  against INV-1")
    assert "due" not in rows[3]


def test_void_invoice_describe():
    books = _books()
    inv = _invoice(books)
    inv.post(books)
    inv.void(books, "2026-01-20", "x")
    assert inv.describe().endswith("(void, due 2026-02-09)")
''',
        regression=H + r'''
def test_credit_note_describe_unchanged():
    books = _books()
    _invoice(books).post(books)
    note = _credit(books)
    note.post(books)
    assert note.describe() == "Credit note CN-1 — globex — 27.50 (posted)"


def test_statement_credit_row_unchanged():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    rows = ReportBuilder(books).customer_statement("globex").splitlines()
    assert rows[3] == "2026-01-15  CN-1             (27.50)        310.00  against INV-1"


def test_statement_unapplied_credit_has_no_detail():
    books = _books()
    _invoice(books).post(books)
    _credit(books, invoice_number=None).post(books)
    rows = ReportBuilder(books).customer_statement("globex").splitlines()
    assert rows[3].endswith("310.00")


def test_statement_balance_line():
    books = _books()
    _invoice(books).post(books)
    _credit(books).post(books)
    last = ReportBuilder(books).customer_statement("globex").splitlines()[-1]
    assert last.startswith("Balance due") and last.endswith("310.00")
''',
    ),
    # ---------------------------------------------------------------------------------------------------
    Task(
        id="ledger-closing-entry-flag",
        repo="ledger",
        prompt=("Month-end closing entries clutter the journal printout. In `ledger/core.py`, give "
                "`JournalEntry` a `closing` attribute (False for every new entry) and have "
                "`Ledger.close_period` set it to True on the closing entry it posts. Then add an "
                "`include_closing=True` keyword to `ReportBuilder.journal`; when it is False, closing entries "
                "are left out of the listing and the entry count. Other reports are unchanged."),
        stressors=["far", "dup", "multi", "long"],
        reference=[
            ("ledger/core.py",
             '''        self.reversal_of = None
        self.reversed_by = None
''',
             '''        self.reversal_of = None
        self.reversed_by = None
        self.closing = False
'''),
            ("ledger/core.py",
             '''        entry = JournalEntry(self.next_entry_id(), period.end, f"Close {name}")
''',
             '''        entry = JournalEntry(self.next_entry_id(), period.end, f"Close {name}")
        entry.closing = True
'''),
            ("ledger/core.py",
             '''    def journal(self, start=None, end=None):
        """Every posted entry dated start..end with its lines, in posting order."""
        lines = self._title("Journal")
        selected = []
        for entry in self.ledger.entries:
            if start is not None and entry.date < start:
                continue
            if end is not None and entry.date > end:
                continue
            selected.append(entry)
''',
             '''    def journal(self, start=None, end=None, include_closing=True):
        """Every posted entry dated start..end with its lines, in posting order."""
        lines = self._title("Journal")
        selected = []
        for entry in self.ledger.entries:
            if start is not None and entry.date < start:
                continue
            if end is not None and entry.date > end:
                continue
            if entry.closing and not include_closing:
                continue
            selected.append(entry)
'''),
        ],
        dup_snippet='''        selected = []
        for entry in self.ledger.entries:
            if start is not None and entry.date < start:
                continue
            if end is not None and entry.date > end:
                continue
            selected.append(entry)
''',
        public=H + r'''
def test_journal_without_closing():
    books = _books()
    _invoice(books).post(books)
    books.close_period("2026-01")
    text = ReportBuilder(books).journal(include_closing=False)
    assert "Close 2026-01" not in text
''',
        hidden=H + r'''
def test_closing_flag_set():
    books = _books()
    _invoice(books).post(books)
    entry = books.close_period("2026-01")
    assert entry.closing is True
    assert books.entries[0].closing is False


def test_new_entry_not_closing():
    assert JournalEntry(1, "2026-01-01", "x").closing is False


def test_journal_count_excludes_closing():
    books = _books()
    _invoice(books).post(books)
    _rent(books)
    books.close_period("2026-01")
    text = ReportBuilder(books).journal(include_closing=False)
    assert text.splitlines()[-1] == "2 entries"
    assert "period close" not in text


def test_journal_default_includes_closing():
    books = _books()
    _invoice(books).post(books)
    books.close_period("2026-01")
    text = ReportBuilder(books).journal()
    assert "Close 2026-01" in text and text.splitlines()[-1] == "2 entries"


def test_reversals_are_not_closing():
    books = _books()
    _invoice(books).post(books)
    books.close_period("2026-01")
    books.reopen_period("2026-01")
    assert books.entries[-1].closing is False
    text = ReportBuilder(books).journal(include_closing=False)
    assert "Reopen 2026-01" in text and text.splitlines()[-1] == "2 entries"
''',
        regression=H + r'''
def test_account_statement_still_shows_closing():
    books = _books()
    _invoice(books).post(books)
    books.close_period("2026-01")
    text = ReportBuilder(books).account_statement("4000")
    assert "Close 2026-01" in text
    assert text.splitlines()[-1].endswith("0.00")


def test_account_statement_date_filter():
    books = _books()
    _invoice(books).post(books)
    _rent(books, "2026-02-03")
    text = ReportBuilder(books).account_statement("1000", start="2026-02-01")
    lines = text.splitlines()
    assert lines[2].endswith("0.00") and "Rent" in lines[3] and lines[3].endswith("(100.00)")


def test_journal_date_filter():
    books = _books()
    _invoice(books).post(books)
    _rent(books, "2026-02-03")
    text = ReportBuilder(books).journal(start="2026-02-01")
    assert "Invoice INV-1" not in text and text.splitlines()[-1] == "1 entries"


def test_close_still_moves_profit():
    books = _books()
    _invoice(books).post(books)
    _rent(books)
    books.close_period("2026-01")
    assert books.balance("3200") == to_amount("225.00")
''',
    ),
]
