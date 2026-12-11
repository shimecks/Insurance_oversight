"use client";

import { useState } from "react";

import { actOnClaim, askForDraft } from "@/app/actions";
import { humanize, WAITING_LABEL } from "@/lib/format";
import type { ActionResult, ClaimAction, ClaimDetail, HandlerRow, WaitingOn } from "@/lib/types";

import { HandlerPicker } from "./claim-step";
import styles from "./claim-step.module.css";
import { Choice, LongTextField, TextField } from "./fields";
import { Icon } from "./icons";
import { useDecision } from "./use-decision";

type Tool = "draft" | "email" | "note" | "assign";
type Act = (action: ClaimAction, done: string | ((result: ActionResult) => string)) => void;
type Props = {
  claimId: string;
  userId: string;
  isManager: boolean;
  handlerId: string;
  contacts: ClaimDetail["contacts"];
  handlers: Pick<HandlerRow, "user_id" | "name" | "open_claims">[];
};

/** What a person can do on a claim at any stage. */
export function ClaimTools({ claimId, userId, isManager, handlerId, contacts, handlers }: Props) {
  const [open, setOpen] = useState<Tool | null>(null);
  const { decide, pending, error } = useDecision();
  const act: Act = (action, done) =>
    decide(async () => {
      const outcome = await actOnClaim(claimId, userId, action);
      if (!outcome.error) setOpen(null);
      return outcome;
    }, done);
  const draft: DraftAsk = (to, instruction) =>
    decide(async () => {
      const outcome = await askForDraft(claimId, { user_id: userId, to_address: to, instruction: instruction || undefined });
      if (!outcome.error) setOpen(null);
      return outcome;
    }, "The agent is searching the policies. Its draft appears under Next step");
  const toggle = (tool: Tool) => ({
    className: "button",
    onClick: () => setOpen(open === tool ? null : tool),
    "aria-expanded": open === tool,
  });

  return (
    <>
      <div className="row">
        {isManager ? (
          <button {...toggle("assign")}><Icon name="person" /> Give to another handler</button>
        ) : (
          <>
            <button {...toggle("draft")}><Icon name="note" /> Draft an email with the agent</button>
            <button {...toggle("email")}><Icon name="mailbox" /> Write an email</button>
            <button {...toggle("note")}><Icon name="note" /> Log a call or note</button>
          </>
        )}
      </div>
      {open && (
        <div className={styles.step}>
          {open === "assign" && (
            <HandlerPicker
              handlers={handlers.filter((one) => one.user_id !== handlerId)}
              first={null}
              act={act}
              pending={pending}
            />
          )}
          {open === "draft" && <DraftTool contacts={contacts} ask={draft} pending={pending} />}
          {open === "email" && <EmailTool contacts={contacts} act={act} pending={pending} />}
          {open === "note" && <NoteTool act={act} pending={pending} />}
          {error && <p role="alert" className="error">{error}</p>}
        </div>
      )}
    </>
  );
}

type ToolProps = { act: Act; pending: boolean };
type DraftAsk = (to: string, instruction: string) => void;

/** The agent searches the policy documents, then drafts the email. It waits on this page to be edited and sent. */
function DraftTool({ contacts, ask, pending }: { contacts: Props["contacts"]; ask: DraftAsk; pending: boolean }) {
  const [to, setTo] = useState(contacts[0]?.email ?? "");
  const [instruction, setInstruction] = useState("");
  return (
    <form
      className={styles.form}
      onSubmit={(event) => {
        event.preventDefault();
        ask(to, instruction.trim());
      }}
    >
      <div className="field">
        <label htmlFor="draft-to">To</label>
        <select id="draft-to" value={to} onChange={(event) => setTo(event.target.value)}>
          {contacts.map((contact) => (
            <option key={contact.email} value={contact.email}>{contact.name}, {contact.email}</option>
          ))}
        </select>
      </div>
      <LongTextField
        label="What should it say? (optional)"
        hint="Leave it empty for an update on where the claim stands. The agent never promises an amount or outcome."
        rows={4}
        value={instruction}
        onChange={setInstruction}
      />
      <div className="row">
        <button className="button primary" disabled={pending || !to}>
          {pending ? "Starting…" : "Search the policies and draft it"}
        </button>
        <span className="note">Nothing is sent until you approve it.</span>
      </div>
    </form>
  );
}

function EmailTool({ contacts, act, pending }: ToolProps & Pick<Props, "contacts">) {
  const [to, setTo] = useState(contacts[0]?.email ?? "");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [waitingOn, setWaitingOn] = useState<WaitingOn | "">("");
  return (
    <form
      className={styles.form}
      onSubmit={(event) => {
        event.preventDefault();
        act(
          { action: "email", to_address: to, subject, body, waiting_on: waitingOn || undefined },
          (result) => (result.email === "sent" ? "Email sent" : "Saved. The manager must approve it before it is sent"),
        );
      }}
    >
      <div className="field">
        <label htmlFor="tool-to">To</label>
        <select id="tool-to" value={to} onChange={(event) => setTo(event.target.value)}>
          {contacts.map((contact) => (
            <option key={contact.email} value={contact.email}>{contact.name}, {contact.email}</option>
          ))}
        </select>
      </div>
      <TextField label="Subject" value={subject} onChange={setSubject} />
      <LongTextField label="Message" className="letter" rows={8} value={body} onChange={setBody} />
      <WaitingField value={waitingOn} onChange={setWaitingOn} />
      <div className="row">
        <button className="button primary" disabled={pending || !body.trim() || !to}>
          {pending ? "Sending…" : "Send"}
        </button>
        <span className="note">Emails about a denial or an appeal go to the manager first.</span>
      </div>
    </form>
  );
}

function NoteTool({ act, pending }: ToolProps) {
  const [kind, setKind] = useState<"note" | "call">("note");
  const [text, setText] = useState("");
  const [waitingOn, setWaitingOn] = useState<WaitingOn | "">("");
  return (
    <form
      className={styles.form}
      onSubmit={(event) => {
        event.preventDefault();
        act(
          { action: "note", text, is_call: kind === "call", waiting_on: waitingOn || undefined },
          "Saved. The follow-up clock started again",
        );
      }}
    >
      <Choice legend="Type" options={[["note", "Note"], ["call", "Call"]]} value={kind} onChange={setKind} />
      <LongTextField
        label={kind === "call" ? "What was said?" : "Note"}
        hint="The agent reads this too."
        value={text}
        onChange={setText}
      />
      <WaitingField value={waitingOn} onChange={setWaitingOn} />
      <div className="row">
        <button className="button primary" disabled={pending || !text.trim()}>{pending ? "Saving…" : "Save"}</button>
      </div>
    </form>
  );
}

type WaitingProps = { value: WaitingOn | ""; onChange: (value: WaitingOn | "") => void };

function WaitingField({ value, onChange }: WaitingProps) {
  return (
    <div className="field">
      <label htmlFor="tool-waiting">Then the claim waits on</label>
      <select id="tool-waiting" value={value} onChange={(event) => onChange(event.target.value as WaitingOn | "")}>
        <option value="">No change</option>
        {Object.entries(WAITING_LABEL).map(([key, label]) => (
          <option key={key} value={key}>{humanize(label)}</option>
        ))}
      </select>
    </div>
  );
}
