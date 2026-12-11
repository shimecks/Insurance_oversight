import { askForEvent } from "@/lib/api";

/** The email and draft behind one event. The browser asks for it only when someone opens the event. */
export async function GET(request: Request, { params }: RouteContext<"/claims/[id]/event">) {
  const key = new URL(request.url).searchParams.get("key") ?? "";
  return askForEvent((await params).id, key);
}
