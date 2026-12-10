"use client";

import { useRouter } from "next/navigation";
import { useId, useState, useTransition } from "react";

import { fileEmail, openClaim, readUnmatched } from "@/app/actions";
import { formatMoment, humanize } from "@/lib/format";
import type { InboxEmail, NewClaimGuess } from "@/lib/types";

import styles from "./approvals.module.css";
import steps from "./claim-step.module.css";
import { TextField } from "./fields";
import { Letter } from "./letter";
import { useNotify } from "./notices";
import { useDecision } from "./use-decision";

type ClaimChoice = { id: string; name: string; sameAddress: boolean };
type Props = { email: InboxEmail; claims: ClaimChoice[]; userId: string; next: string };

/** An email the agent couldn't match to a claim. A person files it, or opens a new claim from it. */
export function UnmatchedReview({ email, claims, userId, next }: Props) {
  const { decide, pending, error } = useDecision(next);
  const [guess, setGuess] = useState<NewClaimGuess | null>(null);
  const [readError, setReadError] = useState<string | null>(null);
  const [reading, startReading] = useTransition();
  const likely = claims.filter((claim) => claim.sameAddress);
  const others = claims.filter((claim) => !claim.sameAddress).sort((a, b) => a.name.localeCompare(b.name));
  const [claimId, setClaimId] = useState(likely.length === 1 ? likely[0].id : "");
  const id = useId();
  const options = (choices: ClaimChoice[]) =>
    choices.map((claim) => <option key={claim.id} value={claim.id}>{claim.name}, {claim.id}</option>);
  const startClaim = () =>
    startReading(async () => {
      const { result, error: problem } = await readUnmatched(email.email_id);
      setReadError(problem); // the form still opens, to be filled in by hand
      setGuess(result ?? { name: null, policy_number: null, vin: null, loss_date: null, circumstances: [] });
    });
  const name = claims.find((claim) => claim.id === claimId)?.name;

  return (
    <article className={styles.card}>
      <header className={styles.cardHead}>
        <h3>{email.subject || "No subject"}</h3>
        <p className="note">{email.from_address}, {formatMoment(email.sent_at)}</p>
      </header>
      <div><Letter body={email.body} /></div>
      {guess ? (
        <NewClaimForm email={email} guess={guess} note={readError} userId={userId} cancel={() => setGuess(null)} />
      ) : (
        <div className={styles.actions}>
          <div className="field">
            <label htmlFor={id}>Which claim is this about?</label>
            <select id={id} value={claimId} onChange={(event) => setClaimId(event.target.value)}>
              <option value="">Pick a claim</option>
              {likely.length > 0 && <optgroup label="Same email address">{options(likely)}</optgroup>}
              <optgroup label={likely.length ? "Other claims" : "Open claims"}>{options(others)}</optgroup>
            </select>
          </div>
          <div className="row">
            <button
              className="button primary"
              onClick={() => decide(() => fileEmail(email.email_id, claimId), `Filed under ${name}. The agent is reading it`)}
              disabled={pending || !claimId}
            >
              {pending ? "Filing…" : "File under this claim"}
            </button>
            <button className="button" onClick={startClaim} disabled={pending || reading}>
              {reading ? "The agent is reading it…" : "Open a new claim"}
            </button>
          </div>
          {error && <p role="alert" className="error">{error}</p>}
        </div>
      )}
    </article>
  );
}

// Mirrors Circumstance in backend/claims/models/enums.py.
const CIRCUMSTANCES = [
  "collision", "other_driver", "injury", "hit_and_run", "theft", "vandalism", "weather", "total_loss", "financed",
];

type FormProps = {
  email: InboxEmail;
  guess: NewClaimGuess;
  note: string | null;
  userId: string;
  cancel: () => void;
};

/** Filled in by the agent, for a person to check. */
function NewClaimForm({ email, guess, note, userId, cancel }: FormProps) {
  const [name, setName] = useState(guess.name ?? "");
  const [policy, setPolicy] = useState(guess.policy_number ?? "");
  const [vin, setVin] = useState(guess.vin ?? "");
  const [lossDate, setLossDate] = useState(guess.loss_date ?? "");
  const [happened, setHappened] = useState(guess.circumstances);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const router = useRouter();
  const notify = useNotify();

  const submit = () =>
    start(async () => {
      const { result: claimId, error: problem } = await openClaim(email.email_id, userId, {
        name,
        policy_number: policy.trim() || null,
        vin: vin.trim() || null,
        loss_date: lossDate || null,
        circumstances: happened,
      });
      setError(problem);
      if (!claimId) return;
      notify(`Opened ${claimId} for ${name}`);
      router.push(`/claims/${claimId}`);
    });

  return (
    <form className={steps.form} onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <div className={steps.head}>
        <h3>New claim</h3>
        <p>
          {note ?? "The agent filled in what the email says. Check it before you open the claim."} Opening it confirms
          that {email.from_address} is the claimant.
        </p>
      </div>
      <TextField label="Claimant's name" value={name} onChange={setName} />
      <TextField label="Policy number" hint="Leave it empty if the email doesn't say." value={policy} onChange={setPolicy} />
      <TextField label="Loss date" type="date" value={lossDate} onChange={setLossDate} />
      <TextField label="Vehicle identification number" value={vin} onChange={setVin} />
      <fieldset>
        <legend>What happened</legend>
        <div className={steps.choices}>
          {CIRCUMSTANCES.map((one) => (
            <label key={one}>
              <input
                type="checkbox"
                checked={happened.includes(one)}
                onChange={(event) =>
                  setHappened(event.target.checked ? [...happened, one] : happened.filter((other) => other !== one))
                }
              />{" "}
              {humanize(one)}
            </label>
          ))}
        </div>
        <p className="note">This decides which documents the claimant must send.</p>
      </fieldset>
      <div className="row">
        <button className="button primary" disabled={pending || !name.trim()}>{pending ? "Opening…" : "Open the claim"}</button>
        <button type="button" className="button plain" onClick={cancel} disabled={pending}>Cancel</button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
    </form>
  );
}
