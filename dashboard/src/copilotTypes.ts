import type { Source } from "./api";

// The Copilot's conversations, turns and steps, kept apart from api.ts.

export type TurnStatus =
  "working" | "waiting_for_confirmation" | "done" | "failed" | "stopped";

export type StepState = "working" | "done" | "refused" | "failed";

export interface Confirmation {
  claim_id: string;
  customer_name: string;
  payout: number;
  reason: string;
}

export interface CopilotStep {
  step_id: number;
  turn_id: string;
  kind: string;
  tool: string;
  input: string;
  result: string;
  state: StepState;
  seconds: number;
  created_at: string;
  sources: Source[];
}

export interface CopilotTurn {
  turn_id: string;
  conversation_id: string;
  status: TurnStatus;
  question: string;
  answer: string | null;
  model_calls: number;
  cost: number;
  seconds: number;
  failure: string | null;
  confirmation: Confirmation | null;
  started_at: string;
  steps: CopilotStep[];
}

export interface CopilotConversation {
  conversation_id: string;
  handler_id: string;
  title: string;
  created_at: string;
  turns: CopilotTurn[];
}
