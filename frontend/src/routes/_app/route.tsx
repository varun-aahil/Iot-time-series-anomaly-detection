import { createFileRoute, Link, Outlet, redirect, useNavigate } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { Activity, LogOut, Moon, Sun } from "lucide-react";
import { api } from "@/api";
import { clearToken, getToken } from "@/api/client";
import { ConnectionBanner } from "@/components/monitor/bits";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { MeProvider } from "@/lib/auth";
import { useTheme } from "@/lib/theme";

export const Route = createFileRoute("/_app")({
  ssr: false,
  beforeLoad: () => {
    if (!getToken()) throw redirect({ to: "/login" });
  },
  component: AppLayout,
});

function AppLayout() {
  const navigate = useNavigate();
  const { mode, toggle } = useTheme();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, retry: (n, e) => !("status" in e && e.status === 401) && n < 20, retryDelay: 3000 });

  const logout = async () => {
    try { await api.logout(); } catch { /* ignore */ }
    clearToken();
    navigate({ to: "/login", replace: true });
  };

  if (!me.data) {
    return (
      <div className="min-h-screen">
        <ConnectionBanner />
        <div className="mx-auto max-w-[1800px] space-y-4 p-6"><Skeleton className="h-12 w-full" /><Skeleton className="h-96 w-full" /></div>
      </div>
    );
  }

  const navCls = "tap inline-flex items-center rounded-md px-3 text-sm font-medium text-muted-foreground hover:bg-muted";
  return (
    <MeProvider me={me.data}>
      <div className="min-h-screen">
        <ConnectionBanner />
        <header className="sticky top-0 z-20 border-b bg-card/95 backdrop-blur">
          <div className="mx-auto flex max-w-[1800px] flex-wrap items-center gap-2 px-4 py-2">
            <Activity className="size-5 text-primary" aria-hidden />
            <span className="mr-4 font-semibold">IoT Anomaly Monitor</span>
            <nav className="flex gap-1">
              <Link to="/" className={navCls} activeProps={{ className: "bg-accent text-accent-foreground" }} activeOptions={{ exact: true }}>Live</Link>
              <Link to="/history" className={navCls} activeProps={{ className: "bg-accent text-accent-foreground" }}>History</Link>
            </nav>
            <div className="ml-auto flex items-center gap-2">
              <UserBadge username={me.data.username} role={me.data.role} />
              <Button variant="ghost" size="icon" className="tap" onClick={toggle} aria-label="Toggle theme">
                {mode === "dark" ? <Sun /> : <Moon />}
              </Button>
              <Button variant="outline" className="h-11" onClick={logout}><LogOut /> Log out</Button>
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-[1800px] p-4"><Outlet /></main>
      </div>
    </MeProvider>
  );
}

function UserBadge({ username, role }: { username: string; role: string }) {
  const name = username.trim();
  const initials = name.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("");
  if (!name && !role.trim()) return null;
  return (
    <span className="hidden items-center gap-2 text-sm sm:inline-flex">
      {initials && <span className="flex size-8 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground" aria-hidden>{initials}</span>}
      {name && <span className="font-medium">{name}</span>}
      {role.trim() && <span className="rounded-full border bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">{role}</span>}
    </span>
  );
}
