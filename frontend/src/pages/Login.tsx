import { useState, type FormEvent } from "react";
import { post } from "../api";
import AuthLayout from "../layouts/AuthLayout";
import { Button } from "../components/ui";

export default function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { await post("/auth/login", { password }); onDone(); }
    catch (x) { setErr(x instanceof Error ? x.message : String(x)); }
    finally { setBusy(false); }
  };
  return (
    <AuthLayout title="Welcome back">
      <form onSubmit={submit}>
        <label className="block text-sm font-medium text-zinc-400">Dashboard password
          <input type="password" autoFocus autoComplete="current-password" className="input mt-1.5" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {err && <p role="alert" className="mt-2 text-sm text-red-400">{err}</p>}
        <Button className="mt-5 w-full" loading={busy} disabled={!password}>Sign in</Button>
      </form>
    </AuthLayout>
  );
}
