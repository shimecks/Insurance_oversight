"use client";

import Link from "next/link";
import { type ReactNode, useState } from "react";

import { actOnClaim } from "@/app/actions";
import { APPEAL_LABEL, DECISION_LABEL, formatDollars, STEP_TITLE } from "@/lib/format";
import type { AppealOutcome, ClaimAction, ClaimStep, Decision, HandlerRow, StageInfo, Suggestion } from "@/lib/types";

import { AgentButton } from "./agent-button";
import styles from "./claim-step.module.css";
import { Choice, LongTextField, MoneyField, TextField } from "./fields";
import { useDecision } from "./use-decision";

type Act = (action: ClaimAction, done: string) => void;
type HandlerChoice = Pick<HandlerRow, "user_id" | "name" | "open_claims">;
type Props = {
  step: ClaimStep;
  /** The person viewing. Must be the one the step is for. */
  userId: string;
  stages: StageInfo[];
  handlers: HandlerChoice[];
  recommendedAmount?: number | null;
  /** The agent is on this claim now, so what it is preparing will appear by itself. */
  working?: boolean;
  next?: string;
};

/** The one thing that stands between a claim and its next stage, and the form to do it. */
export function ClaimStepPanel({ step, userId, stages, handlers, recommendedAmount, working = false, next }: Props) {
  const { decide, pending, error } = useDecision(next);
  const [extra, setExtra] = useState<"documents" | "decision" | null>(null);
  const act: Act = (action, done) =>
    decide(
      () => actOnClaim(step.claim_id, userId, action),
      (result) =>
        result.closed
          ? `${done}. The claim is closed`
          : result.stage.key === step.stage ? done : `${done}. The claim is now in ${result.stage.label}`,
    );
  const form = { step, act, pending };
  const target = stages.find((stage) => stage.key === step.to_stage)?.label ?? "the next stage";
  const head = (text: ReactNode) => (
    <header className={styles.head}>
      <h3>{STEP_TITLE[step.kind]}</h3>
      <p>{text}</p>
    </header>
  );

  const body = () => {
    switch (step.kind) {
      case "assign":
        return (
          <>
            {head("The suggested handler has the fewest open claims.")}
            <HandlerPicker handlers={handlers} first={step.suggested_handler_id} act={act} pending={pending} />
          </>
        );
      case "details":
        return <>{head("The claim can't move on without these.")}<DetailsForm {...form} /></>;
      case "coverage":
        return (
          <>
            {head("If the policy doesn't cover this loss, the claim goes straight to the decision and can only be denied.")}
            <SuggestionBox step={step} working={working} answer={coverageAnswer} />
            <CoverageForm {...form} />
          </>
        );
      case "liability":
        return (
          <>
            {head("Say who or what caused the loss. The claimant doesn't see this.")}
            <SuggestionBox step={step} working={working} answer={(found) => found.finding} />
            <LiabilityForm {...form} />
          </>
        );
      case "amount":
        return (
          <>
            {head("The claimant doesn't see this. They only hear the amount you approve in the decision.")}
            <SuggestionBox
              step={step}
              working={working}
              answer={(found) => (found.amount == null ? null : formatDollars(found.amount))}
            />
            <AmountForm {...form} />
          </>
        );
      case "decision":
        return (
          <>
            {head("The agent makes no suggestion here. Once you decide, it writes the letter for you to check.")}
            <DecisionForm {...form} recommendedAmount={recommendedAmount} />
          </>
        );
      case "letter_facts":
        return <>{head("The letter must state this, and nobody has recorded it yet.")}<LetterFactsForm {...form} /></>;
      case "acknowledgement":
      case "letter":
        if (working) return head("The agent is writing it now.");
        return (
          <>
            {head(step.waiting_for ?? "Nothing is written yet.")}
            {(step.ready || step.stage === "decision") && (
              <div className="row">
                {step.ready && <AgentButton claimId={step.claim_id} label={step.waiting_for ? "Try sending it again" : "Ask the agent to write it"} />}
                {step.stage === "decision" && extra === null && (
                  <button className="button" onClick={() => setExtra("decision")}>Change the decision</button>
                )}
              </div>
            )}
          </>
        );
      case "appeal":
        return (
          <>
            {head("Recommend an outcome. The manager makes the decision.")}
            {step.manager_note && <p><strong>The manager sent it back:</strong> {step.manager_note}</p>}
            <AppealForm {...form} />
          </>
        );
      case "appeal_decision":
        return (
          <>
            {head("This is what the handler recommends. The final letter follows your decision.")}
            <AppealDecision {...form} />
          </>
        );
      case "damage":
      case "move":
        return step.ready && step.to_stage ? (
          <>
            {head("Everything this stage needs is recorded.")}
            <div className="row">
              <button
                className="button primary"
                onClick={() => act({ action: "move", to_stage: step.to_stage! }, "Confirmed")}
                disabled={pending}
              >
                {pending ? "Saving…" : `Move to ${target}`}
              </button>
            </div>
          </>
        ) : (
          head(step.waiting_for)
        );
      case "close":
        return (
          <>
            {head("The final letter was sent, and nothing is left to do.")}
            <div className="row">
              <button className="button primary" onClick={() => act({ action: "close" }, "Done")} disabled={pending}>
                {pending ? "Closing…" : "Close the claim"}
              </button>
            </div>
          </>
        );
      case "documents":
        return (
          <>
            {head(step.waiting_for)}
            <p><Link href="/approvals">See documents waiting to be checked</Link></p>
          </>
        );
      default:
        return head(step.waiting_for);
    }
  };

  return (
    <div className={styles.step}>
      {body()}
      {extra === "decision" && <DecisionForm {...form} recommendedAmount={recommendedAmount} />}
      {step.can_request_documents &&
        (extra === "documents" ? (
          <BackForm {...form} cancel={() => setExtra(null)} />
        ) : (
          <div>
            <button className="button plain" onClick={() => setExtra("documents")}>Go back for more documents</button>
          </div>
        ))}
      {error && <p role="alert" className="error">{error}</p>}
    </div>
  );
}

