import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AppShell } from './components/ui/AppShell'
import { AuthGate } from './components/auth/AuthGate'
import { Dashboard } from './pages/Dashboard'
import { SectorsPage } from './pages/SectorsPage'
import { SectorDetailPage } from './pages/SectorDetailPage'
import { WatchlistPage } from './pages/WatchlistPage'
import { CorporatePage } from './pages/CorporatePage'
import { ChatPage } from './pages/ChatPage'
import { SettingsPage } from './pages/SettingsPage'
import { DataControlPage } from './pages/DataControlPage'
import { StocksPage } from './pages/StocksPage'
import { PortfolioPage } from './pages/PortfolioPage'
import { BacktestPage } from './pages/BacktestPage'
import { HeatMapPage } from './pages/HeatMapPage'
import { ResearchPage } from './pages/ResearchPage'
import { ExecutionPage } from './pages/ExecutionPage'
import { FuturesPlaybookPage } from './pages/FuturesPlaybookPage'
import { LoginPage } from './pages/LoginPage'
import { AdminPage } from './pages/AdminPage'
import { ThemesPage } from './pages/ThemesPage'
import { ReportPage } from './pages/ReportPage'
import { FullChartPage } from './pages/FullChartPage'
import { RsiCrossDashboardPage } from './pages/rsi-cross/DashboardPage'
import { RsiCrossScreenerPage } from './pages/rsi-cross/ScreenerPage'
import { RsiCrossSymbolPage } from './pages/rsi-cross/SymbolPage'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 4 * 60 * 1000,   // 4 min
      retry: (failureCount, error) => {
        const status = (error as { response?: { status?: number } } | null)?.response?.status
        if (status === 401 || status === 403) return false
        return failureCount < 2
      },
    },
  },
})

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          {/* Public login page - no shell, no auth gate */}
          <Route path="/login" element={<LoginPage />} />

          {/* Everything else is gated; AuthGate allows through when auth is disabled */}
          <Route path="*" element={
            <AuthGate>
              <Routes>
                {/* Full-page chart - no AppShell nav bar */}
                <Route path="/fullchart/:symbol" element={<FullChartPage />} />

                {/* All other pages - wrapped in AppShell */}
                <Route path="*" element={
                  <AppShell>
                    <Routes>
                      <Route path="/" element={<Dashboard />} />
                      <Route path="/sectors" element={<SectorsPage />} />
                      <Route path="/sectors/:sector" element={<SectorDetailPage />} />
                      <Route path="/watchlist" element={<WatchlistPage />} />
                      <Route path="/stocks/:symbol" element={<StocksPage />} />
                      {/* Participant page merged into Dashboard (Phase UI-D) */}
                      <Route path="/participant" element={<Navigate to="/" replace />} />
                      <Route path="/corporate" element={<CorporatePage />} />
                      <Route path="/chat" element={<ChatPage />} />
                      <Route path="/settings" element={<SettingsPage />} />
                      <Route path="/stocks" element={<StocksPage />} />
                      <Route path="/charts" element={<StocksPage />} />
                      <Route path="/data" element={<DataControlPage />} />
                      <Route path="/portfolio" element={<PortfolioPage />} />
                      <Route path="/backtest" element={<BacktestPage />} />
                      <Route path="/heatmap" element={<HeatMapPage />} />
                      {/* Broker page retired: its controls live in Portfolio; old links redirect. */}
                      <Route path="/broker" element={<Navigate to="/portfolio" replace />} />
                      <Route path="/research" element={<ResearchPage />} />
                      <Route path="/rsi-cross" element={<RsiCrossDashboardPage />} />
                      <Route path="/rsi-cross/screener" element={<RsiCrossScreenerPage />} />
                      <Route path="/rsi-cross/symbol/:slug" element={<RsiCrossSymbolPage />} />
                      <Route path="/trade-desk" element={<FuturesPlaybookPage />} />
                      <Route path="/execution" element={<ExecutionPage />} />
                      <Route path="/admin" element={<AdminPage />} />
                      <Route path="/themes" element={<ThemesPage />} />
                      <Route path="/report/:symbol" element={<ReportPage />} />
                      <Route path="/report" element={<ReportPage />} />
                    </Routes>
                  </AppShell>
                } />
              </Routes>
            </AuthGate>
          } />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
