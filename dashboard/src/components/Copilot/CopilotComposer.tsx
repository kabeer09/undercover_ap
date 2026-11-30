import { Send } from "lucide-react";

// The foot of the sidebar. Enter sends, Shift+Enter adds a line, and the box
// asks for an answer first while a confirmation card waits.
export function CopilotComposer({
  message,
  setMessage,
  busy,
  needsAnswer,
  send,
  handlerName,
}: Readonly<{
  message: string;
  setMessage: (text: string) => void;
  busy: boolean;
  needsAnswer: boolean;
  send: () => void;
  handlerName: string;
}>) {
  return (
    <div className="copilot-composer">
      <label htmlFor="copilot-ask">
        {needsAnswer ? "Answer the confirmation first" : "Ask the Copilot"}
      </label>
      <div className="copilot-input-row">
        <textarea
          id="copilot-ask"
          rows={2}
          value={message}
          disabled={busy || needsAnswer}
          placeholder="Ask about a claim, the queue or the pilot"
          onChange={(event) => {
            setMessage(event.target.value);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              send();
            }
          }}
        />
        <button
          type="button"
          className="copilot-send"
          aria-label="Send"
          disabled={busy || needsAnswer || message.trim() === ""}
          onClick={send}
        >
          <Send aria-hidden="true" />
        </button>
      </div>
      <p className="muted copilot-signed-in">Signed in as {handlerName}</p>
    </div>
  );
}
