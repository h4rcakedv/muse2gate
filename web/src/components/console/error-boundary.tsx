import { Component, type ErrorInfo, type ReactNode } from "react";
import { RefreshCw, TriangleAlert } from "lucide-react";
import { Button } from "@/components/motion/button/base";
import { Mark } from "@/components/console/primitives";
import { m2t } from "@/lib/language";


interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

const CHUNK_ERROR = /dynamically imported module|Loading chunk|ChunkLoadError|Failed to fetch|Importing a module script failed/i;

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(m2t("uiRenderingFailed"), error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const chunkFailure = CHUNK_ERROR.test(`${error.name} ${error.message}`);
    return (
      <div className="error-boundary" role="alert">
        <div className="error-boundary-card">
          <div className="error-boundary-head">
            <Mark className="error-boundary-logo" />
            <span className="error-boundary-icon" aria-hidden="true"><TriangleAlert size={18} /></span>
          </div>
          <div>
            <h2>{chunkFailure ? m2t("thePageResourcesHaveBeenUpdated") : m2t("pageDisplayError")}</h2>
            <p>{chunkFailure ? m2t("aNewVersionOfTheApp") : m2t("anErrorHasOccurredOnThe")}</p>
          </div>
          <Button onClick={() => window.location.reload()}>
            <RefreshCw size={15} />{m2t("reload")}
          </Button>
        </div>
      </div>
    );
  }
}
