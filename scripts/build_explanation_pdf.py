"""Builds explanation.pdf. Run: uv run --with reportlab python scripts/build_explanation_pdf.py"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONTS = Path("/System/Library/Fonts/Supplemental")
pdfmetrics.registerFont(TTFont("Body", FONTS / "Arial.ttf"))
pdfmetrics.registerFont(TTFont("Body-Bold", FONTS / "Arial Bold.ttf"))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold")

INK = colors.HexColor("#18181b")
MUTED = colors.HexColor("#52525b")
RULE = colors.HexColor("#d4d4d8")
ACCENT = colors.HexColor("#0f766e")

body = ParagraphStyle("body", fontName="Body", fontSize=9, leading=12.4, textColor=INK,
                      alignment=TA_LEFT, spaceAfter=4)
small = ParagraphStyle("small", parent=body, fontSize=8, leading=10.4, spaceAfter=0)
bullet = ParagraphStyle("bullet", parent=body, leftIndent=10, bulletIndent=1, spaceAfter=2)
h1 = ParagraphStyle("h1", fontName="Body-Bold", fontSize=15, leading=18, textColor=INK, spaceAfter=2)
sub = ParagraphStyle("sub", parent=body, textColor=MUTED, spaceAfter=6)
h2 = ParagraphStyle("h2", fontName="Body-Bold", fontSize=10.5, leading=13, textColor=ACCENT,
                    spaceBefore=7, spaceAfter=3)


def p(text: str) -> Paragraph:
    return Paragraph(text, body)


def bullets(items: list[str]) -> list[Paragraph]:
    return [Paragraph(item, bullet, bulletText="•") for item in items]


def table(rows: list[list[str]], widths: list[float]) -> Table:
    data = [[Paragraph(f"<b>{c}</b>" if i == 0 else c, small) for c in row]
            for i, row in enumerate(rows)]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f4f4f5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


story = [
    Paragraph("AcmeCorp Accounts: how it was built", h1),
    Paragraph("Collections agent and bank reconciliation. Sonic AI software engineering intern "
              "assignment. Md Zaid Alam.", sub),

    Paragraph("1. What the app does", h2),
    p("The app chases overdue invoices by email, answers routine customer questions, and matches "
      "bank receipts to invoices. It was built around two sentences in the brief: every amount, "
      "date and invoice number in an email must match the database, and a wrong match costs more "
      "than a missed one. Both lead to the same design: code produces every fact and makes every "
      "decision that can be checked, and a person decides the rest."),

    Paragraph("2. Architecture and stack", h2),
    p("Two separate apps. The front end is a React 19 single-page app (Vite, strict TypeScript, "
      "TanStack Query, Tailwind). It knows one setting, the API URL, and holds no secret. The back "
      "end is FastAPI on Python with Pydantic v2 and MongoDB 7 through the async PyMongo driver."),
    p("The back end has four layers. <b>Routes</b> parse the request and call a service. "
      "<b>Services</b> hold the business rules. <b>Domain</b> code is pure, with no I/O: money, "
      "dates, the matcher and the agent's routing, templates and validator, which is why it can be "
      "tested with over a thousand generated cases in under a second. <b>Repositories</b> are the "
      "only modules that import the database driver, and <b>integrations</b> wrap SMTP, IMAP and "
      "the LLM providers."),
    *bullets([
        "I chose Python and FastAPI because the fuzzy-matching libraries (rapidfuzz, scikit-learn) "
        "are Python, request models are typed, and the API documents itself at /docs.",
        "MongoDB runs as a single-node replica set. Approving a payment updates the statement "
        "row, the payment records and one or more invoices, and a replica set allows a "
        "transaction, so that is all or nothing. Docker Compose starts and initiates it.",
        "Money is Decimal in Python, Decimal128 in MongoDB and a decimal string in JSON. "
        "No float touches an amount. Overdue is computed from today's date in Asia/Kolkata and "
        "never stored.",
        "The front end is a Vite SPA and has no server side of its own, so it can only reach the "
        "back end through the API. That is why I did not use Next.js.",
    ]),

    Paragraph("3. Collections agent", h2),
    p("Reminders use no LLM. A person previews them and sends; each is a template filled from the "
      "database, one email and one thread per customer. Replies are read over IMAP every 60 "
      "seconds or on demand, by UID, and never twice (unique Message-ID). Each inbound email then "
      "goes through these steps, in this order:"),
    table([
        ["Step", "Done by", "What happens"],
        ["Pre-filter", "Code", "Our own address, bounces and out-of-office replies (RFC 3834 "
         "headers, DSN content type) are stored and never answered."],
        ["Resolve", "Code", "Customer by exact sender address. Thread by In-Reply-To/References, "
         "then a token in the subject. Unknown senders, mail that fails SPF/DKIM/DMARC and replies "
         "on another customer's thread go to a person with no customer data loaded."],
        ["Context", "Code", "Only this customer's sent, unpaid invoices and AcmeCorp's own details "
         "are loaded. Nothing else can reach the prompt."],
        ["Classify", "LLM", "Returns strict JSON: intents, confidence, invoice numbers, promised "
         "date, payment reference. Gemini, then Groq, then a rule-based fallback."],
        ["Route", "Code", "Automatic reply only if every intent is on a whitelist (balance, "
         "invoices, how to pay, paid, will pay), confidence is at least 0.75 and a keyword net "
         "finds no dispute, extension or legal wording. A mixed email follows its riskiest part."],
        ["Draft", "Code", "Templates render every figure. The model contributes at most a short "
         "opening, which is dropped if it contains a digit, a currency symbol or a commitment."],
        ["Validate", "Code", "Every invoice number, amount and date in the text must trace to this "
         "customer's records. Applied to human-edited drafts too. A failure goes to Needs attention."],
    ], [20, 15, 139]),
    Spacer(1, 4),
    p("The model reads; it does not write figures or decide. A model that writes numbers will "
      "eventually write a wrong one, and model confidence is poorly calibrated, so the whitelist, "
      "the keyword net and the validator carry the safety, not the 0.75 threshold. A prompt "
      "injection can at worst cause a misclassification, which ends in a template answer about the "
      "sender's own invoices or in the Needs attention queue. \"Paid\" and \"will pay\" emails are "
      "acknowledged and recorded; they never change an invoice."),

    Paragraph("4. Bank reconciliation: the algorithms", h2),
    p("The matcher is deterministic and never calls an LLM. I compared the techniques the brief "
      "lists on the nine customer names and the sample narrations before choosing."),
    table([
        ["Technique", "What I found", "Decision"],
        ["Cleaning the narration", "Stripping NEFT/IMPS/CR, legal suffixes and noise words matters "
         "more than the choice of metric. Before it, every metric misranks something.", "First step"],
        ["Levenshtein (Indel) ratio, token sort ratio", "After cleaning, the true customer scores "
         "75 to 100 and the runner-up at most 45. Handles CLINIC against CLINICS.", "Used"],
        ["Character n-gram TF-IDF", "Widest gap between the right customer and the rest. IDF "
         "discounts fragments many names share: MAPLE RETAIL scores 29 against Nordlys Retail.",
         "Used"],
        ["Token set ratio", "Scores 100 whenever one name's words are a subset of the other's, and "
         "gave Maple its highest wrong score (60).", "Rejected"],
        ["Jaro-Winkler", "Good on prefixes such as PKG and TECH, but unrelated names still score "
         "56 to 68.", "Rejected for whole names"],
        ["Jaccard on words", "CLINIC is not CLINICS and PKG is not PACKAGING.", "Rejected"],
        ["Sentence embeddings", "Invented brand names carry no meaning for an embedding model, "
         "while \"retail\" is close to \"retail\", which is the Maple trap. About 500 MB of "
         "dependencies for nine names.", "Rejected"],
    ], [42, 104, 28]),
    Spacer(1, 4),
    p("The payer score is the best of the three metrics that were kept, and it only counts if the "
      "narration contains the customer's distinctive first word (or an abbreviation of it). "
      "Invoice and PO numbers are extracted before cleaning. Candidates are open invoices in the "
      "receipt's currency dated on or before the payment; currency is never converted."),
    p("Each candidate then collects evidence points, in the manner of Fellegi-Sunter record "
      "linkage: invoice number in the narration +8, PO number +7, amount equals the balance +5, "
      "amount equals the balance less 10% TDS +4 (Indian customers only), amount equals the sum of "
      "2 to 4 of one customer's invoices +4, payer match from +6 down to -4, a different invoice "
      "named -3, a \"we paid\" email quoting the same reference +3. A logistic curve turns points "
      "into a score from 0 to 98, shown with a band and a one-line reason built from the evidence."),
    p("The matcher then holds back where it should. There is no suggestion below 50, and none "
      "when the payer is not recognised and no invoice or PO number is present: an amount alone "
      "is one signal, so R K Sharma's INR 88,500 gets no suggestion even though it equals INV-1017, "
      "and the reason names that invoice for the reviewer. When two readings of a row are equally "
      "good, the score is capped at 55 and the alternative is named. The weights are set by hand, "
      "so the score ranks matches; it is not a probability."),
    p("Nothing is applied until a person approves. Approval runs in one transaction, refuses a "
      "bank line that was already applied, and accepts \"Close invoice (TDS deducted)\" only when "
      "the shortfall is a plausible TDS amount for an Indian customer. TDS is stored apart from "
      "cash received. When the balance reaches zero the invoice becomes paid, and because the "
      "agent reads live balances it stops chasing at once."),

    Paragraph("5. Security", h2),
    *bullets([
        "Secrets live only in .env. The back end will not start with a placeholder admin password. "
        "Login returns a signed token valid for 12 hours; every other route requires it.",
        "Request models reject unknown fields, path parameters are pattern-checked, and no request "
        "body reaches a database query. Uploads are capped at 1 MB and parsed strictly.",
        "One customer cannot see another's data: the context holds one customer, and the validator "
        "rejects any other customer's name, address or invoice number.",
        "Mail is never sent to an unknown sender or a placeholder address. A forged bounce cannot "
        "stop reminders, and a spoofed customer address is held for a person. Rate limits cover "
        "login, sending, inbox checks, uploads and Reset.",
    ]),

    Paragraph("6. How it was tested", h2),
    p("207 back-end tests. The 14 sample rows were written as expected results before the matcher "
      "existed. A generator then builds 1,256 statement lines from every open invoice with varied "
      "payer spellings, reference forms and amounts, plus traps (decoy payers, exact amounts from "
      "strangers, wrong currency, payments dated before the invoice). On that set there are no "
      "wrong matches at a score of 60 or above; the top suggestion is right on 95.9% of lines and "
      "every miss is a capped, ambiguous row that names the alternative. The agent has one test "
      "per policy rule, and the brief's example reply to Arjun is reproduced word for word. API "
      "tests run against a real MongoDB. mypy strict, ruff, strict TypeScript and oxlint are clean."),

    Paragraph("7. What is not done", h2),
    p("The agent was tested live with two Gmail accounts: a balance question and a promise were "
      "answered in the thread, a dispute and a prompt injection were held for a person. A reply "
      "filed as spam led to reading the spam folder for known customers. Bounces were only "
      "tested with captured mail. Scheduled reminders, attachments, "
      "HTML-only mail, currency conversion, overpayments as credit, undoing an approval and "
      "multi-user roles are not built; the README lists every known limit. I used Claude Code "
      "as a pair programmer. The decisions and their reasons are in docs/DECISIONS.md."),
]

doc = SimpleDocTemplate("explanation.pdf", pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                        topMargin=15 * mm, bottomMargin=14 * mm,
                        title="AcmeCorp Accounts: how it was built", author="Md Zaid Alam")
doc.build(story)
