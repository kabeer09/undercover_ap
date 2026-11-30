import { Check, LoaderCircle, X } from "lucide-react";
import type { CopilotTurn } from "../../copilotTypes";
import { money } from "../../format";
import { Markdown } from "./Markdown";
import { StepCard } from "./StepCard";

// One turn in the sidebar: the handler's question, the cards that appeared as
// the Copilot worked, a confirmation when one waits, and the finished answer.
export function CopilotTurnView({
  turn,
  onAnswer,
}: Readonly<{
  turn: CopilotTurn;
  onAnswer: (answer: "sign_off" | "cancel") => void;
}>) {
  return (
    <div className="copilot-turn">
      <p className="copilot-question">{turn.question}</p>
      {turn.steps.map((step) => (
        <StepCard step={step} key={step.step_id} />
      ))}
      {turn.status === "working" && turn.steps.length === 0 && (
        <p className="muted copilot-working">
          <LoaderCircle className="copilot-spin" aria-hidden="true" />{" "}
          Working...
        </p>
      )}
      {turn.status === "waiting_for_confirmation" && turn.confirmation && (
        <div
          className="copilot-confirm"
          role="group"
          aria-label="Confirm sign-off"
        >
          <p className="copilot-confirm-title">Sign off and pay?</p>
          <p>
            {turn.confirmation.claim_id} for {turn.confirmation.customer_name}
          </p>
          <p className="copilot-amount">{money(turn.confirmation.payout)}</p>
          <p className="muted">{turn.confirmation.reason}</p>
          <div className="copilot-buttons">
            <button
              type="button"
              onClick={() => {
                onAnswer("sign_off");
              }}
            >
              <Check aria-hidden="true" /> Sign off and pay
            </button>
            <button
              type="button"
              onClick={() => {
                onAnswer("cancel");
              }}
            >
              <X aria-hidden="true" /> Cancel
            </button>
          </div>
        </div>
      )}
      {turn.answer && (
        <>
          <div className="copilot-answer">
            <Markdown text={turn.answer} />
          </div>
          <p className="copilot-cost muted">
            {turn.model_calls} model calls, {money(turn.cost)},{" "}
            {turn.seconds.toFixed(1)}s
          </p>
        </>
      )}
      {turn.failure && (
        <p className="copilot-failure" role="status">
          {turn.failure}
        </p>
      )}
    </div>
  );
}