type FormProps = { step: ClaimStep; act: Act; pending: boolean };
type FrameProps = { label: string; pending: boolean; ready: boolean; submit: () => void; children: ReactNode };

function Form({ label, pending, ready, submit, children }: FrameProps) {
  return (
    <form className={styles.form} onSubmit={(event) => { event.preventDefault(); submit(); }}>
      {children}
      <div className="row">
        <button className="button primary" disabled={pending || !ready}>{pending ? "Saving…" : label}</button>
      </div>
    </form>
  );
}

function coverageAnswer({ policy_active: active, covered }: Suggestion) {
  const say = (value: boolean | null | undefined, yes: string, no: string) => (value == null ? null : value ? yes : no);
  return [
    say(active, "The policy was active.", "The policy was not active."),
    say(covered, "It covers this loss.", "It doesn't cover this loss."),
  ].filter(Boolean).join(" ");
}

type SuggestionProps = { step: ClaimStep; working: boolean; answer: (found: Suggestion) => string | null | undefined };

function SuggestionBox({ step, working, answer }: SuggestionProps) {
  const found = step.suggestion;
  if (working) return <p className="note">The agent is preparing a suggestion. It will appear here.</p>;
  if (!found) {
    return (
      <div className="row"><AgentButton claimId={step.claim_id} label="Ask the agent for a suggestion" /></div>
    );
  }
  const list = (texts: string[]) => <ul>{texts.map((text) => <li key={text}>{text}</li>)}</ul>;
  return (
    <div className={styles.suggestion}>
      <h4>The agent suggests</h4>
      <p>{answer(found) || "The evidence doesn't settle it, so the agent gives no answer."}</p>
      {found.evidence.length > 0 && list(found.evidence)}
      {found.check_first.length > 0 && <><h4>Check first</h4>{list(found.check_first)}</>}
      <div className="row"><AgentButton claimId={step.claim_id} label="Ask again" /></div>
    </div>
  );
}

type PickerProps = { handlers: HandlerChoice[]; first: string | null; act: Act; pending: boolean };

export function HandlerPicker({ handlers, first, act, pending }: PickerProps) {
  const [handlerId, setHandlerId] = useState(first ?? "");
  const name = handlers.find((handler) => handler.user_id === handlerId)?.name;
  return (
    <Form
      label="Assign"
      pending={pending}
      ready={!!handlerId}
      submit={() => act({ action: "assign", handler_id: handlerId }, `Assigned to ${name}`)}
    >
      <Choice
        legend="Handler"
        options={handlers.map((handler) => [handler.user_id, `${handler.name}, ${handler.open_claims} open`])}
        value={handlerId}
        onChange={setHandlerId}
      />
    </Form>
  );
}

