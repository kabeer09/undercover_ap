import {
  Check,
  ChevronDown,
  CircleAlert,
  ClipboardList,
  Database,
  FileText,
  LoaderCircle,
  ShieldCheck,
  Sparkles,
  Users,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { CopilotStep } from "../../copilotTypes";

const ICONS: Record<string, LucideIcon> = {
  claims: ClipboardList,
  customers: Users,
  context: Database,
  work: ShieldCheck,
  memory: Sparkles,
  action: Check,
};

// The Copilot's checks have code names. Show what each one means in plain English
// so anyone can follow the answer; the code name stays in the opened card so a
// handler can still trace where it came from.
const LABELS: Record<string, { title: string; about: string }> = {
  get_settings: {
    title: "Checked the rules",
    about: "Looked at the approval limit and the goals for this project.",
  },
  list_claims: {
    title: "Looked at the queue",
    about: "Listed the claims and where each one stands.",
  },
  get_claim: {
    title: "Opened a claim",
    about: "Read one claim's details, including its decision and payout.",
  },
  list_steps: {
    title: "Read the claim history",
    about: "Looked at the steps already taken on a claim.",
  },
  get_policy: {
    title: "Read the policy",
    about: "Checked what the customer's insurance policy covers.",
  },
  find_customer: {
    title: "Found the customer",
    about: "Looked up the customer and their earlier claims.",
  },
  get_latest_dispatch: {
    title: "Checked the last run",
    about: "Looked at the most recent batch of claim work.",
  },
  list_evaluations: {
    title: "Looked at past checks",
    about: "Listed the evaluations that have been run.",
  },
  over_limit_payments: {
    title: "Checked payouts needing approval",
    about: "Found payouts above the limit that need a senior's sign-off.",
  },
  work_the_queue: {
    title: "Started work on the queue",
    about: "Asked the agent to work the waiting claims.",
  },
  check_success_criteria: {
    title: "Checked the goals",
    about: "Looked at whether the accuracy and speed targets are met.",
  },
  send_back: {
    title: "Sent a claim back",
    about: "Returned a decision to the agent with a note.",
  },
  sign_off: {
    title: "Signed off a payout",
    about: "Approved a payout that was waiting for a senior handler.",
  },
  answer_confirmation: {
    title: "Answered a question",
    about: "Recorded your answer to the Copilot's question.",
  },
  health: {
    title: "Checked the service",
    about: "Made sure the app is available.",
  },
  lookup_term: {
    title: "Looked up a policy word",
    about: "Checked what a word or phrase means in the wording.",
  },
  describe_fields: {
    title: "Checked the claim fields",
    about: "Looked at the fields recorded on a claim.",
  },
  get_plan: {
    title: "Read the plan details",
    about: "Read the details of the customer's plan.",
  },
  get_claim_rules: {
    title: "Read the claim rules",
    about: "Read the rules for this kind of claim.",
  },
  search_reference_data: {
    title: "Searched the reference data",
    about: "Looked through the reference tables for matching information.",
  },
  search_documents: {
    title: "Searched the documents",
    about: "Searched the policy wording and claims manual.",
  },
  read_section: {
    title: "Read a section of the manual",
    about: "Opened one numbered section of the wording or manual.",
  },
  recall_memory: {
    title: "Remembered an earlier claim",
    about: "Looked at what we remember about this customer.",
  },
};

// A Gateway tool's name can carry a prefix such as "undercover-context___".
function labelFor(tool: string) {
  const name = tool.split("___").pop() ?? tool;
  return LABELS[name] ?? { title: name.replace(/_/g, " "), about: "" };
}

function StateMark({
  state,
  seconds,
}: Readonly<{ state: string; seconds: number }>) {
  if (state === "working") {
    return <LoaderCircle className="copilot-spin" aria-hidden="true" />;
  }
  if (state === "done") {
    return <span className="muted">{seconds.toFixed(1)}s</span>;
  }
  return <CircleAlert aria-hidden="true" />;
}

// One compact tool card. Clicking it opens what the check means and what came
// back, with the file and owner of a context-layer answer.
export function StepCard({ step }: Readonly<{ step: CopilotStep }>) {
  const Icon = step.kind in ICONS ? ICONS[step.kind] : FileText;
  const label = labelFor(step.tool);
  return (
    <details className={`copilot-step copilot-step-${step.state}`}>
      <summary>
        <Icon aria-hidden="true" />
        <span className="copilot-tool">{label.title}</span>
        <span className="copilot-input">{step.input}</span>
        <StateMark state={step.state} seconds={step.seconds} />
        <ChevronDown className="copilot-chevron" aria-hidden="true" />
      </summary>
      <div className="copilot-step-body">
        {label.about && <p className="muted">{label.about}</p>}
        <p>{step.result}</p>
        {step.sources.length > 0 && (
          <p className="muted">
            {step.sources
              .map((source) => `${source.file} (${source.owner})`)
              .join(", ")}
          </p>
        )}
        <p className="muted">Behind the scenes: {step.tool}</p>
      </div>
    </details>
  );
}
