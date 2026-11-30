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

// One compact tool card. Clicking it opens what was asked and what came back,
// with the file and owner of a context-layer answer.
export function StepCard({ step }: Readonly<{ step: CopilotStep }>) {
  const Icon = step.kind in ICONS ? ICONS[step.kind] : FileText;
  return (
    <details className={`copilot-step copilot-step-${step.state}`}>
      <summary>
        <Icon aria-hidden="true" />
        <span className="copilot-tool">{step.tool}</span>
        <span className="copilot-input">{step.input}</span>
        <StateMark state={step.state} seconds={step.seconds} />
        <ChevronDown className="copilot-chevron" aria-hidden="true" />
      </summary>
      <div className="copilot-step-body">
        <p>{step.result}</p>
        {step.sources.length > 0 && (
          <p className="muted">
            {step.sources
              .map((source) => `${source.file} (${source.owner})`)
              .join(", ")}
          </p>
        )}
      </div>
    </details>
  );
}
