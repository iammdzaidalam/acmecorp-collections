"""Everything the agent may know while handling one customer's email. Nothing else is loaded."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.domain.models import Customer, Invoice, Organization
from app.domain.money import ZERO


@dataclass(frozen=True, slots=True)
class AgentContext:
    organization: Organization
    customer: Customer
    open_invoices: tuple[Invoice, ...]  # this customer's, sent with a balance, by due date
    today: date
    claimed: frozenset[str] = frozenset()  # open invoices the customer has said they paid

    @property
    def currency(self) -> str:
        return self.customer.currency

    @property
    def invoice_numbers(self) -> frozenset[str]:
        return frozenset(inv.invoice_number for inv in self.open_invoices)

    @property
    def total_due(self) -> Decimal:
        return sum((inv.balance_due for inv in self.open_invoices), ZERO)

    @property
    def overdue_invoices(self) -> tuple[Invoice, ...]:
        return tuple(inv for inv in self.open_invoices if inv.is_overdue(self.today))

    def invoice(self, invoice_number: str) -> Invoice | None:
        return next((i for i in self.open_invoices if i.invoice_number == invoice_number), None)


def build_context(
    organization: Organization,
    customer: Customer,
    all_invoices: Iterable[Invoice],
    today: date,
    claimed: Iterable[str] = (),
) -> AgentContext:
    """Tenant isolation lives here: only this customer's open invoices survive the filter."""
    mine = [i for i in all_invoices if i.customer_id == customer.customer_id and i.is_open]
    mine.sort(key=lambda i: (i.due_date, i.invoice_number))
    numbers = {i.invoice_number for i in mine}
    return AgentContext(organization, customer, tuple(mine), today, frozenset(claimed) & numbers)
