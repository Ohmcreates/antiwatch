import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return {
      hasError: true,
      message: error.message || "Unexpected rendering error.",
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Project Watch UI ErrorBoundary:", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-[#F7F7F2] flex items-center justify-center p-6">
          <div className="pw-card max-w-lg w-full p-8 space-y-4 border-l-4 border-l-[#D65A5A]">
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#D65A5A]">
              Application Recovery
            </p>
            <h1 className="font-editorial-serif text-3xl text-[#101827]">
              Unable to render this view
            </h1>
            <p className="text-sm text-[#475569]">{this.state.message}</p>
            <button
              type="button"
              onClick={() => window.location.assign("/")}
              className="btn-primary"
            >
              Return to overview
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
