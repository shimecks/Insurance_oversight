import { LimitsForm } from "@/components/limits-form";
import { getPipeline, getSimulator } from "@/lib/api";

export const metadata = { title: "Limits | Claims oversight" };

export default async function LimitsPage() {
  const [{ stages }, { limits, now }] = await Promise.all([getPipeline(), getSimulator()]);
  return (
    <>
      <div className="page-head"><h1>Follow-up limits</h1></div>
      <p className="lead">
        Business days a claim can sit in each stage before it goes stale. Saving checks every open claim against the new
        limits. Reset demo puts the original limits back.
      </p>
      <LimitsForm stages={stages} limits={limits} now={now} />
    </>
  );
}
