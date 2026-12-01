# Technical design

## 1. Architecture

```mermaid
flowchart LR
  FE["frontend/ (React SPA)"] -- "REST /api/v1 + bearer token" --> R

  subgraph BE["backend/ (FastAPI)"]
    R["api/routes<br/>HTTP only"] --> S["services<br/>business rules"]
    S --> D["domain<br/>pure logic: money, overdue,<br/>matching, agent templates + validator"]
    S --> REPO["repositories<br/>every Mongo query"]
    S --> INT["integrations<br/>smtp, imap, llm"]
    J["jobs/poller<br/>inbox every 60 s"] --> S
  end

  REPO --> DB[("MongoDB 7")]
  INT --> MAIL["Mail server<br/>SMTP / IMAP"]
  INT --> LLM["LLM API<br/>Gemini → Groq → Fake"]
```

Rules of the split:

- `api/routes` parses the request, calls one service function and returns a schema. No business rule lives there.
- `services` orchestrates: it loads through repositories, decides through `domain`, and acts through `integrations`.
- `domain` is pure Python with no I/O. The matcher, the money and date formatting, the overdue rule, the email templates and the draft validator are all here, so they are tested with plain fixtures.
- `repositories` is the only package that imports `pymongo`. A request body never becomes a query; queries are built from typed arguments.
- `integrations` is the only package that opens a socket to the outside.
- The front end has one API client and one environment variable, `VITE_API_BASE_URL`.

## 2. Stack

| Choice | One-line reason |
|---|---|
| FastAPI + Pydantic v2 | Typed request and response models, and `/docs` documents the API for free. |
| Python 3.12+ | rapidfuzz and scikit-learn live here, so one back-end language covers the matcher and the API. |
| PyMongo async API | The official driver; explicit repositories keep customer scoping visible in code. No ODM. |
| MongoDB 7, single-node replica set in docker-compose | The brief prefers MongoDB; a replica set gives transactions for payment application. |
| React + Vite + TypeScript (strict), TanStack Query, React Router, Tailwind | A static SPA makes "the front end holds no secret" obvious; Next.js server code would blur it. |
| `httpx` for LLM calls | Two small REST adapters instead of two SDKs. The model ID comes from env. |
| `imap-tools`, stdlib `smtplib` | Small and synchronous; run in a worker thread. |
| rapidfuzz + scikit-learn `TfidfVectorizer` | The two matching techniques the design uses (section 7). |

## 3. MongoDB

Money is stored as `Decimal128` and handled as `Decimal`; the API sends it as a decimal string. Dates are stored as ISO `YYYY-MM-DD` strings (calendar dates have no timezone); timestamps are UTC datetimes.

| Collection | Shape | Indexes |
|---|---|---|
| `organization` | The one seeded document from `organization.json`. | — |
| `customers` | `_id` = customer_id, name, contact_name, `contact_email` (lowercase), `original_email`, phone, city, country, currency, `email_status` (`ok` / `bouncing`) | `contact_email` unique |
| `invoices` | `_id` = invoice_number, customer_id, customer_name, po_number, invoice_date, due_date, payment_terms, currency, line_items[], subtotal, discount, tax_name, tax, total, amount_paid, `tds_deducted`, balance_due, status, `last_reminder_at`, `promised_date` | `(customer_id, status)` |
| `conversations` | customer_id (null for unknown senders), subject, `thread_token`, status (`open` / `needs_attention`), last_message_at | `thread_token` unique, `customer_id` |
| `messages` | conversation_id, direction (`in` / `out`), kind (`reminder`, `customer`, `agent_reply`, `human_reply`, `auto_reply`, `bounce`), `message_id`, in_reply_to, references[], from_addr, to_addr, subject, body_text, sent_at, classification | `message_id` unique, `(conversation_id, sent_at)` |
| `review_items` | conversation_id, customer_id, inbound_message_id, reason, reason_detail, draft_text, validation_errors[], status (`open` / `sent` / `dismissed`) | `status` |
| `payment_claims` | customer_id, invoice_numbers[], reference, claimed_date, message_id, conversation_id, excerpt | `reference` |
| `bank_statements` | filename, uploaded_at, row_count | — |
| `statement_rows` | statement_id, line_no, txn_date, narration, reference, amount, direction, currency, `fingerprint`, state, kind, suggestion, reason, linked_claim, applied[] | `statement_id`, `fingerprint` |
| `payments` | statement_row_id, invoice_number, customer_id, amount, tds_amount, currency, txn_date, applied_at | `(statement_row_id, invoice_number)` unique, `invoice_number` |
| `audit_log` | at, actor, action, entity, entity_id, details (no email bodies) | `at` |
| `mail_state` | `_id` = mailbox, uidvalidity, last_uid, last_poll_at, last_error | — |

