import { useState } from 'react'
import { NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { clearToken, getToken } from '../api/client'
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

  if (!getToken()) return <Navigate to="/login" replace />

  function signOut() {
    clearToken()
    queryClient.clear()
    void navigate('/login')
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-10 flex h-12 items-center justify-between border-b border-zinc-200 bg-white px-4">
        <span className="font-semibold tracking-tight">AcmeCorp Accounts</span>
        <div className="flex items-center gap-2">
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
