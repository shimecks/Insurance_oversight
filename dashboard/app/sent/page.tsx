import { AutoSendSwitch } from "@/components/auto-send-switch";
import { SentReader } from "@/components/sent-reader";
import { getSent, getTeam } from "@/lib/api";
import { currentUser } from "@/lib/role";

export const metadata = { title: "Sent automatically | Claims oversight" };

export default async function SentPage() {
  const [sent, team, user] = await Promise.all([getSent(), getTeam(), currentUser()]);
  // Emails name the handler but carry no ID.
  const emails = user.isManager ? sent : sent.filter((email) => email.handler_name === user.name);
  return (
    <SentReader emails={emails}>
      <AutoSendSwitch key={String(team.auto_send_enabled)} enabled={team.auto_send_enabled} canChange={user.isManager} />
    </SentReader>
  );
}
