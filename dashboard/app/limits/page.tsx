import { LimitsForm } from "@/components/limits-form";
import { getPipeline, getSimulator } from "@/lib/api";

export const metadata = { title: "Limits | Claims oversight" };

export default async function LimitsPage() {
  const [{ stages }, { limits, now }] = await Promise.all([getPipeline(), getSimulator()]);
  return (
    <>
      <div className="page-head"><h1>Follow-up limits</h1></div>
      <LimitsForm stages={stages} limits={limits} now={now} />
    </>
  );
}
