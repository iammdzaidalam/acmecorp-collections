import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { clearToken, getCollectionsStatus, getOrganization, getToken, listNeedsAttention } from '../api/client'
import { formatDate } from '../lib/format'
import { Badge } from './Badge'
import { queryClient } from '../lib/query'
import { Button } from './Button'
import { ResetDialog } from './ResetDialog'

const NAV = [
  ['/organization', 'Organization'],
  ['/customers', 'Customers'],
  ['/invoices', 'Invoices'],
  ['/collections', 'Collections'],
  ['/reconciliation', 'Reconciliation'],
] as const

/** The signed-in shell: top bar, sidebar, and the current page. */
export function Layout() {
  const navigate = useNavigate()
  const [resetOpen, setResetOpen] = useState(false)
  const signedIn = Boolean(getToken())
  // Same query keys as the pages, so the header shares their cache and their invalidation.
  const organization = useQuery({ queryKey: ['organization'], queryFn: getOrganization, enabled: signedIn })
  const status = useQuery({ queryKey: ['collections-status'], queryFn: getCollectionsStatus, enabled: signedIn })
  const attention = useQuery({
    queryKey: ['needs-attention'],
    queryFn: listNeedsAttention,
    enabled: signedIn,
    refetchInterval: 30_000, // the poller can add items while no page is asking
  })

  if (!signedIn) return <Navigate to="/login" replace />

  function signOut() {
    clearToken()
    queryClient.clear()
    void navigate('/login')
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-10 flex h-12 items-center justify-between border-b border-zinc-200 bg-white px-4">
        <span className="font-semibold tracking-tight">{organization.data?.name ?? 'AcmeCorp'} Accounts</span>
        <div className="flex items-center gap-2">
          {status.data && (
            <span className="mr-2 hidden text-zinc-500 sm:inline" title="The date the app uses for overdue and reminders">
              Today <span className="font-medium text-zinc-900 tabular-nums">{formatDate(status.data.today)}</span>
            </span>
          )}
          {attention.data && (
            <Link
              to="/collections?tab=attention"
              className="mr-2 flex items-center gap-1.5 rounded-md px-2 py-1 text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900"
            >
              Needs attention
              <Badge tone={attention.data.length > 0 ? 'amber' : 'grey'}>{attention.data.length}</Badge>
            </Link>
          )}
          <Button size="sm" onClick={() => setResetOpen(true)}>
            Reset demo data
          </Button>
          <Button size="sm" variant="ghost" onClick={signOut}>
            Sign out
          </Button>
        </div>
      </header>
      {/* A left sidebar from 1280px; below that the same links sit in a row to leave the tables room. */}
      <div className="flex flex-1 flex-col xl:flex-row">
        <nav aria-label="Main" className="shrink-0 border-b border-zinc-200 bg-white px-2 py-1.5 xl:w-44 xl:border-r xl:border-b-0 xl:py-2">
          <ul className="flex gap-1 xl:sticky xl:top-14 xl:block xl:space-y-0.5">
            {NAV.map(([to, label]) => (
              <li key={to}>
                <NavLink
                  to={to}
                  className={({ isActive }) =>
                    `block rounded-md px-3 py-1.5 font-medium ${
                      isActive ? 'bg-teal-50 text-teal-800' : 'text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900'
                    }`
                  }
                >
                  {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <main className="min-w-0 flex-1 px-4 py-5 xl:px-6">
          <div className="mx-auto max-w-[1400px]">
            <Outlet />
          </div>
        </main>
      </div>
      {resetOpen && <ResetDialog onClose={() => setResetOpen(false)} />}
    </div>
  )
}