### Invariants

1. `balance_due = total − amount_paid − tds_deducted`, and it is never negative.
2. `status == "paid"` exactly when a non-draft invoice has `balance_due == 0`.
3. Overdue is computed, never stored: `status == "sent"` and `balance_due > 0` and `due_date < today` (Asia/Kolkata).
4. A draft invoice never appears in an email, an LLM context or a match candidate list.
5. A Message-ID is stored once (unique index), so a message is processed once.
6. A statement row is applied at most once: approval is an atomic `pending → approved` transition inside the same transaction that writes the payments and updates the invoices.
7. `amount_paid` only ever holds cash received. TDS written off is held separately in `tds_deducted`.

## 4. API

Base path `/api/v1`. Every route except `GET /health` and `POST /auth/login` needs `Authorization: Bearer <token>`. Money fields are decimal strings (`"59000.00"`), dates are `YYYY-MM-DD`, timestamps are ISO 8601 UTC. Errors are `{"detail": "..."}`. The live reference is FastAPI's `/docs`.

### Auth and admin

| Method and path | Request | Response |
|---|---|---|
| `POST /auth/login` | `{password}` | `{token, expires_at}` |
| `POST /admin/reset` | `{keep_emails: bool}` | `{customers: int, invoices: int}` |
| `GET /health` | — | `{status: "ok"}` |

### Part A

| Method and path | Request | Response |
|---|---|---|
| `GET /organization` | — | The organization document. |
| `GET /customers` | — | `Customer[]` |
| `GET /customers/{customer_id}` | — | `Customer` |
| `PATCH /customers/{customer_id}` | `{contact_email}` | `Customer` |
| `GET /invoices` | query: `customer_id?`, `status?`, `overdue?` | `Invoice[]` |
| `GET /invoices/{invoice_number}` | — | `Invoice` |

```
Customer = { customer_id, name, contact_name, contact_email, phone, city, country, currency,
             email_is_placeholder: bool, email_status: "ok"|"bouncing",
             open_balance: money, open_invoice_count: int, overdue_count: int }

Invoice  = { invoice_number, customer_id, customer_name, po_number|null, invoice_date, due_date,
             payment_terms, currency, line_items: [{description, quantity, unit_price, amount}],
             subtotal, discount, tax_name, tax, total, amount_paid, tds_deducted, balance_due,
             status: "draft"|"sent"|"paid", is_overdue: bool, days_overdue: int,
             promised_date|null, last_reminder_at|null }
```

### Part B

