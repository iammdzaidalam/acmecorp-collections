# Product requirements

## Problem

After an invoice is sent, two jobs remain: getting the customer to pay, and confirming the money arrived. Both are repetitive, and both go wrong in expensive ways. A reminder with the wrong amount damages a customer relationship. A bank receipt applied to the wrong invoice corrupts the ledger and keeps the agent chasing someone who has paid.

This app does the routine part of both jobs for AcmeCorp and hands everything else to a person.

## Users

- **The Accounts Team at AcmeCorp** uses the web app. They review balances, send reminders, handle the emails the agent will not answer, and approve bank matches.
- **Customers** never see the app. They receive and reply to email.

## Goals

1. Chase overdue invoices by email with figures that are always right.
2. Answer routine customer questions automatically and pass anything involving judgement to a person.
3. Suggest the invoice behind each bank receipt, with a score and a reason, and stay silent when the evidence is thin.
4. Apply a payment only when a person approves it, and have that approval stop the chasing.

## Non-goals

- Revenue recognition, invoicing, credit notes or anything upstream of a sent invoice.
- Currency conversion. A payment matches invoices in its own currency or not at all.
- Auto-settling high-confidence matches. Every application needs a click.
- Multi-user accounts and roles. One admin login protects the app.
- Attachments (for example TDS certificates) and non-English mail.

## Part A: base application

| Story | Acceptance criteria |
|---|---|
| I can see AcmeCorp's details. | The Organization page shows contacts, bank details, payment methods and the five policies. |
| I can see customers and what each owes. | The Customers page lists nine customers with contact, currency, open balance and overdue count. |
| I can see every invoice and which are overdue. | The Invoices page shows status, due date, total, paid and balance. Overdue is computed from today's date: `sent`, balance above zero, due date passed. Drafts and paid invoices are never overdue. On 1 December 2026 exactly 17 invoices are overdue. |
| I can change a customer's email. | Editing validates the address, lowercases it and rejects one already used by another customer. The agent uses the new address immediately. |
| I can reset the demo. | Reset restores the seed data and clears conversations, review items, statements, payments and the audit log. A checkbox keeps edited customer emails (default on). |

## Part B: collections agent

| Story | Acceptance criteria |
|---|---|
| I can send reminders for overdue invoices. | A preview lists, per customer, the overdue invoices that would be included. Sending produces one plain-text email per customer over SMTP, with each invoice number, balance and due date taken from the database. Paid, draft and not-yet-due invoices never appear. An invoice reminded within the cooldown is skipped. Placeholder `example.com` addresses are skipped with a visible reason. |
| Replies are read without my help. | The inbox is polled every 60 seconds and on **Check inbox now**. A message is processed once, however often it is fetched. |
| Each reply lands in the right conversation. | The sender is matched by exact address. The thread is found from reply headers, then a subject token, then the customer's open conversation. |
| Routine questions are answered for me. | See the policy rules below. |
| I can see every conversation. | The conversation view shows inbound and outbound messages in order, each labelled by kind (reminder, customer, agent reply, human reply, auto-reply, bounce). |
| I handle what the agent will not. | **Needs attention** lists each item with the reason, the customer's message and an editable draft. Send re-validates the text; errors are shown and can be overridden with an explicit confirmation that is audited. Dismiss closes the item without sending. |

### Response policy as testable rules

| ID | When the email... | The agent must... | And must never... |
|---|---|---|---|
| P1 | asks about balance, invoices or how to pay | reply automatically, listing every `sent` invoice with a balance above zero for that customer, each with number, balance and due date, the total, and the payment rails for that customer's currency | mention a draft or paid invoice, quote a total where a balance differs, or show another customer's data |
| P2 | says they have paid | acknowledge, record the claim (invoices, reference, date), and say the payment will be confirmed once it appears in the bank statement | change `status`, `amount_paid` or `balance_due` |
| P3 | says they will pay on a date | acknowledge, record the date, and pause reminders for those invoices until that date | agree to the date as an extension, or change any invoice field |
| P4 | asks for more time or instalments, disputes an invoice, or mentions legal action | create a Needs attention item with a holding draft and send nothing | agree, refuse, waive or promise anything |
| P5 | asks about another company, or mentions an invoice that is not theirs | create a Needs attention item and send nothing | reveal whether that company or invoice exists |
| P6 | comes from an address that matches no customer | create a Needs attention item with no customer data loaded, and send nothing | call the LLM with any customer's data |
| P7 | mixes a routine question with any P4–P5 trigger | treat the whole email by its riskiest part | send a partial automatic answer |
| P8 | cannot be classified with confidence ≥ 0.75, or the LLM is unavailable | create a Needs attention item | guess |
| P9 | is an out-of-office reply or a bounce | store it and not reply; a bounce marks the contact undeliverable and raises a Needs attention item | answer it as a customer email |
| P10 | (any outgoing email, automatic or human-edited) | pass the validator: every invoice number, amount and date traces to this customer's records | be sent with an unverified figure unless a person explicitly overrides |

## Part C: bank reconciliation

| Story | Acceptance criteria |
|---|---|
| I can upload a statement. | A CSV with the six sample columns is accepted. A wrong header, a file over 1 MB, a bad date or a bad amount is rejected with a row-level message. |
| Each receipt gets a suggestion or an honest "no match". | Every credit row shows the suggested invoice(s), a score from 0 to 99, a band (Strong, Likely, Weak) and a one-line reason. Debits are marked ignored. Interest and bank charges are labelled as such. |
| The matcher does not guess. | No suggestion when the payer is not recognised and no invoice or PO number is present. No suggestion across currencies. No invoice dated after the payment. No draft or paid invoice. |
| I decide. | Approve, Reject, or Choose invoice. Nothing changes until Approve. |
| I handle short payments. | When the amount is below the balance I choose **Close invoice (TDS deducted)** or **Leave balance open**. The default follows the evidence. |
| Approval updates the ledger. | The balance drops by the amount applied (and by the TDS written off, if closed). At zero the invoice becomes `paid`. A row cannot be applied twice. Remaining rows are re-matched against the new balances. |
| The agent stops chasing. | A paid invoice no longer appears in reminder previews or in the agent's balance answers. |

## Bonus items

| Story | Acceptance criteria |
|---|---|
| One payment for several invoices | The matcher suggests a combination of 2–4 invoices from one recognised customer when their balances sum exactly to the receipt. Approval splits the payment into one record per invoice. |
| Out-of-office and bounces | Covered by P9. |
| Payment email beside its bank row | When a customer's "we paid" email quotes a reference equal to a statement row's reference, or names the invoice the row is matched to, the row shows the email and the score reflects the extra evidence. |

## Success metrics

- **Zero wrong figures** in any email sent without a human override.
- **Zero wrong matches at score ≥ 85** on the sample statement and on generated statements.
- **The README works on a fresh clone**, including with `LLM_PROVIDERS=fake` and no LLM key.
- Approve → paid → not chased works on the first try.
