import type { ReactNode } from "react";
import { CopilotSidebar } from "./Copilot/CopilotSidebar";
import { ErrorBoundary } from "./ErrorBoundary";
import { Header } from "./Header";

// Every signed-in page's frame: the header, the page and the Copilot sidebar.
// Either panel can fail on its own without blanking the other.
export function PageFrame({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <>
      <ErrorBoundary>
        <Header />
      </ErrorBoundary>
      <div className="page-frame">
        <ErrorBoundary>
          <main className="page">{children}</main>
        </ErrorBoundary>
        <ErrorBoundary>
          <CopilotSidebar />
        </ErrorBoundary>
      </div>
    </>
  );
}
