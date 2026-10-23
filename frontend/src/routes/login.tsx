import { useState } from "react";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { Activity, Loader2 } from "lucide-react";
import { api, ApiError, USE_MOCK } from "@/api";
import { setToken } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export const Route = createFileRoute("/login")({
  head: () => ({
    meta: [
      { title: "Sign in · IoT Anomaly Monitor" },
      { name: "description", content: "Sign in to monitor industrial sensor anomalies in real time." },
      { property: "og:title", content: "Sign in · IoT Anomaly Monitor" },
      { property: "og:description", content: "Sign in to monitor industrial sensor anomalies in real time." },
    ],
  }),
  component: Login,
});

function Login() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.login(username, password);
      setToken(res.access_token);
      navigate({ to: "/", replace: true });
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? "Incorrect username or password" : err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-surface px-4">
      <form onSubmit={submit} className="panel w-full max-w-sm space-y-5 p-8">
        <div className="flex items-center gap-2">
          <Activity className="size-6 text-primary" aria-hidden />
          <h1 className="text-xl font-semibold">IoT Anomaly Monitor</h1>
        </div>
        <div className="space-y-2">
          <Label htmlFor="u">Username</Label>
          <Input id="u" className="h-11" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
        </div>
        <div className="space-y-2">
          <Label htmlFor="p">Password</Label>
          <Input id="p" type="password" className="h-11" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        {error && <p role="alert" className="text-sm font-medium text-destructive">{error}</p>}
        <Button type="submit" className="h-11 w-full" disabled={busy}>
          {busy && <Loader2 className="size-4 animate-spin" />} Sign in
        </Button>
        {USE_MOCK && <p className="text-center text-xs text-muted-foreground">Demo mode: any username, password <span className="font-mono">demo</span></p>}
      </form>
    </main>
  );
}