| Method and path | Request | Response |
|---|---|---|
| `POST /collections/reminders/preview` | — | `{customers: ReminderPreview[]}` |
| `POST /collections/reminders/send` | `{customer_ids: string[]}` | `{sent: [{customer_id, conversation_id}], skipped: [{customer_id, reason}]}` |
| `POST /collections/inbox/check` | — | `{fetched, auto_replied, needs_attention, ignored}` |
| `GET /collections/status` | — | `{mail_configured, llm_provider, poll_seconds, last_poll_at|null, last_error|null, today}` |
| `GET /conversations` | — | `ConversationSummary[]` |
| `GET /conversations/{id}` | — | `ConversationSummary & {messages: Message[]}` |
| `GET /needs-attention` | query: `status?` (default `open`) | `ReviewItem[]` |
| `PATCH /needs-attention/{id}` | `{draft_text}` | `ReviewItem` |
| `POST /needs-attention/{id}/send` | `{draft_text, override_validation: bool}` | `ReviewItem`, or 422 `{detail, validation_errors[]}` |
| `POST /needs-attention/{id}/dismiss` | — | `ReviewItem` |

```
ReminderPreview     = { customer_id, customer_name, contact_email, currency, sendable: bool,
                        skip_reason|null, invoices: [{invoice_number, balance_due, due_date, days_overdue}],
                        total: money, subject, body }
ConversationSummary = { id, customer_id|null, customer_name|null, subject, status,
                        last_message_at, message_count, open_review_items: int }
Message             = { id, direction: "in"|"out", kind, from_addr, to_addr, subject, body_text,
                        sent_at, intent|null }
ReviewItem          = { id, conversation_id, customer_id|null, customer_name|null, reason, reason_detail,
                        inbound: {from_addr, subject, body_text, received_at}|null,
                        draft_text, validation_errors: string[], status, created_at }
```

### Part C

| Method and path | Request | Response |
|---|---|---|
| `POST /reconciliation/statements` | multipart `file` | `Statement` |
| `GET /reconciliation/statements` | — | `[{id, filename, uploaded_at, row_count, pending_count}]` |
| `GET /reconciliation/statements/{id}` | — | `Statement` |
| `GET /reconciliation/rows/{id}/candidates` | — | `Candidate[]` |
| `POST /reconciliation/rows/{id}/approve` | `{allocations: [{invoice_number, amount, shortfall_action}]}` | `Row` |
| `POST /reconciliation/rows/{id}/reject` | — | `Row` |

```
Statement  = { id, filename, uploaded_at, rows: Row[] }
Row        = { id, line_no, txn_date, narration, reference, amount: money, direction: "credit"|"debit",
               currency, state: "pending"|"approved"|"rejected"|"ignored",
               kind: "full"|"tds"|"partial"|"multi"|"none"|"non_customer"|"debit"|"duplicate",
               suggestion: Suggestion|null, reason: string,
               linked_claim: {conversation_id, excerpt, received_at}|null,
               applied: [{invoice_number, amount, tds_amount}] }
Suggestion = { customer_id, customer_name, score: int, band: "strong"|"likely"|"weak",
               allocations: [{invoice_number, amount, balance_due, shortfall,
                              shortfall_action: "close_tds"|"leave_open"|null}] }
Candidate  = { invoice_number, customer_id, customer_name, invoice_date, due_date,
               balance_due, tds_amount|null }
```

`shortfall_action` is required when `amount < balance_due` and is ignored otherwise.

## 5. Collections agent pipeline

This follows Figure 3 of the brief. Steps 3, 4, 7, 8 and 9 are code; only step 6 is the LLM.

1. **Poll.** Fetch IMAP messages with UID above `mail_state.last_uid`, without marking them read. One lock serialises the 60-second poller and the **Check inbox now** button. On first run and after Reset, `last_uid` is set to the mailbox's highest UID so old mail is never processed. The spam folder (found by its `\Junk` flag) is read the same way with its own position, and only delivery failures and mail from a customer's exact address are taken from it.
2. **Dedupe.** Insert into `messages`; a duplicate Message-ID hits the unique index and is skipped.
3. **Pre-filter.**
   - From the organization's own address → dropped (loop guard).
   - Bounce (`multipart/report` with `delivery-status`, a `mailer-daemon` or `postmaster` sender, or a null return path) → stored as `bounce`, and a Needs attention item is raised. No reply. The contact is marked `bouncing` only when the bounce refers to a Message-ID we sent, because anyone can send mail shaped like a bounce.
   - Auto-reply (`Auto-Submitted` other than `no`, `X-Autoreply`, `X-Autorespond`, `Precedence: bulk/junk/list/auto_reply`, or an out-of-office subject) → stored as `auto_reply`. No reply. (RFC 3834.)
