import Form from "next/form";
import Link from "next/link";

import { AutoSubmitSelect } from "@/components/auto-submit-select";
import { ClaimTile } from "@/components/claim-tile";
import { getHandlers, getPipeline } from "@/lib/api";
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
  const [pipeline, handlers, ownId] = await Promise.all([getPipeline(), getHandlers(), currentHandlerId()]);
  const handler = ownId ?? one(params.handler);
  const status = one(params.status);

  const inView = pipeline.claims.filter((claim) => !handler || claim.handler_id === handler);
  const shown = inView.filter((claim) => !status || claim.status === status);
  const byUrgency = (a: ClaimCard, b: ClaimCard) =>
    Number(b.status === "escalated") - Number(a.status === "escalated") || urgency(b) - urgency(a);

  return (
    <>
      <div className="page-head">
        <h1>
          {heading(inView)}
        </h1>
        <nav className="filters" aria-label="Filter by status">
          <Link href={href(ownId ? "" : handler, "")} aria-current={!status ? "true" : undefined}>
            All {inView.length}
          </Link>
          {STATUSES.map((key) => (
            <Link
              key={key}
              href={href(ownId ? "" : handler, key)}
              className={key}
              aria-current={status === key ? "true" : undefined}
            >
              {STATUS_LABEL[key]} {inView.filter((claim) => claim.status === key).length}
            </Link>
          ))}
        </nav>
        {!ownId && (
          <Form action="/" className="handler-filter">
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

      <div className="board-scroll" tabIndex={0} role="region" aria-label="Claims by stage">
        <div className="board" style={{ "--stages": pipeline.stages.length } as React.CSSProperties}>
          {pipeline.stages.map((stage, index) => {
            const claims = shown.filter((claim) => claim.stage.key === stage.key).sort(byUrgency);
            const above = claims.filter((claim) => isPastLimit(claim.status));
            const below = claims.filter((claim) => !isPastLimit(claim.status));
            return (
              <section
                key={stage.key}
                className="stage"
                style={{ gridColumn: index + 1 }}
                aria-labelledby={`stage-${stage.key}`}
              >
                <h2 id={`stage-${stage.key}`}>
                  <span className="stage-number">{stage.number}</span> {stage.label}
                </h2>
                <div className="above">
                  {above.map((card) => <ClaimTile key={card.claim_id} card={card} showHandler={!handler} />)}
                </div>
                <div className="below">
                  {below.map((card) => <ClaimTile key={card.claim_id} card={card} showHandler={!handler} />)}
                </div>
              </section>
            );
          })}
          <p className="limit-line"><span>Past a limit or deadline above this line</span></p>
        </div>
      </div>
    </>
  );
}
