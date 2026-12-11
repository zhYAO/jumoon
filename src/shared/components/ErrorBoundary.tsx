import { Component, type ReactNode } from 'react';

function chunkFailure(error: unknown) {
  const value = error as { name?: string; message?: string } | null;
  return /ChunkLoadError|Loading (?:CSS )?chunk|Failed to fetch dynamically imported module/i.test(
    [value?.name, value?.message, typeof error === 'string' ? error : ''].join(' '),
  );
}

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError(_error: unknown) { return { failed: true }; }

  private onRejection = (event: PromiseRejectionEvent) => {
    if (chunkFailure(event.reason)) {
      event.preventDefault();
      this.setState({ failed: true });
    }
  };

  private onError = (event: ErrorEvent) => {
    if (chunkFailure(event.error ?? event.message)) this.setState({ failed: true });
  };

  componentDidMount() {
    window.addEventListener('unhandledrejection', this.onRejection);
    window.addEventListener('error', this.onError);
  }

  componentWillUnmount() {
    window.removeEventListener('unhandledrejection', this.onRejection);
    window.removeEventListener('error', this.onError);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return <main role="alert">
      <h1>页面加载失败</h1>
      <p>请重新加载页面以获取最新内容。</p>
      <button type="button" onClick={() => window.location.reload()}>重新加载页面</button>
    </main>;
  }
}
