import { Component, type ErrorInfo, type ReactNode } from 'react'

// A render error used to unmount the whole tree to a blank window. Show what failed instead.
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Gyrus render error', error, info.componentStack)
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div style={{ padding: 24, color: 'var(--text)', fontFamily: 'monospace', fontSize: 'calc(var(--text-scale) * 13px)', lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>
        <h2 style={{ margin: '0 0 12px', color: 'var(--warn)' }}>Gyrus hit an error while drawing</h2>
        {error.stack || error.message}
        <p>
          <button onClick={() => location.reload()}>Reload</button>
        </p>
      </div>
    )
  }
}
