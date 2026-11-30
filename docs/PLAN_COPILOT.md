# Plan: the UnderCover Copilot

This plan builds the Copilot in `docs/COPILOT.md` on the product as it stands. It follows `docs/PROCESS.md`, writes its tick boxes here, and commits at the end of each of six phases. It leaves the claim agent, the dispatcher and the improver alone.

When it is done, a signed-in handler can open a sidebar on every dashboard page, ask questions in plain English, get answers with figures read from our records, start dispatches and evaluations, send decisions back and sign off a held payout after confirming. The Copilot runs as its own AgentCore app, acts with the handler's sign-in on every call, and keeps each conversation's state and steps in Supabase.

## Sidenote from the brief (included as asked)

> For consistency with the course, please build the Copilot the way the course has built its agents. Its agent loop is a LangGraph `StateGraph` written by hand: a node that calls the model, LangGraph's `ToolNode`, and the loop between them, with a `PostgresSaver` checkpointer, as in `labs/week2day3.ipynb` and the claim agent's graph. Please don't use LangChain's `create_agent` for it. The pause before a sign-off is an `interrupt()` in a node of its own, resumed with `Command(resume=...)`, since LangGraph runs an interrupted node again from the top when it resumes, as the claim agent's wait for a handler is a node of its own. The handler's sign-in reaches the graph and its tools in the graph's context (`context_schema`, read through `ToolRuntime`), never in the config, whose values LangGraph saves with each checkpoint. The Copilot is an AgentCore app of its own, made with `BedrockAgentCoreApp`, with one entrypoint and each turn's work registered as an async task, as the claim agent's AgentCore app does, and it is synchronous throughout, as the claim agent is. `labs/week3day4_lab1.ipynb` and `labs/undercoverlab/` show a pause in one Runtime session resumed in another. Its memory is `AgentCoreMemoryStore` as a LangGraph store, as the claim agent's memory is, with the Memory itself made as in `labs/week3day3.ipynb`. It reaches the context layer over MCP with `MultiServerMCPClient`, as in `labs/week2day2.ipynb`, and through the Gateway as in `labs/week3day2_lab2.ipynb` and `labs/week3day3.ipynb`. `labs/week3day4_lab2.ipynb` deploys the claim agent and points the app at it, and `labs/week3day5_lab1.ipynb` deploys the Copilot beside it, so please match the names that notebook uses. Read these notebooks without running them. Where a notebook and this document differ, follow this document. Include this sidenote in your plan too.

## Design

### Parts and who uses what

The Copilot is a part of its own in `agent/copilot/`, beside the claim agent's parts, so the platform team's package of `runtime/` and `agent/` still contains it.

- `backend/copilot.py`: one `APIRouter` with every conversation, turn and step operation under `/api/copilot`. It owns the three tables and the one-turn-at-a-time rule. It is the only router that writes them.
- `backend/copilot_service.py`: the one module that asks the Copilot's AgentCore app to work a turn or answer a confirmation, on the laptop at `UNDERCOVER_COPILOT` or through boto3 at `UNDERCOVER_COPILOT_RUNTIME`. It retries the Runtime conflict that means a session is starting or stopping.
- `backend/instructions/copilot.md`: the Copilot's instructions, served by the backend with its model, the way `get_screening` names the check's model.
- `agent/copilot/api.py`: the one client for the Copilot's backend operations. It sends the handler's sign-in, read from the turn's context, in an `Authorization: Bearer` header on every call. It never reads or sends `UNDERCOVER_API_KEY`.
- `agent/copilot/context.py`: builds the Copilot's tools. It takes the context layer's seven tools through the claim agent's one route (`agent/gateway.py` when `UNDERCOVER_GATEWAY_URL` is set, else `agent/direct.py` and `agent/mcp_tools.py`), but on the Gateway it takes only the context tools, never the app's six agent operations.
- `agent/copilot/tools.py`: the Copilot's tools — the app's reads and actions through `agent/copilot/api.py`, and the context layer's seven lookups through `agent/copilot/context.py`. Each tool reads the handler's id, name and sign-in from `ToolRuntime`.
- `agent/copilot/graph.py`: a hand-written LangGraph `StateGraph` with a model node, a `ToolNode`, a pause node of its own for sign-off and a memory node. Its `context_schema` carries the handler's sign-in; nothing about the handler goes in the config or the saved checkpoints. A turn makes at most 25 model calls.
- `agent/copilot/memory.py`: the one place with `UNDERCOVER_COPILOT_MEMORY_ID`, using `AgentCoreMemoryStore` with a namespace for each handler.
- `agent/copilot/entrypoint.py` and `agent/copilot/work.py`: the Copilot's own `BedrockAgentCoreApp`. One entrypoint with a discriminated union of payloads, readiness on the first request, each turn registered as an async task, and synchronous work. `runtime/copilot_main.py` starts it on Runtime.
- `dashboard/src/components/Copilot/`: the sidebar and its cards. It talks only to `dashboard/src/api.ts`, which gains one function per new backend operation. `dashboard/src/auth.ts` renews the handler's sign-in before each message or answer when it has less than 20 minutes left.

