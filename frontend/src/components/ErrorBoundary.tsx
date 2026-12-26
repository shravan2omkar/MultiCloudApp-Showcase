import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Keep client diagnostics minimal; no user data or tokens are logged.
    console.error("Unhandled UI error", error.message, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="page-center" role="alert">
          <div className="auth-card error-boundary">
            <p className="eyebrow">Application error</p>
            <h1>Something went wrong</h1>
            <p className="muted">
              The interface hit an unexpected error. Your account data and cloud resources were not changed.
            </p>
            <div className="inline-actions wrap">
              <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
                Reload the app
              </button>
              <a className="btn btn-secondary" href="/">
                Return to landing page
              </a>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
