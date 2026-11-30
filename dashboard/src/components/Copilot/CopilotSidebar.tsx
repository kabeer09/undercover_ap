import { use, useEffect, useState } from "react";
import { Bot } from "lucide-react";
import { HandlerContext } from "../../handler";
import { CopilotComposer } from "./CopilotComposer";
import { CopilotHeader } from "./CopilotHeader";
import { CopilotTurnView } from "./CopilotTurnView";
import { useCopilot } from "./useCopilot";

const OPEN_KEY = "undercover-copilot-open";
const POLL_MS = 1000;
const SUGGESTIONS = [
  "What needs me today?",
  "Why does the held claim need me?",
  "Are we meeting the success criteria we agreed?",
];

function Collapsed({ open }: Readonly<{ open: () => void }>) {
  return (
    <button
      type="button"
      className="copilot-tab"
      aria-label="Open the Copilot"
      onClick={open}
    >
      <Bot aria-hidden="true" />
    </button>
  );
}

function Empty({
  first,
  choose,
}: Readonly<{ first: string; choose: (q: string) => void }>) {
  return (
    <div className="copilot-empty">
      <p>Hello {first}. How can I help with the claims today?</p>
      <ul>
        {SUGGESTIONS.map((question) => (
          <li key={question}>
            <button
              type="button"
              onClick={() => {
                choose(question);
              }}
            >
              {question}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function CopilotSidebar() {
  const handler = use(HandlerContext);
  const [isOpen, setIsOpen] = useState(
    () => localStorage.getItem(OPEN_KEY) !== "closed",
  );
  const {
    conversations,
    currentId,
    message,
    setMessage,
    error,
    sending,
    start,
    poll,
    choose,
    send,
    answer,
    newConversation,
  } = useCopilot();

  useEffect(() => {
    if (!isOpen) return;
    start();
  }, [isOpen, start]);

  const conversation = conversations.find(
    (item) => item.conversation_id === currentId,
  );
  const active = conversation?.turns.at(-1);
  const needsAnswer = active?.status === "waiting_for_confirmation";
  const busy = sending || active?.status === "working";

  useEffect(() => {
    if (!isOpen || !currentId || !busy) return;
    const timer = window.setInterval(() => {
      poll(currentId);
    }, POLL_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [isOpen, currentId, busy, poll]);

  function rememberOpen(value: boolean) {
    setIsOpen(value);
    localStorage.setItem(OPEN_KEY, value ? "open" : "closed");
  }

  if (!isOpen)
    return (
      <Collapsed
        open={() => {
          rememberOpen(true);
        }}
      />
    );

  const turns = conversation?.turns ?? [];
  return (
    <aside className="copilot" aria-label="UnderCover Copilot">
      <CopilotHeader
        conversations={conversations}
        choose={choose}
        newConversation={() => {
          void newConversation();
        }}
        collapse={() => {
          rememberOpen(false);
        }}
      />
      <div className="copilot-thread" aria-live="polite">
        {turns.length === 0 && (
          <Empty
            first={handler?.name.split(" ")[0] ?? "there"}
            choose={setMessage}
          />
        )}
        {turns.map((turn) => (
          <CopilotTurnView
            turn={turn}
            key={turn.turn_id}
            onAnswer={(decision) => {
              void answer(decision);
            }}
          />
        ))}
      </div>
      {error && (
        <p className="copilot-failure" role="status">
          {error}
        </p>
      )}
      <CopilotComposer
        message={message}
        setMessage={setMessage}
        busy={busy}
        needsAnswer={needsAnswer}
        send={() => {
          void send();
        }}
        handlerName={handler?.name ?? "a handler"}
      />
    </aside>
  );
}