4. **Resolve.** The customer is found by exact lowercased sender address, never by display name. The conversation is found by `In-Reply-To` / `References` against stored outbound Message-IDs, then by the subject token (`[AC-XXXXXX]`), then the customer's most recent conversation, else a new one. An unknown sender, or a known sender replying on another customer's thread, goes to Needs attention with no customer data loaded. So does mail from a customer's address that the receiving server marked as failing SPF, DKIM or DMARC (`Authentication-Results`): it is stored but not classified, and no claim or promise is recorded from it.
5. **Context.** `build_context(customer_id)` returns the organization's details, bank details and policies, today's date, and this customer's `sent` invoices with a balance. Nothing else can reach the prompt because nothing else is loaded.
6. **Classify.** The LLM returns strict JSON: `intents[]`, `confidence`, `mentioned_invoice_numbers[]`, `promised_date`, `payment_reference`, `mentions_other_company`, and `opening` (one or two sentences of greeting or acknowledgement). The email body sits in a delimited block that the system prompt marks as data. The model has no tools.
7. **Route.** Auto-reply needs all of: every intent on the whitelist (balance or invoice query, how to pay, TDS query, paid claim, promise to pay, thanks); confidence ≥ 0.75; no invoice number outside this customer's set; `mentions_other_company` false; no hit in the keyword net (legal, lawyer, court, dispute, extension, instalment, waive, discount, more time, …); fewer than 20 automatic replies on this conversation in 24 hours. A promised date in the past or more than 30 days ahead also goes to a person and pauses nothing. Otherwise Needs attention with a holding draft.
8. **Draft.** A template per intent renders every figure from the database: lakh grouping for INR (₹1,18,000.00), `19 September 2026` dates, payment rails by currency. The LLM's `opening` is used only if it contains no digit, currency symbol, invoice number or commitment phrase, and does not say that something will follow later; otherwise a stock opening replaces it. A balance answer adds one sentence when the customer has already said an invoice was paid; the invoice stays listed.
9. **Validate.** Applied to every outgoing email, including ones a person edited:
   - every invoice number is one of this customer's `sent` invoices with a balance (or one the customer named in a paid claim);
   - every amount, in the customer's currency, equals a balance, a total, a subtotal, a TDS figure, a TDS-adjusted balance, or the sum of the listed balances;
   - every date is an invoice date or due date of this customer, today, or a date the customer stated;
   - an account number, IFSC or SWIFT code, if present, is the organization's;
   - no other customer's name or email appears;
   - no commitment phrase appears ("extension granted", "we agree", "waive", "marked as paid").

   A failure moves the email to Needs attention with the errors listed. A person may send anyway; that is audited.
10. **Send and save.** Plain text over SMTP with `Message-ID`, `In-Reply-To` and `References`, then stored in the conversation.

**Providers.** `app/integrations/llm.py` has `GeminiClassifier` and `GroqClassifier`, which call REST with JSON-schema output, and `FakeClassifier`, which is rule-based and needs no key. `classify` tries each in the order given by `LLM_PROVIDERS` on timeout, 429, 5xx or invalid JSON. If all fail the email goes to Needs attention as `llm_unavailable`.

**Reminders** use no LLM. One email per customer lists each overdue invoice. An invoice is skipped when it was reminded within `REMINDER_COOLDOWN_DAYS` or has a promised date in the future. A customer is skipped when the address is an `example.com` placeholder, is bouncing, or the customer has an open dispute or legal item.

## 6. Why the agent is built this way

