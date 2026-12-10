"use server";

import { refresh } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { advanceClock, resetSimulator, saveLimits, sendToInbox } from "@/lib/api";
import { ROLE_COOKIE } from "@/lib/role";
import type { NewEmail, SimulatorUpdate } from "@/lib/types";

export type UpdateState = { result: SimulatorUpdate | null; error: string | null };

export async function moveClock(_previous: UpdateState, form: FormData): Promise<UpdateState> {
  const step = String(form.get("step"));
  try {
    const result = step === "reset" ? null : await advanceClock(Number(step));
    if (!result) await resetSimulator();
    refresh();
    return { result, error: null };
  } catch (error) {
    console.error(error);
    return { result: null, error: "The clock didn't move. Check that the claims API is running, then try again." };
  }
}

export async function changeLimits(_previous: UpdateState, form: FormData): Promise<UpdateState> {
  const stages = [...form.entries()].filter(([name]) => name.startsWith("stage:"));
  try {
    const result = await saveLimits({
      stage_limits_business_days: Object.fromEntries(
        stages.map(([name, days]) => [name.slice("stage:".length), Number(days)]),
      ),
      manager_alert_business_days: Number(form.get("manager")),
    });
    refresh();
    return { result, error: null };
  } catch (error) {
    console.error(error);
    return { result: null, error: "The limits weren't saved. Use whole days of 1 or more, then try again." };
  }
}

export type EmailState = { addedId: string | null; error: string | null; values: NewEmail | null };

export async function addEmail(_previous: EmailState, form: FormData): Promise<EmailState> {
  const values = {
    from_address: String(form.get("from_address")),
    subject: String(form.get("subject")),
    body: String(form.get("body")),
  };
  try {
    const added = await sendToInbox(values);
    refresh();
    return { addedId: added.email_id, error: null, values: null };
  } catch (error) {
    console.error(error);
    return { addedId: null, error: "The email wasn't added. Check the address and that the claims API is running.", values };
  }
}

export async function switchRole(form: FormData) {
  (await cookies()).set(ROLE_COOKIE, String(form.get("role")), { httpOnly: true, sameSite: "lax" });
  redirect("/");
}