The sign-in goes dashboard → app → Copilot → app on every call. It is never written to a conversation, a step, the memory or a log. The backend checks it on every operation as it does for the dashboard; the Copilot itself also reads `GET /api/me` at the start of a turn and an answer, before any model call, and refuses to go on if the app refuses the sign-in.

### Tables

- `copilot_conversations`: id (a valid Runtime session id, at least 33 characters), handler id, title from the first question, created and updated times.
- `copilot_turns`: id, conversation id, status (`working`, `waiting_for_confirmation`, `done`, `failed`, `stopped`), start time, last-heard time, answer, model calls, cost, seconds, failure reason and the confirmation card's contents.
- `copilot_steps`: id, turn id, kind, tool name, main input, what came back, state (`working`, `done`, `refused`, `failed`), seconds and created time, with the context files a lookup came from.

All three are reset by `npm run seed`. A conversation belongs to the handler whose id it holds; every read and write checks that id against the signed-in handler.

### Reads and actions the app gains

New reads, all for a signed-in handler: a customer by id and by name, the Copilot's model and instructions, and a count of queue claims paid over the approval limit with how many carry a handler's sign-off. The rest of the reads and all four actions already exist for the dashboard; the Copilot calls them with the handler's sign-in, never the agent's key.

### Waiting, success criteria and confirmation

Starting a dispatch or an evaluation returns its id; the Copilot polls the handler's read operations every few seconds in code, for at most 15 minutes. The three success criteria are computed in code from the evaluation's measures, the accuracy objective in Settings and the app's over-limit count, with the model writing only the words around the figures. A sign-off pauses the graph with `interrupt()` in a node of its own, after a code check that this handler may sign off that claim; the confirmation card is read from our records. Answering the card resumes the graph on a fresh build from the saved checkpoint, with the handler's sign-in read again from the app before any model call.

### Checks against the code standards

One way to call each service, with each URL written once; each part keeps to its own job and does not borrow another's helpers; the framework's own way for LangGraph, FastAPI, MCP, React and Supabase; functions that do one job; instructions written as goals, not steps; no optional inputs on API operations; all Python through `uv run`; TypeScript strict with no `any`; everything working on Windows and with checks that never read `.env` or call a model, AWS, Supabase Auth or the Gateway.

## Phase 1: The app's records and the missing reads

Build the three tables, seeding and the `APIRouter`, with tests. Add the three success criteria to `docs/SPEC.md`.

- [x] `uv run -m backend.seed` creates and empties the three Copilot tables; `npm run seed` does the same on Supabase
- [x] A signed-in handler can create a conversation, list their own conversations, read one with its turns and steps, and is refused another handler's (404)
- [x] `GET /api/copilot/config` names the Copilot's model (`openai/gpt-6-luna` at low reasoning, or `MODEL_NAME`) and serves its instructions as goals
- [x] A handler can find a customer by id or by name, and read the count of over-limit payouts with their sign-offs
- [x] Each new operation has an `operation_id`, a one-line docstring and no optional inputs; the OpenAPI rules test passes
- [x] One turn at a time: a second message on a working conversation is refused with 409 naming the turn
- [x] pytest covers each new rule with the stub handler, and `npm run check` passes
- [x] `docs/SPEC.md` lists the three success criteria

## Phase 2: The Copilot app and the app's call to it

Build `backend/copilot_service.py`, `agent/copilot/entrypoint.py`, `agent/copilot/work.py` and `runtime/copilot_main.py`; add the second runtime to `agentcore/`, the dev script, and the docs.

- [x] The Copilot's health check answers `{"healthy": true}` through `runtime/copilot_main.py` with only the `runtime` group installed (`npm run check:runtime`)
- [x] On the laptop the Copilot listens only on `127.0.0.1:8081` and asks for no key; `npm run dev` starts it
- [x] A turn starts a Runtime session named after the conversation id; a Conflict is retried a few times over a few seconds
- [x] With `UNDERCOVER_COPILOT_RUNTIME` set, the app uses boto3 to invoke that runtime and its role may invoke it; otherwise it uses `/invocations`
- [x] The entrypoint gets ready on its first request, registers each turn as an async task and answers at once, and nothing happens at import
- [x] `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md` and `docs/PROCESS.md` describe the second runtime and its part
- [x] Tests cover the health payload, a bad payload (400), the conflict retry and both routes; `npm run check` passes

## Phase 3: The graph, the tools and the handler's sign-in

Build the hand-written graph, its tools, its context route and its memory, with stub-model tests.

