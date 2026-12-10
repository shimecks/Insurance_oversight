import Form from "next/form";
import Link from "next/link";

import { AutoSubmitSelect } from "@/components/auto-submit-select";
import styles from "@/components/board.module.css";
import { ClaimTile } from "@/components/claim-tile";
import { StatusIcon } from "@/components/icons";
import { getPipeline, getTeam } from "@/lib/api";
import { isPastLimit, plural, STATUS_LABEL, STATUSES, urgency } from "@/lib/format";
import { currentHandlerId } from "@/lib/role";
import type { ClaimCard } from "@/lib/types";

const one = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value) ?? "";

function href(handler: string, status: string) {
  const query = new URLSearchParams();
  if (handler) query.set("handler", handler);
  if (status) query.set("status", status);
  return query.size ? `/?${query}` : "/";
}

function heading(claims: ClaimCard[]) {
  if (claims.length === 0) return "No open claims";
  const past = claims.filter((claim) => isPastLimit(claim.status)).length;
  const open = plural(claims.length, "open claim");
  return past ? `${past} of ${open} past a limit or deadline` : `${open} within every limit and deadline`;
}

export default async function PipelinePage({ searchParams }: PageProps<"/">) {
  const params = await searchParams;
  const [pipeline, { handlers }, ownId] = await Promise.all([getPipeline(), getTeam(), currentHandlerId()]);
  const handler = ownId ?? one(params.handler);
  const status = one(params.status);

  const inView = pipeline.claims.filter((claim) => !handler || claim.handler_id === handler);
  const shown = inView.filter((claim) => !status || claim.status === status);
  const byUrgency = (a: ClaimCard, b: ClaimCard) =>
    Number(b.status === "escalated") - Number(a.status === "escalated") || urgency(b) - urgency(a);

  return (
    <>
      <div className="page-head">
        <h1>{heading(inView)}</h1>
        <nav className={styles.filters} aria-label="Filter by status">
          <Link href={href(ownId ? "" : handler, "")} aria-current={!status ? "true" : undefined}>
            All <b>{inView.length}</b>
          </Link>
          {STATUSES.map((key) => (
            <Link
              key={key}
              href={href(ownId ? "" : handler, key)}
              aria-current={status === key ? "true" : undefined}
            >
              <StatusIcon status={key} /> {STATUS_LABEL[key]}{" "}
              <b>{inView.filter((claim) => claim.status === key).length}</b>
            </Link>
          ))}
        </nav>
        {!ownId && (
          <Form action="/" className={styles.handlerFilter}>
            <label htmlFor="handler">Handler</label>
            <AutoSubmitSelect id="handler" name="handler" key={handler} defaultValue={handler}>
              <option value="">Everyone</option>
              {handlers.map((h) => (
                <option key={h.user_id} value={h.user_id}>{h.name}</option>
              ))}
            </AutoSubmitSelect>
            {status && <input type="hidden" name="status" value={status} />}
          </Form>
        )}
      </div>

      <div className={styles.scroll} tabIndex={0} role="region" aria-label="Claims by stage">
        <div className={styles.board} style={{ "--stages": pipeline.stages.length } as React.CSSProperties}>
          {pipeline.stages.map((stage, index) => {
            const claims = shown.filter((claim) => claim.stage.key === stage.key).sort(byUrgency);
            const above = claims.filter((claim) => isPastLimit(claim.status));
            const below = claims.filter((claim) => !isPastLimit(claim.status));
            return (
              <section
                key={stage.key}
                className={styles.stage}
                style={{ gridColumn: index + 1 }}
                aria-labelledby={`stage-${stage.key}`}
              >
                <h2 id={`stage-${stage.key}`}>
                  <span>{stage.number}. {stage.label}</span>
                  <span className="count">{plural(claims.length, "claim")}</span>
                </h2>
                <div className={styles.above}>
                  {above.map((card) => <ClaimTile key={card.claim_id} card={card} showHandler={!handler} />)}
                </div>
                <div className={styles.below}>
                  {below.map((card) => <ClaimTile key={card.claim_id} card={card} showHandler={!handler} />)}
                </div>
              </section>
            );
          })}
          <p className={styles.line}><span>Past a limit or deadline above this line</span></p>
        </div>
      </div>
    </>
  );
}
