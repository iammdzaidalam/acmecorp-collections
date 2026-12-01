# Understanding the assignment

Every claim below is tagged **[O]** observation (stated in the brief or the data), **[I]** inference (my reading of what follows), or **[U]** unknown (not stated; a decision is needed). References: "§n" is a section of the assignment PDF, `file` is a file in `data/`.

## 1. Observations

### The task

- [O] Build a small app for AcmeCorp's Accounts Team that chases overdue invoices by email, answers routine customer questions with an LLM, and suggests which invoice each bank payment belongs to. "A person decides anything that needs judgement." (§1)
- [O] "We expect a complete application that could be built on later, not a quick demo." (§4)
- [O] Front end and back end are separate apps in `frontend/` and `backend/`. The front end talks only to the API and never touches the database, mail server, LLM or any secret. The back end keeps routes, business logic, database access and outside services apart. (§4, Figure 2)
- [O] Data lives in a NoSQL database, MongoDB preferred, seeded through the UI or a script. (§4)
- [O] Secrets stay in environment variables with a `.env.example`. Protect against unsafe input, one customer seeing another's data, and "any other security concerns". (§4)

### The data

- [O] 9 customers, 27 invoices, 4 currencies. 6 customers bill in INR, and USD, EUR and GBP have exactly one customer each. (`customers.json`, `data-explanation.md`)
- [O] Invoice statuses: 2 `draft` (INV-1006, INV-1019), 21 `sent`, 4 `paid` (INV-1001, 1009, 1015, 1020). "A draft has not been sent, so the customer does not owe it yet." (§2, `invoices.json`)
- [O] Overdue is not stored. "An invoice is overdue when it is `sent`, has a balance due, and its due date has passed. Work this out from today's date." (`data-explanation.md`)
- [O] INV-1023 is part-paid: total $6,000, paid $2,000, balance $4,000. (`invoices.json`)
- [O] Three invoices carry a discount: INV-1012, INV-1017 (INR) and INV-1027 (GBP). `total = subtotal − discount + tax`. (`invoices.json`)
- [O] Among open invoices two amounts repeat: ₹59,000 (INV-1004, 1005, 1016) and €9,200 (INV-1024, 1025). (`invoices.json`)
- [O] Amounts are in major units with up to two decimals (£7,350.50; unit price $0.10). (`invoices.json`)
- [O] TDS "is 10% of the subtotal, so a ₹3,54,000 invoice with a ₹3,00,000 subtotal may be settled by paying ₹3,24,000". The policy limits it to "customers in India", who "must share the TDS certificate". (§2, `organization.json`)
- [O] Other policies: international customers cover their own bank charges; only the Accounts Team can agree a later date or instalments; disputes are reviewed within 3 working days; hours are Monday to Friday, 10:00 to 18:00 IST. (`organization.json`)
- [O] The statement format is `txn_date,narration,reference,credit,debit,currency`. Credit and debit are mutually exclusive and the reference can be blank. Narrations are "short and inconsistent". (`data-explanation.md`)
- [O] "We will test with a different statement in the same format, against the same customers and invoices." (`data-explanation.md`)
- [O] The brief gives two matcher answers: Brightline → INV-1002, score 98, "Invoice number found, exact amount"; Maple Retail → None, "Payer not recognized". (§7, Figure 4)
- [O] The reference agent answer: "Dear Arjun, two invoices are outstanding: INV-1004 for ₹59,000.00, due 19 September 2026, and INV-1005 for ₹59,000.00, due 20 October 2026. The total is ₹1,18,000.00. You can pay by NEFT, RTGS or IMPS to AcmeCorp, account 000111222333, Example Bank, IFSC EXMP0000142." (§6)

### Grading

- [O] Collections agent 25%, bank reconciliation 25% ("wrong matches cost more", "choice of algorithms"), end-to-end 15%, architecture and security 15%, README/PDF/video 10%, documentation concepts 10%. (§11)
- [O] Graders follow the README "as written, using our own email accounts and LLM key", exchange emails with the agent as a customer, and upload an unseen statement. (§10, §11)
- [O] "Do not send the statement directly to an LLM... Fuzzy and semantic matching are the main things we are looking at in this part." (§7)
- [O] If incomplete, "send it anyway and say what is missing". Unclear points: "make a reasonable decision and note it in your README". (§12)

## 2. Inferences

