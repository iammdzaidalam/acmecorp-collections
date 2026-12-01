// Mirrors docs/DESIGN.md section 4. Money is a decimal string ("59000.00"),
// dates are "YYYY-MM-DD", timestamps are ISO 8601 UTC.

export type Money = string
export type IsoDate = string
export type IsoDateTime = string

// Auth and admin

export interface LoginResponse {
  token: string
  expires_at: IsoDateTime
}

export interface ResetResponse {
  customers: number
  invoices: number
}

// Part A

export interface Organization {
  name: string
  address: string
  accounts_contact_name: string
  accounts_email: string
  phone: string
  default_currency: string
  accepted_currencies: string[]
  payment_terms: string
  payment_methods: string[]
  bank_details: Record<string, string>
  policies: Record<string, string>
}

export interface Customer {
  customer_id: string
  name: string
  contact_name: string
  contact_email: string
  phone: string
  city: string
  country: string
  currency: string
  email_is_placeholder: boolean
  email_status: 'ok' | 'bouncing'
  open_balance: Money
  open_invoice_count: number
  overdue_count: number
}

export type InvoiceStatus = 'draft' | 'sent' | 'paid'

export interface LineItem {
  description: string
  quantity: number
  unit_price: Money
  amount: Money
}

export interface Invoice {
  invoice_number: string
  customer_id: string
  customer_name: string
  po_number: string | null
  invoice_date: IsoDate
  due_date: IsoDate
  payment_terms: string
  currency: string
  line_items: LineItem[]
  subtotal: Money
  discount: Money
  tax_name: string
  tax: Money
  total: Money
  amount_paid: Money
  tds_deducted: Money
  balance_due: Money
  status: InvoiceStatus
  is_overdue: boolean
  days_overdue: number
  promised_date: IsoDate | null
  last_reminder_at: IsoDateTime | null
}

export interface InvoiceFilters {
  customer_id?: string
  status?: InvoiceStatus
  overdue?: boolean
}

// Part B

export interface ReminderPreview {
  customer_id: string
  customer_name: string
  contact_email: string
  currency: string
  sendable: boolean
  skip_reason: string | null
  invoices: { invoice_number: string; balance_due: Money; due_date: IsoDate; days_overdue: number }[]
  total: Money
  subject: string
  body: string
}

export interface ReminderSendResult {
  sent: { customer_id: string; conversation_id: string }[]
  skipped: { customer_id: string; reason: string }[]
}

export interface InboxCheckResult {
  fetched: number
  auto_replied: number
  needs_attention: number
  ignored: number
}

export interface CollectionsStatus {
  mail_configured: boolean
  llm_provider: string
  poll_seconds: number
  last_poll_at: IsoDateTime | null
  last_error: string | null
  today: IsoDate
}

export interface ConversationSummary {
  id: string
  customer_id: string | null
  customer_name: string | null
  subject: string
  status: string
  last_message_at: IsoDateTime
  message_count: number
  open_review_items: number
}

export type MessageKind =
  | 'reminder'
  | 'customer'
  | 'agent_reply'
  | 'human_reply'
  | 'auto_reply'
  | 'bounce'

export interface Message {
  id: string
  direction: 'in' | 'out'
  kind: MessageKind
  from_addr: string
  to_addr: string
  subject: string
  body_text: string
  sent_at: IsoDateTime
  intent: string | null
}

export type Conversation = ConversationSummary & { messages: Message[] }

export interface ReviewItem {
  id: string
  conversation_id: string
  customer_id: string | null
  customer_name: string | null
  reason: string
  reason_detail: string
  inbound: { from_addr: string; subject: string; body_text: string; received_at: IsoDateTime } | null
  draft_text: string
  validation_errors: string[]
  status: string
  created_at: IsoDateTime
}

// Part C

export type ShortfallAction = 'close_tds' | 'leave_open'

export interface StatementSummary {
  id: string
  filename: string
  uploaded_at: IsoDateTime
  row_count: number
  pending_count: number
}

export interface SuggestedAllocation {
  invoice_number: string
  amount: Money
  balance_due: Money
  shortfall: Money
  shortfall_action: ShortfallAction | null
}

export interface Suggestion {
  customer_id: string
  customer_name: string
  score: number
  band: 'strong' | 'likely' | 'weak'
  allocations: SuggestedAllocation[]
}

export type RowState = 'pending' | 'approved' | 'rejected' | 'ignored'
export type RowKind =
  | 'full'
  | 'tds'
  | 'partial'
  | 'multi'
  | 'none'
  | 'non_customer'
  | 'debit'
  | 'duplicate'

export interface StatementRow {
  id: string
  line_no: number
  txn_date: IsoDate
  narration: string
  reference: string
  amount: Money
  direction: 'credit' | 'debit'
  currency: string
  state: RowState
  kind: RowKind
  suggestion: Suggestion | null
  reason: string
  linked_claim: { conversation_id: string; excerpt: string; received_at: IsoDateTime } | null
  applied: { invoice_number: string; amount: Money; tds_amount: Money }[]
}

export interface Statement {
  id: string
  filename: string
  uploaded_at: IsoDateTime
  rows: StatementRow[]
}

export interface Candidate {
  invoice_number: string
  customer_id: string
  customer_name: string
  invoice_date: IsoDate
  due_date: IsoDate
  balance_due: Money
  tds_amount: Money | null
}

export interface AllocationInput {
  invoice_number: string
  amount: Money
  shortfall_action: ShortfallAction | null
}