The brief makes every amount, date and invoice number match the database. A model that writes numbers will, sooner or later, write a wrong one. So the model is given the two jobs it is good at, reading intent and writing a sentence of prose, and code does the rest. Three layers back each other up: the context builder limits what the model can see, the templates produce the facts, and the validator checks the final text regardless of who wrote it.

LLM confidence is poorly calibrated, so the 0.75 threshold is not what keeps the agent safe. The whitelist, the keyword net and the validator are.

## 7. Reconciliation matcher

The matcher is `app/domain/matching`, pure and deterministic. It is never given an LLM. It takes statement lines, open invoices, customers and payment claims, and returns one result per line.

### Steps, in order

1. **Classify the row.** A debit is ignored. A credit whose narration matches an interest or bank-charge pattern (`INT.PD`, `INTEREST`, `CHGS`, `CHARGES`, `REVERSAL`) is labelled a non-customer credit.
2. **Extract references before cleaning.** Invoice numbers in the forms `INV-1002`, `INV 1004`, `INV1021`, `INV#1004`, `INVOICE NO 1004`, `RE 1024`, and a bare four-digit number only if that invoice exists. Digits inside dates are skipped. PO numbers (`QT-0107`) are matched against `po_number`.
3. **Clean the narration.** Remove the transfer method and CR/DR, legal suffixes (PVT, LTD, LLP, GMBH, INC…), and noise words (PAYMENT, DUES, month names). `PART` and `ADV` are kept as a partial-payment hint before removal.
4. **Hard filters.** Candidates are `sent` invoices with a balance, in the row's currency, dated on or before the payment. Currency is never converted.
5. **Score the payer.** `max(ratio, token_sort_ratio, 100 × TF-IDF cosine)` on cleaned strings, then **gated on the customer's distinctive first word**: a narration token must equal it, score ≥ 85 against it, be a prefix of it of four or more letters, or be a same-first-letter subsequence of three or more letters. Without that, the score is capped at 50 and the payer is "not recognised". The same token rule lets PKG match PACKAGING and HOSP match HOSPITALITY without a dictionary.
6. **Build hypotheses.** Each single candidate invoice, and, for a recognised payer only, each combination of 2 to 4 of that customer's candidates.
7. **Add evidence points.**

   | Evidence | Points |
   |---|---|
   | Invoice number in narration names this invoice | +8 |
   | PO number in narration is this invoice's | +7 |
   | Narration names a different invoice | −3 |
   | Amount equals the balance | +5, and +1.5 if no other open invoice in that currency has that balance |
   | Amount equals balance minus TDS (customer in India; either base) | +4 |
   | Amount equals the sum of k balances of one customer | +4 − 0.5 × (k − 2) |
   | Amount below the balance, no exact relation (partial) | 0, +1 with a PART/ADV hint |
   | Amount above the balance | −5 |
   | Payer score ≥ 90 / 75–89 / 60–74 / 34–59 / below 34 | +6 / +4 / +1.5 / −2 / −4 |
   | A customer's "we paid" email quotes this row's reference, or names this invoice | +3 |

8. **Convert to a score.** `score = 99 × σ((points − 6) / 2.5)`, then caps: 55 when a different hypothesis is within 1.5 points, 75 for a partial payment, 75 for an amount slightly above the balance, 75 when the invoice is named but a word of the payer contradicts the customer, 88 for a combination.
9. **Abstain.** No suggestion when the score is below 50, or when the payer is not recognised and no invoice or PO number was found. A payer that shares a customer's first word but has a word that contradicts the name (KESTREL LOGISTICS for Kestrel Foods) counts as not recognised here. In both cases the reason names every invoice with that exact amount so the reviewer can pick one by hand. An unmatched line with the same date, reference and amount as a matched line is called a duplicate of it.
10. **Resolve across rows.** Take rows by descending score and accept each suggestion against the invoices' remaining balances. A row whose invoice has been used up is re-scored against what is left. Equal candidates go oldest due date first, with the alternative named in the reason.
11. **Write the reason** from the evidence list, in one line.