- [I] **The agent is graded on figures, not prose.** "Correct figures and conversations" plus the rule that every amount, date and invoice number must match the database means one wrong number costs more than a stiff sentence. So numbers come from code, and a validator checks every outgoing email.
- [I] **The drafts and the part-paid invoice are traps.** A balance answer for Kestrel must not list INV-1006; one for Harbour must quote $4,000 for INV-1023, not $6,000. Matching must use `balance_due`, not `total`.
- [I] **Formatting is part of correctness.** The reference answer uses lakh grouping (₹1,18,000.00), "19 September 2026" dates, and only Indian rails for an INR customer.
- [I] **The sample statement is a tour of the traps the hidden one will remix:** four invoice-reference formats, abbreviated payers (PKG, TECH, HOSP, CLINIC), a TDS short payment, a partial payment, one payment for three invoices, an unknown payer, an unknown payer with an exact amount, debits and bank interest.
- [I] **`invoice_date ≤ txn_date` is the strongest cheap filter.** It alone separates INV-1004 from INV-1005, INV-1024 from INV-1025, INV-1007 from INV-1008 and INV-1026 from INV-1027 in the sample. "A payment's date should make sense against the invoice date" (§7) points at it.
- [I] **Precision beats recall.** With "wrong matches cost more", a suggestion backed by one signal (an amount with no known payer, or a name with no amount relation) should be withheld.
- [I] **The hidden tests will include** a dispute, an extension request, a legal threat, a question about another company, an unknown sender, a "we paid" claim, a promise to pay, and probably a prompt-injection attempt. These follow from the policy table in §6 and the bonus list in §8.
- [I] **"An approved payment updates invoice and agent" is the end-to-end check** (§11): approve → balance drops → invoice paid → no more reminders → the agent's next answer omits it.
- [I] **Graders may have mail already in the inbox they point the app at.** The poller must start from the newest message, not process history.
- [I] Expected answers for the 14 sample rows (hand-matched against `invoices.json`):

| # | Narration | Amount | Expected |
|---|---|---|---|
| 1 | IMPS/KESTREL FOODS/INV 1004 | ₹59,000 | INV-1004, full |
| 2 | UPI/ORBIS PKG/PART PAYMENT | ₹2,00,000 | INV-1013, partial, leave ₹2,72,000 open |
| 3 | RTGS CR-QUILLON TECH PVT LTD | ₹3,24,000 | INV-1007, TDS close |
| 4 | SEPA CR NORDLYS RETAIL GMBH RE 1024 | €9,200 | INV-1024, full |
| 5 | SWIFT CR HARBOUR ANALYTICS INC INV1021 | $12,500 | INV-1021, full |
| 6 | NEFT CR-BRIGHTLINE LOGISTICS PVT LTD-INV-1002 | ₹2,36,000 | INV-1002, full (given in brief) |
| 7 | NEFT CR-REDWOOD CLINIC | ₹59,000 | INV-1016, full |
| 8 | NEFT DR-OFFICE RENT OCT | debit | Ignored |
| 9 | SWIFT CR THORNFIELD MEDIA LTD | £7,350.50 | INV-1026, full |
| 10 | NEFT CR-SAFFRON PEAK HOSP-OCT DUES | ₹1,94,700 | INV-1010 + 1011 + 1012 |
| 11 | SWIFT DR SOFTWARE VENDOR | debit | Ignored |
| 12 | IMPS/R K SHARMA/CLINIC DUES | ₹88,500 | No suggestion; INV-1017 named as a possible candidate |
| 13 | NEFT CR-MAPLE RETAIL SERVICES | ₹12,750 | No match (given in brief) |
| 14 | INT.PD:01-10-2026 TO 31-10-2026 | ₹431.22 | No match: bank interest |

## 3. Unknowns and decisions

