import { Component, type ErrorInfo, type ReactNode } from 'react'
import { request } from './bridge'

type Props = {
  children: ReactNode
  scope?: 'app' | 'page'
  resetKey?: string
  onReset?: () => void
}

type State = { error: Error | null }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Muse Desk UI error:', error, info.componentStack)
  }

  componentDidUpdate(prevProps: Props) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null })
    }
  }

  private retry = () => {
    this.setState({ error: null })
    this.props.onReset?.()
  }

  render() {
    if (!this.state.error) return this.props.children
    const isApp = this.props.scope === 'app'
    const card = (
      <section className="surface desk-card" role="alert">
        <h2>{isApp ? 'Muse Desk 界面遇到异常' : '当前页面渲染失败'}</h2>
        <small>已拦截异常，避免界面白屏。可尝试切换其他页面、重试或查看运行日志。</small>
        <p className="hint">{this.state.error.message || '未知界面错误'}</p>
        <div className="desk-actions">
          <button type="button" className="button primary" onClick={this.retry}>
            {isApp ? '重试' : '返回账号工作台'}
          </button>
          {isApp && (
            <button type="button" className="button" onClick={() => window.location.reload()}>
              刷新界面
            </button>
          )}
          <button type="button" className="button" onClick={() => void request('openLog').catch(() => {})}>
            查看运行日志
          </button>
        </div>
      </section>
    )
    return isApp ? <main className="desk-gate">{card}</main> : card
  }
}
