import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router";
import type { Handler } from "../../api";
import type { CopilotConversation } from "../../copilotTypes";
import { HandlerContext } from "../../handler";
import { sent, stubApi } from "../../testing";
import { CopilotSidebar } from "./CopilotSidebar";
import { Markdown } from "./Markdown";

const dana: Handler = {
  handler_id: "HND-01",
  name: "Dana Whitfield",
  role: "Senior Claims Handler",
  email: "dana.whitfield@undercover.example",
  can_approve_over_limit: true,
};

const conversation: CopilotConversation = {
  conversation_id: "conversation-1",
  handler_id: "HND-01",
  title: "What needs me today?",
  created_at: "2026-11-30T09:00:00+00:00",
  turns: [
    {
      turn_id: "turn-1",
      conversation_id: "conversation-1",
      status: "done",
      question: "What needs me today?",
      answer:
        "**One claim** needs you: [CLM-1003](/claims/CLM-1003).\n\n| Claim | Payout |\n| --- | --- |\n| CLM-1003 | $3,750.00 |",
      model_calls: 3,
      cost: 0.02,
      seconds: 4.5,
      failure: null,
      confirmation: null,
      started_at: "2026-11-30T09:00:00+00:00",
      steps: [
        {
          step_id: 1,
          turn_id: "turn-1",
          kind: "claims",
          tool: "list_claims",
          input: "",
          result: "25 claims",
          state: "done",
          seconds: 0.4,
          created_at: "2026-11-30T09:00:01+00:00",
          sources: [],
        },
      ],
    },
  ],
};

function renderSidebar() {
  render(
    <MemoryRouter>
      <HandlerContext.Provider value={dana}>
        <CopilotSidebar />
      </HandlerContext.Provider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  localStorage.setItem("undercover-copilot-open", "open");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("the Copilot sidebar", () => {
  it("greets a new handler by first name and offers questions", async () => {
    stubApi({
      "GET /api/copilot/conversations": [],
      "POST /api/copilot/conversations": conversation,
    });
    renderSidebar();
    expect(await screen.findByText(/Hello Dana/)).toBeTruthy();
    expect(screen.getByText("What needs me today?")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getByLabelText("Ask the Copilot")).toBeTruthy();
    });
  });

  it("sends a message and shows a tool card and a formatted answer", async () => {
    const fetchMock = stubApi({
      "GET /api/copilot/conversations": [conversation],
      "GET /api/copilot/conversations/conversation-1": conversation,
      "POST /api/copilot/conversations/conversation-1/messages": {
        turn_id: "turn-1",
      },
    });
    renderSidebar();
    const box = await screen.findByLabelText("Ask the Copilot");
    fireEvent.change(box, { target: { value: "Why?" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => {
      expect(
        sent(
          fetchMock,
          "POST /api/copilot/conversations/conversation-1/messages",
        ),
      ).toEqual([{ message: "Why?" }]);
    });
    expect(await screen.findByText("Looked at the queue")).toBeTruthy();
    expect(
      screen.getAllByRole("link", { name: "CLM-1003" })[0].getAttribute("href"),
    ).toBe("/claims/CLM-1003");
    expect(screen.getByText("3 model calls, $0.02, 4.5s")).toBeTruthy();
    expect(screen.getByText("Signed in as Dana Whitfield")).toBeTruthy();
  });

  it("explains a step in plain language when it is opened", async () => {
    stubApi({
      "GET /api/copilot/conversations": [conversation],
      "GET /api/copilot/conversations/conversation-1": conversation,
    });
    renderSidebar();
    const step = await screen.findByText("Looked at the queue");
    fireEvent.click(step);
    expect(
      screen.getByText("Listed the claims and where each one stands."),
    ).toBeTruthy();
    expect(screen.getByText("Behind the scenes: list_claims")).toBeTruthy();
  });

  it("asks for an answer first when a confirmation waits", async () => {
    const waiting: CopilotConversation = {
      ...conversation,
      turns: [
        {
          ...conversation.turns[0],
          status: "waiting_for_confirmation",
          answer: null,
          confirmation: {
            claim_id: "CLM-1003",
            customer_name: "Maya Patel",
            payout: 3750,
            reason: "A covered delay",
          },
        },
      ],
    };
    const fetchMock = stubApi({
      "GET /api/copilot/conversations": [waiting],
      "GET /api/copilot/conversations/conversation-1": waiting,
      "POST /api/copilot/conversations/conversation-1/answer": {
        turn_id: "turn-1",
      },
    });
    renderSidebar();
    expect(await screen.findByText("Sign off and pay?")).toBeTruthy();
    expect(screen.getByText("$3,750.00")).toBeTruthy();
    expect(
      screen
        .getByLabelText("Answer the confirmation first")
        .hasAttribute("disabled"),
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Sign off and pay" }));
    await waitFor(() => {
      expect(
        sent(
          fetchMock,
          "POST /api/copilot/conversations/conversation-1/answer",
        ),
      ).toEqual([{ answer: "sign_off" }]);
    });
  });

  it("collapses to a tab and reopens", async () => {
    stubApi({ "GET /api/copilot/conversations": [conversation] });
    renderSidebar();
    await screen.findByLabelText("Collapse the Copilot");
    fireEvent.click(screen.getByLabelText("Collapse the Copilot"));
    expect(localStorage.getItem("undercover-copilot-open")).toBe("closed");
    fireEvent.click(await screen.findByLabelText("Open the Copilot"));
    expect(await screen.findByLabelText("Ask the Copilot")).toBeTruthy();
  });
});

it("renders short markdown tables and links", () => {
  render(
    <MemoryRouter>
      <Markdown
        text={"| Claim | Payout |\n| --- | --- |\n| CLM-1003 | $3,750.00 |"}
      />
    </MemoryRouter>,
  );
  expect(screen.getByRole("table")).toBeTruthy();
  expect(screen.getByRole("link", { name: "CLM-1003" })).toBeTruthy();
});

it("renders a final paragraph with no trailing newline", () => {
  render(
    <MemoryRouter>
      <Markdown text={"**One claim** needs you\n\nAsk Dana to sign off"} />
    </MemoryRouter>,
  );
  expect(screen.getByText(/Ask Dana to sign off/)).toBeTruthy();
});