| # | Unknown | Decision |
|---|---|---|
| U1 | Row 12: suggest INV-1017 or abstain? | Abstain. Show "payer not recognised" and name INV-1017 as a possible candidate in the reason. A wrong suggestion costs more than a miss. |
| U2 | How is the hidden statement scored? Does a low-score suggestion count as wrong? | Assume any suggestion counts. Suggest only with two independent signals. |
| U3 | TDS base when there is a discount (INV-1012, INV-1017) | Accept 10% of subtotal (the brief's wording) and 10% of subtotal minus discount (Indian practice). The reason says which. |
| U4 | Does "LLM classifies and drafts" require free LLM prose? | The LLM classifies, extracts, and writes a short opening with no facts. Figures come from templates. |
| U5 | Do balance answers include invoices not yet due? | Yes, labelled "not yet due". "Only sent, unpaid invoices" (§6) includes them. |
| U6 | One reminder per invoice or per customer? | One email and one thread per customer, listing every overdue invoice. |
| U7 | Are reminders sent automatically? | Manual with a preview. A scheduled mode was planned and not built. Inbox reading is automatic. |
| U8 | Does Reset keep an edited customer email? | A checkbox in the Reset dialog, default "keep". |
| U9 | Can "Close invoice (TDS deducted)" be chosen for any shortfall? | Yes, the person chooses (§7). The default follows the evidence and a warning shows when the shortfall is not the TDS amount. |
| U10 | Short payment from an international customer | No TDS. Shown as a possible bank-charge shortfall; default is to leave the balance open. |
| U11 | A recognised payer paying in another currency | No match, payer named in the reason. Never converted. |
| U12 | Two unreferenced payments that fit the same invoices | Oldest due date first, score capped, alternative named. |
| U13 | Payment larger than any explanation | Allocate up to the balance; the rest stays unallocated on the row. |
| U14 | What does "today" mean? | The current date in Asia/Kolkata. Tests inject a clock. |

## 4. Requirements checklist

| ID | Requirement (source) | Feature | Test |
|---|---|---|---|
| R1 | Separate front end, API only (§4) | `frontend/` Vite SPA, one API client | Build has no secret; grep in CI script |
| R2 | Pages: organization, customers, invoices, collections, reconciliation (§4) | Five routes | Manual click-through |
| R3 | Back end split into routes, logic, DB access, outside services (§4) | `api/`, `services/`, `domain/`, `repositories/`, `integrations/` | Import-direction test |
| R4 | API documented in README (§4) | README table + `/docs` | Fresh-clone test |
| R5 | All data in NoSQL (§4) | MongoDB 7 | API tests |
| R6 | Seed from the data files (§4) | `scripts/seed.py` | `test_seed` |
| R7 | No secrets committed, `.env.example` (§4) | pydantic-settings, `.gitignore` | Startup test, history scan |
| R8 | Unsafe input, cross-customer data (§4) | Strict schemas, context builder, validator | `test_context_isolation`, `test_validation_api` |
| R9 | Other security concerns (§4) | Auth, CORS, rate limits, upload limits, loop guards | `test_security` |
| R10 | Show organization (§5) | Organization page | `test_organization_api` |
| R11 | Show customers (§5) | Customers page | `test_customers_api` |
| R12 | Invoices with overdue flag and unpaid amount (§5) | Invoices page, computed fields | `test_overdue` (17 on 1 Dec 2026) |
| R13 | Edit a customer's email (§5) | Inline edit, `PATCH /customers/{id}` | `test_customer_email_edit` |
| R14 | Reset demo data (§5) | `POST /admin/reset` | `test_reset` |
| R15 | SMTP reminders with correct number, amount, due date (§6) | Reminder service + template | `test_reminder_template`, live test |
| R16 | Read replies by IMAP automatically (§6) | Background poller | `test_inbox_processing` |
| R17 | Check inbox now (§6) | Button, `POST /collections/inbox/check` | API test |
| R18 | Reply attached to the right customer and conversation (§6) | Thread resolver | `test_thread_resolution` |
| R19 | LLM answer with org details and that customer's invoices (§6) | Context builder, provider chain | `test_agent_pipeline` |
| R20 | Every amount, date, invoice number matches the DB (§6) | Draft validator | `test_validator` |
| R21 | Show each conversation (§6) | Conversation view | Manual |
| R22 | Needs attention list with edit and send (§6) | Review items | `test_needs_attention_api` |
| R23 | Balance, invoices, how to pay → auto-answer with sent, unpaid invoices only (§6) | Routing + templates | `test_policy_balance` |
| R24 | Paid or will pay → acknowledge and note, never mark paid (§6) | Claim/promise storage | `test_policy_paid_claim`, `test_policy_promise` |
| R25 | More time, dispute, legal → agree to nothing, Needs attention (§6) | Routing + keyword net | `test_policy_escalations` |
| R26 | Other company, unknown sender → share nothing, Needs attention (§6) | Resolver + routing | `test_policy_isolation` |
| R27 | Upload a CSV in the sample format (§7) | Upload endpoint, strict parser | `test_statement_parser` |
| R28 | Match on payer, amount, currency, dates (§7) | Matcher | Golden + generated tests |
| R29 | Suggestion with score and one-line reason, or no match (§7) | Matcher output | Golden tests |
| R30 | Approve, reject, choose; nothing applied before approval (§7) | Row decisions | `test_reconciliation_api` |
| R31 | Close invoice (TDS deducted) or Leave balance open (§7) | Shortfall action | `test_tds_close`, `test_leave_open` |
| R32 | Approval reduces balance; zero → paid; agent stops chasing (§7) | Payment service | `test_end_to_end_stop_chasing` |
| R33 | Local algorithms; statement never sent to an LLM (§7) | Pure matcher module | Module has no LLM import |
| R34 | Bonus: payment email linked to its bank row (§8) | Payment claims as evidence | `test_claim_linking` |
| R35 | Bonus: one payment for several invoices, split on approval (§8) | Subset hypotheses, allocations | Golden row 10, `test_split_approval` |
| R36 | Bonus: out-of-office and bounces recognised (§8) | Mail pre-filter | `test_auto_reply_detection` |
| R37 | README runs end to end (§10) | README | Fresh-clone test |
| R38 | `explanation.pdf`, 2–3 pages, repo root (§10) | PDF | Page count |
| R39 | Video, 2.5–3 minutes (§10) | Script in `docs/` | — |
| R40 | `data/` in the repo, used as given (§3) | `data/` | Seed reads it unmodified |
| R41 | Decisions and an honest account of what is missing (§11, §12) | README + `docs/DECISIONS.md` | — |