- [x] The graph is a `StateGraph` with a model node, a `ToolNode` and a loop between them, capped at 25 model calls; no `create_agent`
- [x] Each turn and each answer starts with `GET /api/me`; a refused sign-in ends the turn before any model call
- [x] Every call to the app carries the handler's sign-in; no call carries the agent's key
- [x] The Copilot can read claims, steps, a claim in full, a policy, a customer by name or id, the latest dispatch, the evaluations and Settings
- [x] It reaches the seven context lookups on the same route as the claim agent; on the Gateway it uses only those tools
- [x] It can start a dispatch or an evaluation, send a decision back, and sign off only after confirmation; anything else says where on the dashboard to do it
- [x] It never reads `data/evals/` handlers' decisions
- [x] The memory is on only with `UNDERCOVER_COPILOT_MEMORY_ID`, keeps a namespace per handler, looks up at the start of a turn and saves only the handler's message and answer at the end
- [x] Steps appear through the app as they happen, with their kind, name, main input, state, time and sources
- [x] Stub-model tests cover the loop, tools, sign-in passed and never saved, the agent key never sent, memory lookup/save and a refusal passed on; `npm run check` passes

## Phase 4: Waiting, confirmation and finished turns

Build the pause, the answer, the wait for the agent's work and the success-criteria answer.

- [x] Starting work passes on the app's refusal, then polls a handler's read every few seconds in code; after 15 minutes it says the work is still going and where to follow it
- [x] After a dispatch it reports held payouts, referred and left-for-handler claims, and sent-back claims not yet worked
- [x] Before pausing it checks in code that the handler may sign off that claim; a handler who may not is told so and sees no card
- [x] The card's claim, customer, amount and reason come from our records, not the model
- [x] The pause is saved; after a reload or on another day the turn carries on from the saved state and nothing before the pause is repeated
- [x] Cancel says nothing was signed off and asks what they would like instead; while a card waits, the message box asks for an answer first
- [x] The success-criteria answer starts a whole held-out evaluation with the settings' agents, waits, and gives three rows — straight through ≥ 70%, accuracy ≥ the Settings objective, and over-limit payouts all signed off — with every figure from our records
- [x] A failed or stopped evaluation gives no figures for the first two criteria but still reports the third; with no over-limit payments it says why the third is met
- [x] One turn at a time, a failed turn ends with a short message, a turn working 20 minutes after it started or after its answer is shown as stopped, and a handler can carry on after any of these
- [x] Tests cover the wait, a refusal, the confirmation (accept and Cancel), a fresh graph resuming the saved state, the success criteria (met, failed evaluation, none paid), one turn at a time, a failed turn and a stopped turn; `npm run check` passes

## Phase 5: The sidebar

Build the chat UI and its end-to-end tests.

- [x] A sidebar on the right of every signed-in page, open on first sign-in, collapsible to a slim tab, with the choice remembered in the browser
- [x] On a narrow window it opens over the page; the page beside it stays usable and shows changes as usual; existing end-to-end tests pass with it open
- [x] Messages on the right, answers on the left, answers in markdown with short paragraphs, lists and small tables, and claim ids linking to the claim page
- [x] Tool cards arrive as they happen, with a kind icon, name, main input and working/done/refused state, expand to what was asked and came back, and action cards stand out; a working indicator shows between steps
- [x] Cards are polled about once a second while a turn works, not while idle; the full answer appears at the end with model calls, cost and seconds in small print
- [x] An empty conversation greets the handler by first name with suggested questions; the header has New conversation and earlier conversations, newest first, titled by the first question
- [x] The box says "Ask the Copilot", Enter sends, Shift+Enter adds a line, it is disabled while working, and it asks for an answer first when a confirmation waits; the foot says "Signed in as" with the handler's name
- [x] The sign-in is renewed when it has less than 20 minutes left, before a message or an answer
- [x] Brand fonts, colors, icons and light/dark mode follow `docs/BRAND.md`
- [x] Vitest covers the sidebar and cards; Playwright drives a stand-in Copilot through a lookup, an action, a refusal, a confirmation and a formatted answer; `npm run check` passes

## Phase 6: Live checks and final documentation

Reseed once, then do the live runs and bring every document up to date.

- [ ] After one `npm run seed`, the five questions of the handover conversation work as Dana Whitfield on the direct route with memory off, in one conversation, with every figure checked against the Scoreboard and the claim pages
- [ ] The same conversation is picked up after restarting `npm run dev`
- [ ] Signed in as Marcus Oyelaran, a request to sign off is declined with the reason
- [ ] The sidebar is checked in light and dark mode with the Playwright MCP server, and the spend is reported
- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/STATUS.md` describe the product as it now is
- [ ] The whole branch is reviewed against the starting point, the review's findings are fixed, and the result is reported

## Not in this plan

Streaming answers word by word, stopping a turn partway, reading the claim agent's memory of customers, sharing/renaming/deleting conversations, changing settings or improvement rounds through the Copilot, Langfuse tracing for the Copilot, and creating anything on AWS (the deployment notebook does that).
