import { useEffect, useLayoutEffect } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router'
import { ensureCsrfCookie } from './api'
import ApplicationProvider from './components/ApplicationProvider'
import ApplyLayout from './components/ApplyLayout'
import OpsLayout from './components/OpsLayout'
import Car from './pages/Car'
import Details from './pages/Details'
import Home from './pages/Home'
import IdProof from './pages/IdProof'
import Login from './pages/Login'
import Needs from './pages/Needs'
import OpsLogin from './pages/ops/OpsLogin'
import OpsQueue from './pages/ops/OpsQueue'
import OpsReview from './pages/ops/OpsReview'
import Plans from './pages/Plans'
import Result from './pages/Result'

function ScrollToTop() {
  const { pathname, hash } = useLocation()

  useLayoutEffect(() => {
    if (!hash) window.scrollTo({ top: 0, behavior: 'instant' })
  }, [pathname, hash])

  return null
}

export default function App() {
  useEffect(() => {
    // Set the CSRF cookie before anything sends a POST.
    ensureCsrfCookie().catch(() => {})
  }, [])

  return (
    <BrowserRouter>
      <ScrollToTop />
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/login" element={<Login />} />
        <Route
          path="/apply"
          element={
            <ApplicationProvider>
              <ApplyLayout />
            </ApplicationProvider>
          }
        >
          <Route path="details" element={<Details />} />
          <Route path="car" element={<Car />} />
          <Route path="id" element={<IdProof />} />
          <Route path="needs" element={<Needs />} />
          <Route path="plans" element={<Plans />} />
          <Route path="result" element={<Result />} />
        </Route>
        <Route path="/ops/login" element={<OpsLogin />} />
        <Route path="/ops" element={<OpsLayout />}>
          <Route index element={<OpsQueue />} />
          <Route path="applications/:id" element={<OpsReview />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
