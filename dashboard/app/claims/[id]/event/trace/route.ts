import { askForEventTrace } from "@/lib/api";

/** What the agent read and answered. Separate from the email, because Langfuse can take seconds to answer. */
export async function GET(request: Request, { params }: RouteContext<"/claims/[id]/event/trace">) {
  const key = new URL(request.url).searchParams.get("key") ?? "";
  return askForEventTrace((await params).id, key);
}
