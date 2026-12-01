import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  ApiError,
  checkInbox,
  dismissReviewItem,
  errorMessage,
  getCollectionsStatus,
  listConversations,
  listNeedsAttention,
  previewReminders,
  saveReviewDraft,
  sendReminders,
  sendReviewItem,
} from '../api/client'
import type { ReminderPreview, ReviewItem } from '../api/types'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { Dialog } from '../components/Dialog'
import { EmptyState, ErrorState, InlineError, Loading } from '../components/Feedback'
import { PageHeader } from '../components/PageHeader'
import { cardClass, inputClass, labelClass } from '../components/styles'
import { Table, Td, Th } from '../components/Table'
import { formatDate, formatDateTime, formatMoney } from '../lib/format'
import { invalidate } from '../lib/query'
import { toast } from '../lib/toast'

const linkClass = 'font-medium text-teal-700 underline-offset-2 hover:underline'

/** "llm_unavailable" → "Llm unavailable". Reasons are short codes from the API. */
const humanize = (code: string) => {
  const text = code.replaceAll('_', ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

// Reminders

function ReminderCard({
  preview,
  checked,
  onToggle,
}: {
  preview: ReminderPreview
  checked: boolean
  onToggle: (checked: boolean) => void
}) {
  const boxId = `remind-${preview.customer_id}`
  return (
    <article className={`${cardClass} ${preview.sendable ? '' : 'opacity-75'}`}>
      <header className="flex flex-wrap items-center gap-3 border-b border-zinc-200 px-4 py-3">
        <input
          id={boxId}
          type="checkbox"
          className="accent-teal-700"
          checked={checked}
          disabled={!preview.sendable}
          onChange={(event) => onToggle(event.target.checked)}
        />
        <label htmlFor={boxId} className="min-w-0 flex-1">
          <span className="font-semibold">{preview.customer_name}</span>
          <span className="ml-2 text-zinc-500">{preview.contact_email}</span>
        </label>
        {preview.skip_reason && <Badge tone="amber">Will not send: {preview.skip_reason}</Badge>}
        <span className="font-semibold tabular-nums">{formatMoney(preview.total, preview.currency)}</span>
      </header>
      <div className="grid gap-4 p-4 xl:grid-cols-[2fr_3fr]">
        <table className="w-full self-start text-left">
          <caption className="sr-only">Overdue invoices for {preview.customer_name}</caption>
          <thead>
            <tr className="text-xs text-zinc-500">
              <th scope="col" className="pb-1.5 font-medium">Invoice</th>
              <th scope="col" className="pb-1.5 font-medium">Due</th>
              <th scope="col" className="pb-1.5 text-right font-medium">Overdue</th>
              <th scope="col" className="pb-1.5 text-right font-medium">Balance</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 border-t border-zinc-200">
            {preview.invoices.map((invoice) => (
              <tr key={invoice.invoice_number}>
                <td className="py-1.5 font-medium">{invoice.invoice_number}</td>
                <td className="py-1.5 whitespace-nowrap">{formatDate(invoice.due_date)}</td>
                <td className="py-1.5 text-right whitespace-nowrap tabular-nums">{invoice.days_overdue} d</td>
                <td className="py-1.5 pl-3 text-right tabular-nums">
                  {formatMoney(invoice.balance_due, preview.currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="min-w-0">
          <p className="mb-1.5 text-xs text-zinc-500">
            Subject: <span className="text-zinc-900">{preview.subject}</span>
          </p>
          <pre className="max-h-72 overflow-auto rounded-md border border-zinc-200 bg-zinc-50 p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap">
            {preview.body}
          </pre>
        </div>
      </div>
    </article>
  )
}

interface SendOutcome {
  sent: { name: string; conversationId: string }[]
  skipped: { name: string; reason: string }[]
}

function RemindersTab() {
  const [requested, setRequested] = useState(false)
  const [unchecked, setUnchecked] = useState<ReadonlySet<string>>(new Set())
  const [outcome, setOutcome] = useState<SendOutcome | null>(null)

  const preview = useQuery({
    queryKey: ['reminder-preview'],
    queryFn: previewReminders,
    enabled: requested,
  })
  const customers = preview.data?.customers ?? []
  const selected = customers.filter((c) => c.sendable && !unchecked.has(c.customer_id))

  const send = useMutation({
    mutationFn: () => sendReminders(selected.map((c) => c.customer_id)),
    onSuccess: (result) => {
      const name = (id: string) => customers.find((c) => c.customer_id === id)?.customer_name ?? id
      setOutcome({
        sent: result.sent.map((s) => ({ name: name(s.customer_id), conversationId: s.conversation_id })),
        skipped: result.skipped.map((s) => ({ name: name(s.customer_id), reason: s.reason })),
      })
      invalidate('reminder-preview', 'conversations', 'invoices')
    },
  })

  function loadPreview() {
    setOutcome(null)
    if (requested) void preview.refetch()
    else setRequested(true)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={loadPreview} loading={preview.isFetching}>
          {requested ? 'Refresh preview' : 'Preview reminders'}
        </Button>
        {customers.length > 0 && (
          <>
            <Button
              variant="primary"
              disabled={selected.length === 0}
              loading={send.isPending}
              onClick={() => send.mutate()}
            >
              Send selected ({selected.length})
            </Button>
            <span className="text-zinc-500">One plain-text email per customer. Nothing is sent until you click Send.</span>
          </>
        )}
      </div>

      {send.isError && <InlineError>{errorMessage(send.error)}</InlineError>}

      {outcome && (
        <section aria-label="Send result" className={`${cardClass} p-4`}>
          <h2 className="font-semibold">
            {outcome.sent.length} sent, {outcome.skipped.length} skipped
          </h2>
          <ul className="mt-2 space-y-1">
            {outcome.sent.map((item) => (
              <li key={item.conversationId} className="flex flex-wrap items-center gap-2">
                <Badge tone="green">Sent</Badge>
                {item.name}
                <Link to={`/collections/conversations/${item.conversationId}`} className={linkClass}>
                  View conversation
                </Link>
              </li>
            ))}
            {outcome.skipped.map((item) => (
              <li key={item.name} className="flex flex-wrap items-center gap-2">
                <Badge tone="amber">Skipped</Badge>
                {item.name}
                <span className="text-zinc-500">{item.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {!requested ? (
        <EmptyState title="Preview before sending">
          The preview lists each customer with overdue invoices and the exact email they would receive.
        </EmptyState>
      ) : preview.isPending ? (
        <Loading label="Building the preview" />
      ) : preview.isError ? (
        <ErrorState error={preview.error} onRetry={() => void preview.refetch()} />
      ) : customers.length === 0 ? (
        <EmptyState title="Nothing to remind">
          No customer has an overdue invoice that is due a reminder right now.
        </EmptyState>
      ) : (
        customers.map((customer) => (
          <ReminderCard
            key={customer.customer_id}
            preview={customer}
            checked={selected.includes(customer)}
            onToggle={(checked) => {
              const next = new Set(unchecked)
              if (checked) next.delete(customer.customer_id)
              else next.add(customer.customer_id)
              setUnchecked(next)
            }}
          />
        ))
      )}
    </div>
  )
}

// Needs attention

function ReviewCard({ item }: { item: ReviewItem }) {
  const [draft, setDraft] = useState(item.draft_text)
  const [errors, setErrors] = useState(item.validation_errors)
  const [confirmOverride, setConfirmOverride] = useState(false)
  const draftId = `draft-${item.id}`

  const done = (message: string) => {
    toast(message, 'success')
    invalidate('needs-attention', 'conversations', 'conversation')
  }
  const send = useMutation({
    mutationFn: (override: boolean) => sendReviewItem(item.id, draft, override),
    onSuccess: () => done(`Reply sent${item.customer_name ? ` to ${item.customer_name}` : ''}.`),
    onError: (error) => {
      if (error instanceof ApiError && error.validationErrors) setErrors(error.validationErrors)
    },
    onSettled: () => setConfirmOverride(false),
  })
  const save = useMutation({
    mutationFn: () => saveReviewDraft(item.id, draft),
    onSuccess: (updated) => {
      setErrors(updated.validation_errors)
      toast('Draft saved.', 'success')
      invalidate('needs-attention')
    },
  })
  const dismiss = useMutation({
    mutationFn: () => dismissReviewItem(item.id),
    onSuccess: () => done('Item dismissed. Nothing was sent.'),
  })

  const busy = send.isPending || save.isPending || dismiss.isPending
  const blockedByValidation =
    send.error instanceof ApiError && send.error.status === 422 && send.error.validationErrors !== undefined
  const failure = send.error ?? save.error ?? dismiss.error

  return (
    <article className={cardClass}>
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-zinc-200 px-4 py-3">
        <Badge tone="amber">{humanize(item.reason)}</Badge>
        <span className="font-semibold">{item.customer_name ?? 'Unknown sender'}</span>
        <span className="min-w-0 flex-1 text-zinc-600">{item.reason_detail}</span>
        <Link to={`/collections/conversations/${item.conversation_id}`} className={linkClass}>
          Open conversation
        </Link>
      </header>
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        <section aria-label="Customer message" className="min-w-0">
          <h3 className={labelClass}>Customer message</h3>
          {item.inbound ? (
            <div className="rounded-md border border-zinc-200 bg-zinc-50 p-3">
              <p className="text-xs text-zinc-500">
                {item.inbound.from_addr} · {formatDateTime(item.inbound.received_at)}
              </p>
              <p className="mt-1 font-medium">{item.inbound.subject}</p>
              <p className="mt-2 max-h-72 overflow-auto break-words whitespace-pre-wrap">{item.inbound.body_text}</p>
            </div>
          ) : (
            <p className="text-zinc-500">No inbound message is attached to this item.</p>
          )}
        </section>
        <section aria-label="Reply" className="min-w-0">
          <label htmlFor={draftId} className={labelClass}>
            Reply draft (sent as plain text)
          </label>
          <textarea
            id={draftId}
            rows={10}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            className={`${inputClass} h-auto w-full py-2 font-mono text-xs leading-relaxed`}
          />
          {errors.length > 0 && (
            <div role="alert" className="mt-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-red-800">
              <p className="font-medium">This draft did not pass validation:</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {errors.map((error, index) => (
                  <li key={index}>{error}</li>
                ))}
              </ul>
            </div>
          )}
          {failure && !blockedByValidation && (
            <div className="mt-2">
              <InlineError>{errorMessage(failure)}</InlineError>
            </div>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              variant="primary"
              disabled={busy || !draft.trim()}
              loading={send.isPending && !confirmOverride}
              onClick={() => send.mutate(false)}
            >
              Send
            </Button>
            {blockedByValidation && (
              <Button variant="danger" disabled={busy || !draft.trim()} onClick={() => setConfirmOverride(true)}>
                Send anyway
              </Button>
            )}
            {draft !== item.draft_text && (
              <Button disabled={busy} loading={save.isPending} onClick={() => save.mutate()}>
                Save draft
              </Button>
            )}
            <Button variant="ghost" disabled={busy} loading={dismiss.isPending} onClick={() => dismiss.mutate()}>
              Dismiss
            </Button>
          </div>
        </section>
      </div>
      {confirmOverride && (
        <Dialog
          title="Send without validation?"
          onClose={() => setConfirmOverride(false)}
          footer={
            <>
              <Button onClick={() => setConfirmOverride(false)}>Cancel</Button>
              <Button variant="danger" loading={send.isPending} onClick={() => send.mutate(true)}>
                Send anyway
              </Button>
            </>
          }
        >
          <p>
            The validator could not confirm everything in this email against the customer's records. Sending it is
            your decision and is recorded in the audit log.
          </p>
          <ul className="mt-2 list-disc space-y-0.5 pl-5 text-red-800">
            {errors.map((error, index) => (
              <li key={index}>{error}</li>
            ))}
          </ul>
        </Dialog>
      )}
    </article>
  )
}

function NeedsAttentionTab() {
  const query = useQuery({ queryKey: ['needs-attention'], queryFn: listNeedsAttention })
  if (query.isPending) return <Loading />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  if (query.data.length === 0)
    return (
      <EmptyState title="Nothing needs attention">
        Emails the agent will not answer by itself (disputes, extension requests, unknown senders, bounces) appear here.
      </EmptyState>
    )
  return (
    <div className="space-y-4">
      {query.data.map((item) => (
        <ReviewCard key={item.id} item={item} />
      ))}
    </div>
  )
}

// Conversations

function ConversationsTab() {
  const query = useQuery({ queryKey: ['conversations'], queryFn: listConversations })
  if (query.isPending) return <Loading />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  if (query.data.length === 0)
    return (
      <EmptyState title="No conversations yet">
        A conversation starts when a reminder is sent or a customer writes in.
      </EmptyState>
    )
  return (
    <Table caption="Conversations">
      <thead>
        <tr>
          <Th>Customer</Th>
          <Th>Subject</Th>
          <Th>Last message</Th>
          <Th right>Messages</Th>
          <Th>Review</Th>
        </tr>
      </thead>
      <tbody className="divide-y divide-zinc-100">
        {query.data.map((conversation) => (
          <tr key={conversation.id} className="hover:bg-zinc-50">
            <Td className="font-medium">
              {conversation.customer_name ?? <span className="font-normal text-zinc-500">Unknown sender</span>}
            </Td>
            <Td>
              <Link to={`/collections/conversations/${conversation.id}`} className={linkClass}>
                {conversation.subject || '(no subject)'}
              </Link>
            </Td>
            <Td className="whitespace-nowrap">{formatDateTime(conversation.last_message_at)}</Td>
            <Td num>{conversation.message_count}</Td>
            <Td>
              {conversation.open_review_items > 0 ? (
                <Badge tone="amber">{conversation.open_review_items} needs attention</Badge>
              ) : (
                <span className="text-zinc-300">—</span>
              )}
            </Td>
          </tr>
        ))}
      </tbody>
    </Table>
  )
}

// Page

const TABS = [
  ['reminders', 'Reminders'],
  ['attention', 'Needs attention'],
  ['conversations', 'Conversations'],
] as const

function StatusLine() {
  const status = useQuery({
    queryKey: ['collections-status'],
    queryFn: getCollectionsStatus,
    refetchInterval: 30_000,
  })
  if (status.isPending) return <span>Loading agent status…</span>
  if (status.isError) return <span className="text-red-700">Agent status unavailable: {errorMessage(status.error)}</span>
  const s = status.data
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
      <span className="flex items-center gap-1.5">
        Mail
        <Badge tone={s.mail_configured ? 'green' : 'amber'}>{s.mail_configured ? 'configured' : 'not configured'}</Badge>
      </span>
      <span>
        LLM <span className="text-zinc-900">{s.llm_provider}</span>
      </span>
      <span>
        Inbox polled every {s.poll_seconds} s, last{' '}
        <span className="text-zinc-900">{s.last_poll_at ? formatDateTime(s.last_poll_at) : 'never'}</span>
      </span>
      {s.last_error && <span className="text-red-700">Last error: {s.last_error}</span>}
    </div>
  )
}

export default function Collections() {
  const [params] = useSearchParams()
  const tab = TABS.find(([key]) => key === params.get('tab'))?.[0] ?? 'reminders'
  const attention = useQuery({ queryKey: ['needs-attention'], queryFn: listNeedsAttention })

  const check = useMutation({
    mutationFn: checkInbox,
    onSuccess: (r) => {
      toast(
        `Inbox checked: ${r.fetched} fetched, ${r.auto_replied} auto-replied, ${r.needs_attention} need attention, ${r.ignored} ignored.`,
        'success',
      )
      invalidate('needs-attention', 'conversations', 'conversation', 'collections-status', 'customers', 'invoices')
    },
    onError: (error) => toast(`Inbox check failed: ${errorMessage(error)}`, 'error'),
  })

  return (
    <>
      <PageHeader
        title="Collections"
        description={<StatusLine />}
        actions={
          <Button loading={check.isPending} onClick={() => check.mutate()}>
            Check inbox now
          </Button>
        }
      />
      <nav aria-label="Collections sections" className="mb-5 flex gap-1 border-b border-zinc-200">
        {TABS.map(([key, label]) => (
          <Link
            key={key}
            to={`/collections?tab=${key}`}
            aria-current={tab === key ? 'page' : undefined}
            className={`-mb-px flex items-center gap-2 border-b-2 px-3 py-2 font-medium ${
              tab === key ? 'border-teal-700 text-teal-800' : 'border-transparent text-zinc-500 hover:text-zinc-900'
            }`}
          >
            {label}
            {key === 'attention' && attention.data !== undefined && attention.data.length > 0 && (
              <Badge tone="amber">{attention.data.length}</Badge>
            )}
          </Link>
        ))}
      </nav>
      {tab === 'reminders' && <RemindersTab />}
      {tab === 'attention' && <NeedsAttentionTab />}
      {tab === 'conversations' && <ConversationsTab />}
    </>
  )
}
