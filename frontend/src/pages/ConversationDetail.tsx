import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getConversation } from '../api/client'
import type { MessageKind } from '../api/types'
import { Badge, type Tone } from '../components/Badge'
import { EmptyState, ErrorState, Loading } from '../components/Feedback'
import { PageHeader } from '../components/PageHeader'
import { formatDateTime } from '../lib/format'

const KINDS: Record<MessageKind, [string, Tone]> = {
  reminder: ['Reminder', 'blue'],
  customer: ['Customer', 'grey'],
  agent_reply: ['Agent reply', 'green'],
  human_reply: ['Human reply', 'amber'],
  auto_reply: ['Auto-reply', 'grey'],
  bounce: ['Bounce', 'red'],
}

const linkClass = 'font-medium text-teal-700 underline-offset-2 hover:underline'

export default function ConversationDetail() {
  const { id = '' } = useParams()
  const query = useQuery({ queryKey: ['conversation', id], queryFn: () => getConversation(id) })
  const conversation = query.data

  let body: ReactNode
  if (query.isPending) body = <Loading />
  else if (query.isError) body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  else if (query.data.messages.length === 0) body = <EmptyState title="No messages in this conversation" />
  else
    body = (
      <ol className="space-y-4">
        {query.data.messages.map((message) => {
          const out = message.direction === 'out'
          const [label, tone] = KINDS[message.kind] ?? [message.kind, 'grey']
          return (
            <li key={message.id} className={`flex ${out ? 'justify-end' : 'justify-start'}`}>
              <article
                className={`w-full max-w-2xl rounded-lg border p-3 ${
                  out ? 'border-teal-200 bg-teal-50/60' : 'border-zinc-200 bg-white'
                }`}
              >
                <header className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-zinc-500">
                  <Badge tone={tone}>{label}</Badge>
                  <span className="break-all">
                    {message.from_addr} → {message.to_addr}
                  </span>
                  <time dateTime={message.sent_at} className="ml-auto whitespace-nowrap">
                    {formatDateTime(message.sent_at)}
                  </time>
                </header>
                <p className="mt-2 font-medium">{message.subject}</p>
                <p className="mt-1.5 break-words whitespace-pre-wrap">{message.body_text}</p>
                {message.intent && <p className="mt-2 text-xs text-zinc-500">Classified as: {message.intent}</p>}
              </article>
            </li>
          )
        })}
      </ol>
    )

  return (
    <>
      <Link to="/collections?tab=conversations" className={`${linkClass} mb-3 inline-block`}>
        ← Conversations
      </Link>
      <PageHeader
        title={conversation?.subject || 'Conversation'}
        description={
          conversation && (
            <span className="flex flex-wrap items-center gap-2">
              {conversation.customer_name ?? 'Unknown sender'} · {conversation.message_count}{' '}
              {conversation.message_count === 1 ? 'message' : 'messages'}
              {conversation.open_review_items > 0 && (
                <Link to="/collections?tab=attention" className={linkClass}>
                  {conversation.open_review_items} needs attention
                </Link>
              )}
            </span>
          )
        }
      />
      {body}
    </>
  )
}