Bands: 85 and above Strong, 60–84 Likely, 50–59 Weak.

### As built: differences from the steps above

The generated tests moved a few numbers. The code in `app/domain/matching/scoring.py` is the reference; the differences are:

- Known abbreviations (PKG, HOSP, TECH and similar) are expanded before the payer is scored.
- A partial payment scores +1, and +2 with a PART/ADV hint. An amount above the balance is an exclusion, not a penalty.
- The highest score shown is 98.
- The uniqueness bonus counts only invoices that pass the date filter.
- A narration that names an `INV-` number that does not exist counts as a conflicting reference.
- There are more caps than the three listed, all of which lower a score when a second reading of the row is plausible. The ambiguous cap of 55 is the one that matters: every miss in the generated set is a capped row that names the alternative.
- The cross-row pass only runs when two rows want the same invoice.
- Not built: combinations where each invoice is paid net of TDS, and due-date proximity as evidence.

### Why these algorithms

The brief lists six techniques and asks which fit. They were compared on the nine customer names against the sample narrations (stdlib re-implementations; see `tests/` for the checks that now run against rapidfuzz and scikit-learn).

| Technique | Finding on this data | Use |
|---|---|---|
| **Cleaning the narration** | Before cleaning every metric misranks something (Jaro-Winkler puts Thornfield above Kestrel for "IMPS/KESTREL FOODS/INV 1004"). After it, every character metric ranks the true customer first. | The step that matters most. |
| **Levenshtein / Indel ratio** | True customer 75–100, runner-up at most 45. Handles CLINIC vs CLINICS (97). Weak on abbreviations. | Part of the payer score. |
| **token_sort_ratio** | Same as ratio but ignores word order. | Part of the payer score. |
| **Char n-gram TF-IDF** | Widest gap between the true customer and everyone else (runner-up ≤ 13). IDF discounts n-grams many names share. "MAPLE RETAIL" scores only 29 against Nordlys Retail. | Part of the payer score; it carries the low false-positive rate. |
| **token_set_ratio** | Returns 100 whenever one string's words are a subset of the other's, and gives "MAPLE RETAIL SERVICES" its highest score of any metric (60, against Nordlys). | Rejected as a scorer. |
| **Jaro-Winkler** | Good on prefixes (PKG, TECH: 92–94) but unrelated strings still score 56–68, and it picks Brightline for Maple. | Rejected for whole strings; the prefix idea survives in the token rule. |
| **Jaccard on words** | CLINIC ≠ CLINICS and PKG ≠ PACKAGING score 0–33. | Rejected; the first-word gate is a fuzzy version of it. |
| **Sentence embeddings** | Invented brand names (Quillon, Nordlys) carry no meaning for a language model, while "retail" is close to "retail", which is exactly the Maple trap. About 500 MB of dependencies for nine names, and a model download on the grader's machine. | Rejected. |

The scoring follows Fellegi-Sunter record linkage: each field adds a weight, and totals fall into match, review or non-match zones. The weights are set by hand because there is no labelled data, so **the scores are ordinal, not probabilities**.

A greedy pass with remaining-balance capacity was chosen over the Hungarian algorithm because it also handles one receipt covering several invoices, and each step can be explained to a reviewer.

Two rules come straight from "wrong matches cost more": an amount alone never produces a suggestion, and a name alone never produces one either.

### Applying a payment

`approve` takes `allocations: [{invoice_number, amount, shortfall_action}]`. Checks: the row is `pending` and a credit; each invoice is `sent`, in the row's currency, with `amount ≤ balance_due`; the amounts sum to no more than the receipt; `close_tds` is allowed only for a customer in India and a shortfall no larger than the TDS on the invoice (plus ₹1 for rounding). In one transaction the row moves to `approved`, one `payments` document is written per allocation, and each invoice's `amount_paid` rises by the amount. With `close_tds`, `tds_deducted` rises by the remaining balance. An invoice at zero balance becomes `paid`. Suggestions are not stored: pending rows are matched against current balances each time the statement is read, and the suggestion shown at approval is saved with the row.

