import { Link } from "react-router-dom";
import type { Me } from "../lib/auth";
import { useMfaNudge } from "../lib/mfaNudge";
import { Button, Notice } from "./ui";

export default function MfaNudge({ me, showSetup = true }: { me: Me | null | undefined; showSetup?: boolean }) {
  const { show, dismiss } = useMfaNudge(me);
  if (!show) return null;
  return (
    <Notice tone="info" title="Protect your account with 2-step verification">
      <div className="flex flex-wrap gap-2">
        {showSetup && <Link to="/account?tab=security"><Button>Set up</Button></Link>}
        <Button variant="secondary" onClick={dismiss}>Not now</Button>
      </div>
    </Notice>
  );
}
