import "server-only";

import { cookies } from "next/headers";

export const ROLE_COOKIE = "demo-role";

/** The handler being viewed as, or null for the manager. Demo only: this is not access control. */
export async function currentHandlerId(): Promise<string | null> {
  const value = (await cookies()).get(ROLE_COOKIE)?.value;
  return value && value !== "manager" ? value : null;
}
