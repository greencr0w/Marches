import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorText } from "../components/ui";
import { api } from "../lib/api";
import { useAuthConfig } from "../lib/queries";
import ThemePicker from "../theme/ThemePicker";

export default function Login() {
  const cfg = useAuthConfig();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [pwError, setPwError] = useState<unknown>(null);

  const passwordLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/auth/login", { username: user, password });
      qc.invalidateQueries();
    } catch (err) {
      setPwError(err);
    }
  };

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
    <div className="relative flex min-h-full items-center justify-center p-6">
      <ThemePicker className="absolute top-4 right-4" />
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
        {cfg.data?.password_login && (
          <details className="border-t border-ink-700/20 pt-4 text-left" open={!cfg.data.discord_enabled}>
            <summary className="cursor-pointer text-sm text-ink-500">Administrator sign-in</summary>
            <form onSubmit={passwordLogin} className="mt-2 space-y-2">
              <input className="input" autoComplete="username" placeholder="Username" value={user} onChange={(e) => setUser(e.target.value)} />
              <input
                className="input"
                type="password"
                autoComplete="current-password"
                placeholder="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button className="btn w-full justify-center" disabled={!user || !password}>
                Sign in
              </button>
              <ErrorText error={pwError} />
            </form>
          </details>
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
        {cfg.data && !cfg.data.discord_enabled && !cfg.data.dev_login && !cfg.data.password_login && (
          <p className="text-sm text-blood-600">No sign-in method is configured. Set the Discord variables in .env.</p>
        )}
      </div>
    </div>
  );
}