A row with the same fingerprint (date, narration, reference, amount, currency) as one already approved is marked `duplicate` on upload and cannot be approved. If the same statement was uploaded twice before anything was approved, the check runs again inside the approval transaction, so the second copy of a row is refused.

## 8. Security

| Risk | Control |
|---|---|
| Leaked secrets | Settings come from env through pydantic-settings; `.env` is git-ignored; `.env.example` holds placeholders. The back end refuses to start with a missing or placeholder `ADMIN_PASSWORD`. The front end receives only the API URL. |
| Open API | Login exchanges the admin password for an HMAC-signed token valid for 12 hours. Constant-time comparison. Every route except health and login requires it. |
| Unsafe input | Pydantic models with `extra="forbid"`; path parameters constrained by regex (`^INV-\d{4}$`, `^C\d{3}$`, 24-hex ids). |
| Mongo operator injection | Request bodies never reach a query. Repositories take typed scalars only. |
| Malicious upload | 1 MB cap, the six named columns required (any case or order, other columns ignored), strict date and decimal parsing, 2,000-row cap, UTF-8 only. The file is parsed, never executed or stored on disk. |
| Cross-origin calls | CORS allow-list from `CORS_ORIGINS`. |
| Abuse and cost | Rate limits on login, inbox check, reminder send, reset and upload. One LLM call per inbound email. |
| One customer seeing another's data | The context builder loads one customer by id; the validator rejects any other customer's name, email or invoice number; unknown senders get no reply; sender and thread must agree. |
| Prompt injection | The email body is delimited and declared as data; the model has no tools and returns schema-bound JSON; routing is code; the keyword net and validator do not depend on the model. A hijacked model can at worst misclassify, which sends the email to a person or produces a template answer about the sender's own invoices. |
| Sender spoofing | Customers are matched on the exact address, never a display name. Mail from a customer's address that fails SPF, DKIM or DMARC at the receiving server is held for a person. A server that reports no result is trusted; that is listed under limitations. |
| HTML and script in email | Only the plain-text part is stored and shown; HTML-only mail is reduced to text. React escapes on render; outbound mail is plain text. |
| PII in logs | Logs carry ids, intents and outcomes. No bodies, addresses or keys. |
| Auto-reply loops | Own-address guard, RFC 3834 header checks, and a cap of 20 automatic replies per conversation per 24 hours. |
| Emailing strangers | The agent never auto-replies to an unknown sender and never sends to an `example.com` placeholder. |
| Exposed database | MongoDB is published on `127.0.0.1` only. |

## 9. Testing

| Layer | What it covers |
|---|---|
| Unit | Money formatting (₹1,18,000.00, £7,350.50, $4,000.00), date formatting, the overdue rule (17 overdue on 1 December 2026), narration cleaning, reference extraction, payer scoring and the first-word gate, templates, the validator, the routing matrix (one test per policy row), context isolation, out-of-office and bounce detection, the CSV parser. |
| Golden | The 14 rows of the sample statement, written before the matcher. |
| Generated | Statements built from every open invoice with varied payer forms, reference forms and amount kinds, plus traps: decoy payers sharing a generic word, exact amounts from unknown payers, payments dated before the invoice, currency mismatches, amounts of paid and draft invoices, duplicate rows, two rows competing for one invoice. Asserts zero wrong matches at score ≥ 60 (1,256 lines at the time of writing). |
| API | Against a real MongoDB test database: auth, validation errors, email edit, reset, upload, approve → balance → paid → gone from the reminder preview, double approval refused, TDS close, split approval. |
| Static | `mypy --strict`, `ruff`, `tsc --noEmit`, `oxlint`. |
