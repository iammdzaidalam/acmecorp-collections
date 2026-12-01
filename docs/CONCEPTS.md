# Concepts from Section 9

These are the Stripe and Sequence pages named in Section 9 of the brief, in my own words. Each one ends with where it would connect to this app. The app covers the last step of contract-to-cash: an invoice exists, the customer is chased, and the bank receipt is applied. Most of what follows sits before that step or beside it.

## Stripe: revenue recognition

**Overview.** Revenue recognition is accrual accounting: revenue counts when the service is delivered, not when cash arrives. Stripe automates this under ASC 606 and IFRS 15 with a double-entry ledger, so every billing event posts a debit and a credit.
In this app: nothing is recognised here. The app tracks what is owed and what was received, which is accounts receivable.

**How it works.** A finalised invoice is booked to deferred revenue, a liability. It then moves into revenue evenly over each line's service period, by day by default. A line with no service period is recognised in full at once.
In this app: invoice lines would need a service start and end date. The seed data has none.

**Subscriptions and invoicing.** Recognition runs from finalised invoices, not from the subscription's status. Each line item is treated as its own obligation. Tax is never revenue. A refund, dispute, void, credit note or write-off made later is split: the part already recognised goes to a contra-revenue account, and the part still deferred is removed.
In this app: GST is already kept apart from the subtotal, so recognition would run on the subtotal less discount.

**Examples.** Stripe's examples mostly use 31 USD over a month or 90 USD over January to March, which is 1 USD a day. That makes January 31, February 28 and March 31.
In this app: the same day-count arithmetic would apply to an invoice line with a service period.

**Reports.** Stripe shows recognised, deferred and booked revenue on a dashboard. It has statements (trial balance, income statement, balance sheet, AR ageing, the journal of debits and credits) and a revenue waterfall that spreads each month's bookings over the months they are recognised in. Everything exports to CSV.
In this app: the overdue view is a simple AR ageing report. It is the one report the two share.

## Sequence: revenue recognition

**Overview and recognition methods.** Sequence turns billed amounts into recognised revenue and produces a monthly journal for the general ledger. There are four methods. Straight-line spreads a fee evenly, for subscriptions. Usage-based recognises at period end from actual usage. Point-in-time recognises on one date, for setup fees. Milestone recognises when project work is accepted.
In this app: each invoice line would carry a method. "Consulting services" could be milestone; a monthly platform fee would be straight-line.

**Deferred revenue.** Deferred revenue is invoiced but not yet earned, as with an annual fee billed in advance. Unbilled revenue is the opposite: earned but not yet invoiced, as with usage billed in arrears.
In this app: deferred revenue sits outside collections. A customer owes the full invoice whether or not the revenue has been earned, so the agent's figures would not change.

**Use cases.** The pages match a method to a contract type: prepaid annual subscription, monthly usage, one-off implementation fee, project milestones.
In this app: none, for the same reason. Collections reads `balance_due` only.

## Sequence: contracts and schedules

**Concepts and billing schedules.** The billing schedule is the contract. It links prices, which belong to products, to a customer for a period, and it generates the invoices. Each price has its own frequency and is billed in advance or in arrears. Invoices that fall on the same date are merged into one.
In this app: a schedule would be the source of rows in `invoices`. Today they come from the seed file.

**Phases.** A schedule is split into phases that follow each other, for a trial, a price ramp or a renewal. A phase changes prices. It does not change invoice dates unless billing periods are reset.
In this app: nothing changes downstream. A new phase only means the next invoice has different lines.

**Quotes and renewals.** A quote is a proposal the customer signs. It moves from draft to published, signed and accepted, and is then executed into a billing schedule. A renewal quote can be added to the existing schedule as new phases.
In this app: the PO number and payment terms on an invoice would come from the accepted quote. The matcher already uses PO numbers as evidence.

## Sequence: pricing models

**Product catalog and standard pricing.** A product has list prices. A list price adjusted for one customer becomes a price variant. Standard pricing is a fixed recurring fee or a one-time fee.
In this app: the line items in the seed data are all standard prices: a quantity times a unit price.

**Usage-based.** The price depends on measured usage. The main distinction is volume against graduated. Under volume, the rate of the tier you reach applies to every unit. Under graduated, each tier's rate applies only to the units inside it, like income tax bands.
In this app: the pricing engine would compute the line amount before the invoice is stored. The agent would still quote only the stored total.

**Seat-based.** Seats are billed in advance or in arrears. A contracted minimum number of seats is always billed, and seats above it are overages. Seats added mid-period can be prorated.
In this app: a seat change would produce a new invoice or a credit note, not an edit to a sent invoice.

**Minimum fees.** A minimum fee is a committed amount across one or more usage prices. If usage charges fall short, a true-up line is added for the difference.
In this app: the true-up would be one more line item on the invoice.

## Sequence: invoicing and usage

**Invoicing customers.** An invoice moves from upcoming to draft, final and sent, and can be voided if it was sent in error and is unpaid. Payment status is tracked separately: unpaid, partially paid, paid or uncollectible. Reminders can be automated around the due date.
In this app: this is the closest match. The app has `draft`, `sent` and `paid`, chases only sent invoices, and treats a part payment as a sent invoice with a lower balance.

**Credit notes.** A credit note corrects an invoice that was already issued, in full or in part, and keeps an audit trail. A sent invoice is not edited. The credited amount can become a credit that applies to later invoices.
In this app: a credit note would reduce `balance_due` the same way an approved payment does, with its own record. It is the right outcome for a dispute the Accounts Team accepts. TDS is not a credit note: the customer still settles the full invoice, part in cash and part as tax paid to the government on AcmeCorp's behalf, so it is stored as `tds_deducted`.

**Usage metering.** Usage events, each with a customer, a type and a timestamp, are aggregated by a metric such as count, sum or unique. At billing time the metric is calculated for the period and combined with the price to give the invoice line.
In this app: metering would feed invoice line items upstream. A customer disputing a usage figure would still go to Needs attention, because the agent has no usage data to check it against.