function DetailsForm({ step, act, pending }: FormProps) {
  const [policy, setPolicy] = useState("");
  const [lossDate, setLossDate] = useState("");
  return (
    <Form
      label="Save details"
      pending={pending}
      ready={!!policy.trim() || !!lossDate}
      submit={() =>
        act(
          { action: "details", policy_number: policy.trim() || undefined, loss_date: lossDate || undefined },
          "Details saved",
        )
      }
    >
      {step.needs.includes("policy_number") && <TextField label="Policy number" value={policy} onChange={setPolicy} />}
      {step.needs.includes("loss_date") && (
        <TextField label="Loss date" type="date" value={lossDate} onChange={setLossDate} />
      )}
    </Form>
  );
}

type YesNo = "yes" | "no";
const YES_NO: [YesNo, string][] = [["yes", "Yes"], ["no", "No"]];
const asYesNo = (value: boolean | null | undefined): YesNo | "" => (value == null ? "" : value ? "yes" : "no");

function CoverageForm({ step, act, pending }: FormProps) {
  const [active, setActive] = useState(asYesNo(step.suggestion?.policy_active));
  const [covered, setCovered] = useState(asYesNo(step.suggestion?.covered));
  const [reason, setReason] = useState("");
  const refused = active === "no" || covered === "no";
  return (
    <Form
      label="Save coverage"
      pending={pending}
      ready={!!active && !!covered && (!refused || !!reason.trim())}
      submit={() =>
        act(
          {
            action: "coverage",
            policy_active: active === "yes",
            covered: covered === "yes",
            reason: refused ? reason : undefined,
          },
          "Coverage saved",
        )
      }
    >
      <Choice legend="Was the policy active on the loss date?" options={YES_NO} value={active} onChange={setActive} />
      <Choice legend="Does the policy cover this loss?" options={YES_NO} value={covered} onChange={setCovered} />
      {refused && <LongTextField label="Why is there no coverage?" value={reason} onChange={setReason} />}
    </Form>
  );
}

function LiabilityForm({ step, act, pending }: FormProps) {
  const [finding, setFinding] = useState(step.suggestion?.finding ?? "");
  return (
    <Form
      label="Save finding"
      pending={pending}
      ready={!!finding.trim()}
      submit={() => act({ action: "liability", finding }, "Finding saved")}
    >
      <LongTextField label="Liability finding" rows={2} value={finding} onChange={setFinding} />
    </Form>
  );
}

function AmountForm({ step, act, pending }: FormProps) {
  const [amount, setAmount] = useState(step.suggestion?.amount?.toString() ?? "");
  return (
    <Form
      label="Save amount"
      pending={pending}
      ready={amount !== ""}
      submit={() => act({ action: "amount", amount }, "Amount saved")}
    >
      <MoneyField label="Recommended amount" value={amount} onChange={setAmount} />
    </Form>
  );
}

function DecisionForm({ act, pending, recommendedAmount }: FormProps & Pick<Props, "recommendedAmount">) {
  const [decision, setDecision] = useState<Decision | "">("");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const pays = decision === "approved" || decision === "partially_approved";
  const refuses = decision === "denied" || decision === "partially_approved";
  return (
    <Form
      label="Save and write the letter"
      pending={pending}
      ready={!!decision && (!pays || Number(amount) > 0) && (!refuses || !!reason.trim())}
      submit={() =>
        decision &&
        act(
          { action: "decision", decision, amount: pays ? amount : undefined, reason: refuses ? reason : undefined },
          "Decision saved. The agent is writing the letter",
        )
      }
    >
      <Choice
        legend="Decision"
        options={Object.entries(DECISION_LABEL) as [Decision, string][]}
        value={decision}
        onChange={setDecision}
      />
      {pays && (
        <MoneyField
          label="Amount we approve"
          hint={recommendedAmount != null ? `The recommended amount is ${formatDollars(recommendedAmount)}.` : undefined}
          value={amount}
          onChange={setAmount}
        />
      )}
      {refuses && (
        <LongTextField
          label={decision === "denied" ? "Why is it denied?" : "Why is the rest not approved?"}
          hint="The letter explains this to the claimant. The manager must approve the letter too."
          value={reason}
          onChange={setReason}
        />
      )}
    </Form>
  );
}

