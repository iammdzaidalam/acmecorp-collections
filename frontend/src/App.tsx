import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { Toaster } from './components/Toaster'
import Collections from './pages/Collections'
import ConversationDetail from './pages/ConversationDetail'
import Customers from './pages/Customers'
import Invoices from './pages/Invoices'
import Login from './pages/Login'
import Organization from './pages/Organization'
import Reconciliation from './pages/Reconciliation'

export default function App() {
  return (
    <>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<Layout />}>
          <Route path="/organization" element={<Organization />} />
          <Route path="/customers" element={<Customers />} />
          <Route path="/invoices" element={<Invoices />} />
          <Route path="/collections" element={<Collections />} />
          <Route path="/collections/conversations/:id" element={<ConversationDetail />} />
          <Route path="/reconciliation" element={<Reconciliation />} />
        </Route>
        <Route path="*" element={<Navigate to="/invoices" replace />} />
      </Routes>
      <Toaster />
    </>
  )
}
