import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import App from '../App'

vi.mock('../components/ui/AppShell', () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <div data-testid="app-shell">{children}</div>,
}))
vi.mock('../components/auth/AuthGate', () => ({
  AuthGate: ({ children }: { children: React.ReactNode }) => <div data-testid="auth-gate">{children}</div>,
}))

vi.mock('../pages/Dashboard', () => ({ Dashboard: () => <div>Dashboard Page</div> }))
vi.mock('../pages/SectorsPage', () => ({ SectorsPage: () => <div>Sectors Page</div> }))
vi.mock('../pages/SectorDetailPage', () => ({ SectorDetailPage: () => <div>Sector Detail Page</div> }))
vi.mock('../pages/WatchlistPage', () => ({ WatchlistPage: () => <div>Watchlist Page</div> }))
vi.mock('../pages/CorporatePage', () => ({ CorporatePage: () => <div>Corporate Page</div> }))
vi.mock('../pages/ChatPage', () => ({ ChatPage: () => <div>Chat Page</div> }))
vi.mock('../pages/SettingsPage', () => ({ SettingsPage: () => <div>Settings Page</div> }))
vi.mock('../pages/DataControlPage', () => ({ DataControlPage: () => <div>Data Control Page</div> }))
vi.mock('../pages/StocksPage', () => ({ StocksPage: () => <div>Stocks Page</div> }))
vi.mock('../pages/PortfolioPage', () => ({ PortfolioPage: () => <div>Portfolio Page</div> }))
vi.mock('../pages/BacktestPage', () => ({ BacktestPage: () => <div>Backtest Page</div> }))
vi.mock('../pages/HeatMapPage', () => ({ HeatMapPage: () => <div>Heat Map Page</div> }))
vi.mock('../pages/ResearchPage', () => ({ ResearchPage: () => <div>Research Page</div> }))
vi.mock('../pages/ExecutionPage', () => ({ ExecutionPage: () => <div>Execution Page</div> }))
vi.mock('../pages/FuturesPlaybookPage', () => ({ FuturesPlaybookPage: () => <div>Futures Playbook Page</div> }))
vi.mock('../pages/LoginPage', () => ({ LoginPage: () => <div>Login Page</div> }))
vi.mock('../pages/AdminPage', () => ({ AdminPage: () => <div>Admin Page</div> }))
vi.mock('../pages/ThemesPage', () => ({ ThemesPage: () => <div>Themes Page</div> }))
vi.mock('../pages/ReportPage', () => ({ ReportPage: () => <div>Report Page</div> }))
vi.mock('../pages/FullChartPage', () => ({ FullChartPage: () => <div>Full Chart Page</div> }))
vi.mock('../pages/rsi-cross/DashboardPage', () => ({ RsiCrossDashboardPage: () => <div>RSI Cross Dashboard Page</div> }))
vi.mock('../pages/rsi-cross/ScreenerPage', () => ({ RsiCrossScreenerPage: () => <div>RSI Cross Screener Page</div> }))
vi.mock('../pages/rsi-cross/SymbolPage', () => ({ RsiCrossSymbolPage: () => <div>RSI Cross Symbol Page</div> }))

function renderRoute(path: string) {
  window.history.pushState({}, '', path)
  return render(<App />)
}

describe('App router baseline', () => {
  afterEach(() => {
    window.history.pushState({}, '', '/')
  })

  it('routes /chat through the shell', () => {
    renderRoute('/chat')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('Chat Page')).toBeInTheDocument()
  })

  it('routes /settings through the shell', () => {
    renderRoute('/settings')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('Settings Page')).toBeInTheDocument()
  })

  it('routes /report/RELIANCE through the shell', () => {
    renderRoute('/report/RELIANCE')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('Report Page')).toBeInTheDocument()
  })

  it('routes /fullchart/RELIANCE outside the shell', () => {
    renderRoute('/fullchart/RELIANCE')

    expect(screen.queryByTestId('app-shell')).not.toBeInTheDocument()
    expect(screen.getByText('Full Chart Page')).toBeInTheDocument()
  })

  it('routes /login outside the auth gate and shell', () => {
    renderRoute('/login')

    expect(screen.queryByTestId('app-shell')).not.toBeInTheDocument()
    expect(screen.queryByTestId('auth-gate')).not.toBeInTheDocument()
    expect(screen.getByText('Login Page')).toBeInTheDocument()
  })

  it('keeps /participant redirected to the dashboard', () => {
    renderRoute('/participant')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('Dashboard Page')).toBeInTheDocument()
  })

  it('routes /heatmap through the shell', () => {
    renderRoute('/heatmap')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('Heat Map Page')).toBeInTheDocument()
  })

  it('redirects the retired /broker route to the portfolio page', () => {
    renderRoute('/broker')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('Portfolio Page')).toBeInTheDocument()
  })

  it('routes /trade-desk through the shell', () => {
    renderRoute('/trade-desk')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('Futures Playbook Page')).toBeInTheDocument()
  })

  it('routes /rsi-cross through the shell', () => {
    renderRoute('/rsi-cross')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('RSI Cross Dashboard Page')).toBeInTheDocument()
  })

  it('routes /rsi-cross/screener through the shell', () => {
    renderRoute('/rsi-cross/screener')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('RSI Cross Screener Page')).toBeInTheDocument()
  })

  it('routes /rsi-cross/symbol/RELIANCE through the shell', () => {
    renderRoute('/rsi-cross/symbol/RELIANCE')

    expect(screen.getByTestId('app-shell')).toBeInTheDocument()
    expect(screen.getByText('RSI Cross Symbol Page')).toBeInTheDocument()
  })
})
