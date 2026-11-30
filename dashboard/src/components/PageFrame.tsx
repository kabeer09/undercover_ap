import type { ReactNode } from "react";
import { CopilotSidebar } from "./Copilot/CopilotSidebar";
import { Header } from "./Header";

// Every signed-in page's frame: the header, the page and the Copilot sidebar.
export function PageFrame({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <>
      <Header />
      <div className="page-frame">
        <main className="page">{children}</main>
        <CopilotSidebar />
      </div>
    </>
  );
}
