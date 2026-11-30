import { Bot, PanelRightClose, Plus } from "lucide-react";
import type { CopilotConversation } from "../../copilotTypes";

// The sidebar's top bar: a new conversation, the earlier ones, and a way to
// collapse the panel to a tab.
export function CopilotHeader({
  conversations,
  choose,
  newConversation,
  collapse,
}: Readonly<{
  conversations: CopilotConversation[];
  choose: (id: string) => void;
  newConversation: () => void;
  collapse: () => void;
}>) {
  return (
    <>
      <div className="copilot-header">
        <span className="copilot-title">
          <Bot aria-hidden="true" /> Copilot
        </span>
        <button
          type="button"
          className="copilot-icon-button"
          aria-label="New conversation"
          title="New conversation"
          onClick={newConversation}
        >
          <Plus aria-hidden="true" />
        </button>
        <button
          type="button"
          className="copilot-icon-button"
          aria-label="Collapse the Copilot"
          onClick={collapse}
        >
          <PanelRightClose aria-hidden="true" />
        </button>
      </div>
      {conversations.length > 1 && (
        <details className="copilot-history">
          <summary>Earlier conversations ({conversations.length})</summary>
          <ul>
            {conversations.map((item) => (
              <li key={item.conversation_id}>
                <button
                  type="button"
                  onClick={() => {
                    choose(item.conversation_id);
                  }}
                >
                  {item.title}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
