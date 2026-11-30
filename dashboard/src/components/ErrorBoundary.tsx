import { Component } from "react";
import type { ReactNode } from "react";

// A panel that fails to render should not take the whole page down with it.
export class ErrorBoundary extends Component<
  Readonly<{ children: ReactNode }>,
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    const content = this.state.failed ? (
      <p className="message" role="status">
        This panel couldn't be shown. Reload the page to try again.
      </p>
    ) : (
      this.props.children
    );
    return <>{content}</>;
  }
}
