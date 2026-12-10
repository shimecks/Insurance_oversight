"use client";

import { decideMove } from "@/app/actions";
import { formatMoment, formatPercent, humanize } from "@/lib/format";
import type { MoveToConfirm, StageInfo } from "@/lib/types";

import styles from "./approvals.module.css";
import { Icon } from "./icons";
import { useDecision } from "./use-decision";

type Props = { move: MoveToConfirm; from?: StageInfo; to?: StageInfo; userId: string; next?: string };

export function MoveReview({ move, from, to, userId, next }: Props) {
  const { decide, pending, error } = useDecision(next);
  const toLabel = to?.label ?? humanize(move.to_stage);
  const answer = (approved: boolean) =>
    decide(
      () => decideMove(move.claim_id, { user_id: userId, proposal_key: move.proposal_key, approved }),
      approved ? `${move.policyholder_name} moved to ${toLabel}` : "Move declined. The claim stays where it is",
    );

  return (
    <article className={styles.card}>
      <p className={styles.move}>
        <span>{from ? `${from.number}. ${from.label}` : humanize(move.from_stage)}</span>
        <Icon name="move" size={22} />
        <span>{to && `${to.number}. `}{toLabel}</span>
      </p>
      <dl className={styles.facts}>
        <div><dt>Evidence</dt><dd>{move.evidence}</dd></div>
        <div><dt>Confidence</dt><dd>{formatPercent(move.confidence)}</dd></div>
        <div><dt>Proposed</dt><dd>{formatMoment(move.proposed_at)}, by the agent</dd></div>
      </dl>
      <div className={styles.actions}>
        <div className="row">
          <button className="button primary" onClick={() => answer(true)} disabled={pending}>
            {pending ? "Saving…" : "Confirm move"}
          </button>
          <button className="button danger" onClick={() => answer(false)} disabled={pending}>Decline</button>
        </div>
        {error && <p role="alert" className="error">{error}</p>}
      </div>
    </article>
  );
}
