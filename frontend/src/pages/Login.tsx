import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorText } from "../components/ui";
import { api } from "../lib/api";
import { useAuthConfig } from "../lib/queries";

export default function Login() {
  const cfg = useAuthConfig();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [error, setError] = useState<unknown>(null);

  const devLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/auth/dev-login", { username: name });
      qc.invalidateQueries();
    } catch (err) {
      setError(err);
    }
  };

  return (
    <div className="flex min-h-full items-center justify-center p-6">
      <div className="card w-full max-w-sm space-y-5 text-center">
        <div>
          <h1 className="text-4xl font-bold tracking-wide">Marches</h1>
          <p className="mt-1 text-sm text-ink-500">The shared world awaits its cartographers.</p>
        </div>
        {cfg.data?.discord_enabled && (
          <a href="/api/auth/discord/login" className="btn btn-primary w-full justify-center py-2">
            Sign in with Discord
          </a>
        )}
        {cfg.data?.dev_login && (
          <form onSubmit={devLogin} className="space-y-2 border-t border-ink-700/20 pt-4 text-left">
            <label className="text-xs font-semibold text-ink-500 uppercase">Development sign-in</label>
            <input className="input" placeholder="Any name" value={name} onChange={(e) => setName(e.target.value)} />
            <button className="btn w-full justify-center" disabled={name.trim().length < 2}>
              Continue
            </button>
            <ErrorText error={error} />
          </form>
        )}
        {cfg.data && !cfg.data.discord_enabled && !cfg.data.dev_login && (
          <p className="text-sm text-blood-600">No sign-in method is configured. Set the Discord variables in .env.</p>
        )}
      </div>
    </div>
  );
}
