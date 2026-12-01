import type {
  AllocationInput,
  Candidate,
  CollectionsStatus,
  Conversation,
  ConversationSummary,
  Customer,
  InboxCheckResult,
  Invoice,
  InvoiceFilters,
  LoginResponse,
  Organization,
  ReminderPreview,
  ReminderSendResult,
  ResetResponse,
  ReviewItem,
  Statement,
  StatementRow,
  StatementSummary,
} from './types'

const BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) || 'http://localhost:8000/api/v1'
).replace(/\/+$/, '')

const TOKEN_KEY = 'acme.token'

export const getToken = () => sessionStorage.getItem(TOKEN_KEY)
export const clearToken = () => sessionStorage.removeItem(TOKEN_KEY)

export class ApiError extends Error {
  status: number
  detail: string
  validationErrors?: string[]

  constructor(status: number, detail: string, validationErrors?: string[]) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.validationErrors = validationErrors
  }
}

/** Text to show a person for any thrown value. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}

// FastAPI sends {"detail": "..."} for our errors and {"detail": [{loc, msg}]} for
// request-validation errors. Both become one readable string.
function readDetail(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const parts = detail.map((d) =>
      typeof d === 'string' ? d : String((d as { msg?: unknown }).msg ?? ''),
    )
    return parts.filter(Boolean).join('; ') || `Request failed (${status})`
  }
  return `Request failed (${status})`
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(BASE_URL + path, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, `Cannot reach the API at ${BASE_URL}. Is the back end running?`)
  }

  const data: unknown = await response.json().catch(() => null)
  if (response.ok) return data as T

  if (response.status === 401 && path !== '/auth/login') {
    clearToken()
    if (window.location.pathname !== '/login') window.location.assign('/login')
  }
  const errors = (data as { validation_errors?: unknown } | null)?.validation_errors
  throw new ApiError(
    response.status,
    readDetail(data, response.status),
    Array.isArray(errors) ? errors.map(String) : undefined,
  )
}

const id = encodeURIComponent

// Auth and admin

export async function login(password: string): Promise<void> {
  const { token } = await request<LoginResponse>('POST', '/auth/login', { password })
  sessionStorage.setItem(TOKEN_KEY, token)
}

export const resetDemoData = (keepEmails: boolean) =>
  request<ResetResponse>('POST', '/admin/reset', { keep_emails: keepEmails })

// Part A

export const getOrganization = () => request<Organization>('GET', '/organization')

export const listCustomers = () => request<Customer[]>('GET', '/customers')

export const getCustomer = (customerId: string) =>
  request<Customer>('GET', `/customers/${id(customerId)}`)

export const updateCustomerEmail = (customerId: string, contactEmail: string) =>
  request<Customer>('PATCH', `/customers/${id(customerId)}`, { contact_email: contactEmail })

export function listInvoices(filters: InvoiceFilters = {}) {
  const query = new URLSearchParams()
  if (filters.customer_id) query.set('customer_id', filters.customer_id)
  if (filters.status) query.set('status', filters.status)
  if (filters.overdue) query.set('overdue', 'true')
  const qs = query.toString()
  return request<Invoice[]>('GET', `/invoices${qs ? `?${qs}` : ''}`)
}

export const getInvoice = (invoiceNumber: string) =>
  request<Invoice>('GET', `/invoices/${id(invoiceNumber)}`)

// Part B

export const previewReminders = () =>
  request<{ customers: ReminderPreview[] }>('POST', '/collections/reminders/preview')

export const sendReminders = (customerIds: string[]) =>
  request<ReminderSendResult>('POST', '/collections/reminders/send', { customer_ids: customerIds })

export const checkInbox = () => request<InboxCheckResult>('POST', '/collections/inbox/check')

export const getCollectionsStatus = () => request<CollectionsStatus>('GET', '/collections/status')

export const listConversations = () => request<ConversationSummary[]>('GET', '/conversations')

export const getConversation = (conversationId: string) =>
  request<Conversation>('GET', `/conversations/${id(conversationId)}`)

export const listNeedsAttention = () => request<ReviewItem[]>('GET', '/needs-attention')

export const saveReviewDraft = (itemId: string, draftText: string) =>
  request<ReviewItem>('PATCH', `/needs-attention/${id(itemId)}`, { draft_text: draftText })

export const sendReviewItem = (itemId: string, draftText: string, overrideValidation: boolean) =>
  request<ReviewItem>('POST', `/needs-attention/${id(itemId)}/send`, {
    draft_text: draftText,
    override_validation: overrideValidation,
  })

export const dismissReviewItem = (itemId: string) =>
  request<ReviewItem>('POST', `/needs-attention/${id(itemId)}/dismiss`)

// Part C

export function uploadStatement(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request<Statement>('POST', '/reconciliation/statements', form)
}

export const listStatements = () =>
  request<StatementSummary[]>('GET', '/reconciliation/statements')

export const getStatement = (statementId: string) =>
  request<Statement>('GET', `/reconciliation/statements/${id(statementId)}`)

export const listCandidates = (rowId: string) =>
  request<Candidate[]>('GET', `/reconciliation/rows/${id(rowId)}/candidates`)

export const approveRow = (rowId: string, allocations: AllocationInput[]) =>
  request<StatementRow>('POST', `/reconciliation/rows/${id(rowId)}/approve`, { allocations })

export const rejectRow = (rowId: string) =>
  request<StatementRow>('POST', `/reconciliation/rows/${id(rowId)}/reject`)