function LetterFactsForm({ step, act, pending }: FormProps) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const needsAmount = step.needs.includes("approved_amount");
  const needsReason = step.needs.includes("decision_reason");
  return (
    <Form
      label="Save and write the letter"
      pending={pending}
      ready={(!needsAmount || Number(amount) > 0) && (!needsReason || !!reason.trim())}
      submit={() =>
        act(
          {
            action: "letter_facts",
            amount: needsAmount ? amount : undefined,
            reason: needsReason ? reason : undefined,
          },
          "Saved. The agent is writing the letter",
        )
      }
    >
      {needsAmount && <MoneyField label="Amount we approved" value={amount} onChange={setAmount} />}
      {needsReason && <LongTextField label="Reason for the decision" value={reason} onChange={setReason} />}
    </Form>
  );
}

function AppealForm({ act, pending }: FormProps) {
  const [outcome, setOutcome] = useState<AppealOutcome | "">("");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const overturned = outcome === "overturned";
  return (
    <Form
      label="Send to the manager"
      pending={pending}
      ready={!!outcome && !!reason.trim() && (!overturned || Number(amount) > 0)}
      submit={() =>
        outcome &&
        act({ action: "appeal", outcome, reason, amount: overturned ? amount : undefined }, "Sent to the manager")
      }
    >
      <Choice
        legend="Outcome"
        options={Object.entries(APPEAL_LABEL) as [AppealOutcome, string][]}
        value={outcome}
        onChange={setOutcome}
      />
      {overturned && <MoneyField label="New amount we approve" value={amount} onChange={setAmount} />}
      <LongTextField
        label="Reason"
        hint="If the manager agrees, the final letter explains this to the claimant."
        value={reason}
        onChange={setReason}
      />
    </Form>
  );
}

function AppealDecision({ step, act, pending }: FormProps) {
  const [declining, setDeclining] = useState(false);
  const [note, setNote] = useState("");
  const found = step.recommendation;
  if (!found) return null;
  const answer = (approved: boolean) =>
    act(
      { action: "appeal_decision", recommendation_key: found.key, approved, note: approved ? undefined : note },
      approved ? "Appeal decided. The agent is writing the final letter" : "Sent back to the handler",
    );
  return (
    <>
      <div className={styles.head}>
        <h3>
          {APPEAL_LABEL[found.outcome]}
          {found.amount != null && `. New amount: ${formatDollars(found.amount)}`}
        </h3>
        <p>{found.reason}</p>
      </div>
      {declining ? (
        <div className={styles.form}>
          <LongTextField label="What should the handler change?" value={note} onChange={setNote} />
          <div className="row">
            <button className="button danger" onClick={() => answer(false)} disabled={pending || !note.trim()}>
              Send back to the handler
            </button>
            <button className="button plain" onClick={() => setDeclining(false)} disabled={pending}>Cancel</button>
          </div>
        </div>
      ) : (
        <div className="row">
          <button className="button primary" onClick={() => answer(true)} disabled={pending}>
            {pending ? "Saving…" : "Agree and decide"}
          </button>
          <button className="button danger" onClick={() => setDeclining(true)} disabled={pending}>Send back</button>
        </div>
      )}
    </>
  );
}

function BackForm({ act, pending, cancel }: FormProps & { cancel: () => void }) {
  const [reason, setReason] = useState("");
  return (
    <div className={styles.form}>
      <LongTextField
        label="Which documents do you need?"
        hint="The claim goes back to Documents. Nothing is sent, so write to the claimant yourself."
        value={reason}
        onChange={setReason}
      />
      <div className="row">
        <button
          className="button primary"
          onClick={() => act({ action: "move", to_stage: "documents", reason }, "Moved back")}
          disabled={pending || !reason.trim()}
        >
          Go back to Documents
        </button>
        <button className="button plain" onClick={cancel} disabled={pending}>Cancel</button>
      </div>
    </div>
  );
}
