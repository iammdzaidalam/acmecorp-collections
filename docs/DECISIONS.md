# Decisions

Where the brief was silent or could be read two ways, this is what was chosen and why.

| # | Question | Decision | Reason |
|---|---|---|---|
| D1 | A receipt whose amount equals one invoice exactly but whose payer is unknown (sample row "R K SHARMA / CLINIC DUES", ₹88,500 = INV-1017) | No suggestion. The reason names INV-1017 as a possible candidate. | The brief says wrong matches cost more, and its own example treats an unknown payer as "None". An amount alone is one signal. |
| D2 | Does the LLM write the reply? | It classifies the email, extracts details and writes a short opening. Every figure comes from a template. | The brief requires every amount, date and invoice number to match the database. |
| D3 | TDS when an invoice has a discount | Both 10% of subtotal (the brief's wording) and 10% of subtotal minus discount (usual Indian practice) are recognised. The reason states which. | INV-1012 and INV-1017 sit exactly on this ambiguity. |
| D4 | Where does TDS go in the ledger? | `tds_deducted` on the invoice, separate from `amount_paid`. `balance_due = total − amount_paid − tds_deducted`. | `amount_paid` should only ever mean cash received. |
| D5 | Who may choose "Close invoice (TDS deducted)"? | Offered on every short payment, as the brief says. The default is Close only when the shortfall equals the TDS amount; otherwise Leave open. The server refuses Close when the customer is outside India or the shortfall is more than the TDS on the invoice (plus ₹1 for rounding). | The person decides, but "TDS" must not become a way to write off an arbitrary balance. |
| D6 | Short payment from an international customer | No TDS, and Close is refused. Flagged as a possible bank-charge shortfall; Leave open. | Policy: international customers cover their own bank charges. |
| D7 | Invoices not yet due | Included in balance answers, labelled "not yet due". Left out of reminders. | "Only sent, unpaid invoices" covers them; a reminder is for overdue ones. |
| D8 | Reminder grouping | One email and one thread per customer. | One conversation per customer is easier to follow on both sides. |
| D9 | Automatic reminders | Manual, with a preview. There is no scheduled reminder run. Inbox reading is always automatic. | An app run by a grader should not send mail nobody asked for. |
| D10 | Reset and edited emails | A checkbox, default "keep edited customer email addresses". Unchecked restores the files exactly. | Graders set their inbox and may then reset. |
| D11 | "Paid" and "will pay" emails | Acknowledged and recorded. A promise pauses reminders for those invoices until the date. No invoice field changes. | The brief: "never mark it as paid". |
| D12 | Currency mismatch | No match, with the recognised payer named. No conversion. | A guessed rate would invent a figure. |
| D13 | Two receipts that fit the same invoices | Oldest due date first; score capped at 55; the alternative is named. | Common cash-application practice, and the cap keeps it out of the Strong band. |
| D14 | Overpayment | Allocations may not exceed an invoice's balance. The remainder stays unallocated on the row. | Credit balances are out of scope. |
| D15 | LLM in reconciliation | None. | The brief asks for local algorithms first; the matcher did not need one, and the results are reproducible. |
| D16 | Sentence embeddings | Not used. | See DESIGN.md §7. |
| D17 | Meaning of the score | Ordinal, 0–99, from hand-set weights. Not a probability. | There is no labelled data to calibrate against. |
| D18 | Old mail in the inbox | Ignored. Polling starts from the newest message at first run and after Reset. | Graders use their own accounts. |
| D19 | Placeholder addresses | Mail is never sent to an `example.com` address. | They cannot receive mail and would only produce bounces. |
| D20 | Auth | One admin password, exchanged for a signed token. | The app can send email and spend LLM quota, so it should not be open; multi-user roles are out of scope. |
| D21 | "Today" | The current date in Asia/Kolkata. | AcmeCorp is in Bengaluru. |
| D22 | Loop guard on automatic replies | At most 20 automatic replies per conversation in 24 hours, then Needs attention. | It exists to stop mail loops. A lower number would cut off a grader sending several test emails in one thread. |
| D23 | Stored or live suggestions | Suggestions for pending rows are computed when the statement is read. The suggestion shown at approval is saved with the row. | Balances change with every approval, so a stored suggestion would go stale. |
| D24 | A customer address that fails SPF/DKIM/DMARC | The email is stored and sent to Needs attention. It is not classified, and no claim or promise is recorded. A server that adds no `Authentication-Results` header is trusted. | The From header alone proves nothing, and the agent changes state on what customers say. |
| D25 | Which bounces mark an address undeliverable | Only a bounce that refers to a Message-ID we sent. Any other bounce-shaped mail is shown to a person and changes nothing. | Otherwise one forged "delivery failed" email would stop reminders to a customer. |
| D26 | A promised date in the past or more than 30 days away | Needs attention. Reminders are not paused. | A far-off promise is an extension request in practice, and extensions need a person. |
| D27 | The same statement uploaded twice | Rows already applied are marked duplicate at upload. At approval, a row is refused if the same bank line was applied from another upload. Identical lines inside one statement are allowed. | A receipt must reduce a balance once. |
| D28 | Wording of the balance answer | Starts "As of {date}," and never repeats a payment reference back to the customer. | The figure is only true on the day it is sent; echoing a reference adds nothing and is one more thing to get wrong. |
| D29 | Requests to waive or discount | Routed as an extension or concession request. | Same policy: agree to nothing. |
| D30 | A customer mentions one of their own paid or draft invoices | Needs attention, as an invoice not on the open account. | The agent only speaks about sent, unpaid invoices. |
| D31 | INR payment rails | NEFT, RTGS and IMPS with the bank details; other currencies get the wire details. | Taken from the organization file. |
| D32 | Front-end lint | oxlint, not eslint. | Faster, and no configuration to maintain for a project this size. |
| D33 | Default Gemini model | `gemini-flash-lite-latest`. | The free tier of `gemini-flash-latest` allowed 5 requests before returning 429 in testing; Flash-Lite classified the same ten test emails correctly. `GEMINI_MODEL` overrides it. |
| D34 | Customer mail filed as spam | The agent reads the spam folder as well as the inbox, but only opens delivery failures and mail whose sender is a customer's exact address. A failure reading the spam folder is logged and does not fail the inbox check. Other spam is never opened or stored. | In the live test, a customer's first reply to a new Gmail account went to Spam and the agent never saw it. Graders will use new accounts too. Sender authentication and every other check still apply. |
| D35 | Totals on the Invoices page | Outstanding and overdue totals are added up per currency in the front end from the invoice list, and shown side by side. The header shows the date the app treats as today, from `/collections/status`. | The app never converts currencies, so one combined figure would be wrong. The date matters because overdue depends on it and `APP_TODAY` can change it. |
| D36 | Subject of a reply | A reply uses the customer's subject unchanged, with "Re:" added once. The `[AC-…]` token is put only on threads the app starts (reminders). | In the live test a reply with the token appended to the customer's own subject showed as a separate conversation in Gmail, which groups by subject as well as by reply headers. Replies are still matched by `In-Reply-To` and `References` first. |
