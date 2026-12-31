import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import {
  Activity, BarChart3, BellRing, ChevronRight, Compass, Home, Info, LogOut, Menu, MessageSquare,
  MessagesSquare, Network, Plug, ShieldCheck, SlidersHorizontal, SquareTerminal, UsersRound,
} from "lucide-react";
import { motion } from "motion/react";
import { Button } from "@/components/motion/button/base";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import type { StreamState } from "@/hooks/use-live-activity";
import type { useTheme } from "@/hooks/use-theme";
import { m2t } from "@/lib/language";
import { versionLabel } from "@/lib/presentation";
import { LanguageSwitcher } from "./language-switcher";
import { Mark, StreamIndicator, Wordmark } from "./primitives";
import { ThemeSwitcher } from "./theme-switcher";

/** Workflow navigation: Operasi / Koneksi / Sistem. */
const navGroups = [
  { id: "operations", title: m2t("navOperations"), items: [
    { id: "overview", path: "/", title: m2t("home"), icon: Home },
    { id: "stats", path: "/stats", title: m2t("stats"), icon: BarChart3 },
    { id: "chat", path: "/chat", title: m2t("chat"), icon: MessageSquare },
    { id: "group-chat", path: "/groups", title: m2t("groupChat"), icon: MessagesSquare },
    { id: "approvals", path: "/approvals", title: m2t("approvals"), icon: ShieldCheck },
    { id: "activity", path: "/activity", title: m2t("activity"), icon: Activity },
    { id: "info", path: "/info", title: m2t("info"), icon: Compass },
  ] },
  { id: "connections", title: m2t("navConnections"), items: [
    { id: "cookie", path: "/cookie", title: m2t("accounts"), icon: UsersRound },
    { id: "push", path: "/push", title: m2t("proactivePush"), icon: BellRing },
    { id: "acp", path: "/acp", title: m2t("acpAccess"), icon: SquareTerminal },
    { id: "api-access", path: "/api-access", title: m2t("apiIntegration"), icon: Plug },
    { id: "proxy", path: "/proxy", title: m2t("networkProxy"), icon: Network },
  ] },
  { id: "system", title: m2t("navSystem"), items: [
    { id: "settings", path: "/settings", title: m2t("settings"), icon: SlidersHorizontal },
    { id: "about", path: "/about", title: m2t("aboutUpdates"), icon: Info },
  ] },
] as const;
type NavPage = typeof navGroups[number]["items"][number];
const pages = navGroups.flatMap<NavPage>(({ items }) => items);
type Page = NavPage["id"];

/** Phone bottom navigation: Beranda / Chat / Akun / Aktivitas / Menu. */
const bottomNav: Array<{ id: Page; icon: typeof Home }> = [
  { id: "overview", icon: Home },
  { id: "chat", icon: MessageSquare },
  { id: "cookie", icon: UsersRound },
  { id: "activity", icon: Activity },
];

function readPage(): Page {
  const path = location.pathname.replace(/\/$/, "") || "/";
  return pages.find((page) => page.path === path)?.id ?? "overview";
}

export function usePage(confirmLeave: () => boolean) {
  const [page, setPage] = useState(readPage);
  const position = useRef<number>(history.state?.consoleIndex ?? 0);
  useEffect(() => {
    history.replaceState({ ...history.state, consoleIndex: position.current }, "");
    function read(event: PopStateEvent) {
      const next = readPage();
      const index = event.state?.consoleIndex ?? 0;
      if (next !== page && !confirmLeave()) {
        // Return to the original history entry without dropping the forward stack.
        const delta = position.current - index;
        if (delta) history.go(delta);
        else history.replaceState({ consoleIndex: position.current }, "", pages.find((p) => p.id === page)?.path);
        return;
      }
      position.current = index;
      setPage(next);
    }
    addEventListener("popstate", read);
    return () => removeEventListener("popstate", read);
  }, [page, confirmLeave]);
  useEffect(() => {
    document.title = m2t("muse2gateConsole2", { 0: pages.find(({ id }) => id === page)?.title });
  }, [page]);
  return {
    page,
    go: (next: Page) => {
      const target = pages.find(({ id }) => id === next);
      if (next === page) return true;
      if (!target || !confirmLeave()) return false;
      history.pushState({ consoleIndex: ++position.current }, "", target.path);
      setPage(next);
      return true;
    },
  };
}

interface ShellProps extends ReturnType<typeof useTheme> {
  children: ReactNode;
  accountMenu: ReactNode;
  page: Page;
  go: (next: Page) => void;
  stream: StreamState;
  pending?: number;
  connectedChannels?: number;
  version: string;
  hasUpdate: boolean;
  onLogout?: () => void;
}

export function Shell({
  children, accountMenu, page, go, stream, pending, connectedChannels, version, hasUpdate, onLogout, ...appearance
}: ShellProps) {
  const [drawer, setDrawer] = useState(false);
  const workspace = useRef<HTMLElement>(null);
  const pageTitle = pages.find(({ id }) => id === page)?.title;
  useLayoutEffect(() => { workspace.current?.scrollTo(0, 0); }, [page]);
  // Release the mobile dialog and its focus trap when the full nav returns.
  useEffect(() => {
    const desktop = matchMedia("(min-width: 900px)");
    const closeOnDesktop = () => { if (desktop.matches) setDrawer(false); };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, []);

  function navigate(event: MouseEvent<HTMLAnchorElement>, id: Page) {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    go(id);
    setDrawer(false);
  }

  const sidebar = (scope: string) => (
    <>
      <a href="/" className="wordmark" onClick={(event) => navigate(event, "overview")}>
        <Mark />
        <Wordmark subtitle={m2t("console")} />
      </a>
      <nav className="main-nav" aria-label={m2t("consoleNavigation")}>
        {navGroups.map(({ id: group, title, items }) => (
          <div className="nav-group" role="group" key={group} aria-labelledby={`nav-${scope}-${group}`}>
            <div className="nav-group-heading">
              <span id={`nav-${scope}-${group}`}>{title}</span>
              {group === "connections" && connectedChannels !== undefined && (
                <span className="nav-online" data-online={connectedChannels > 0} title={m2t("imChannelsAreConnected", { 0: connectedChannels })}>
                  {connectedChannels} {m2t("online")}
                </span>
              )}
            </div>
            {items.map(({ id, path, icon: Icon, title }) => (
              <a key={id} href={path} onClick={(event) => navigate(event, id)} aria-current={id === page ? "page" : undefined}>
                <Icon size={15} strokeWidth={1.75} aria-hidden="true" />
                <span>{title}</span>
                {id === "approvals" && !!pending && <span className="nav-count" aria-label={m2t("itemsPendingApproval", { 0: pending })}>{pending}</span>}
              </a>
            ))}
          </div>
        ))}
      </nav>
      <div className="nav-footer">
        <span className="version" aria-label={m2t("version", { 0: version })}>{versionLabel(version)}</span>
        {hasUpdate && <a className="update-pill" href="/about" aria-label={m2t("thereSANewVersion")} onClick={(event) => navigate(event, "about")}>
          <span>{m2t("thereSANewVersion")}</span><span className="update-short">{m2t("update")}</span>
        </a>}
        {onLogout && <Button variant="ghost" size="sm" className="logout" onClick={onLogout}><LogOut size={16} />{m2t("logOut")}</Button>}
      </div>
    </>
  );

  return (
    <div className="app-shell">
      <a className="skip-link" href="#workspace">{m2t("goToWorkspace")}</a>
      <aside className="sidebar desktop-sidebar">{sidebar("desktop")}</aside>
      <div className="workspace">
        <header className="topbar">
          <div className="topbar-start">
            <span className="topbar-brand"><Mark /><Wordmark /></span>
            <span className="breadcrumb-root">{m2t("console")}</span>
            <ChevronRight className="breadcrumb-divider" size={13} aria-hidden="true" />
            <span className="breadcrumb-page">{pageTitle}</span>
          </div>
          <div className="topbar-end">
            <StreamIndicator state={stream} />
            <LanguageSwitcher />
            <ThemeSwitcher {...appearance} />
            {accountMenu}
          </div>
        </header>
        <motion.main ref={workspace} layoutScroll className="workspace-main" id="workspace" tabIndex={-1}>{children}</motion.main>
        <nav className="bottom-nav" aria-label={m2t("consoleNavigation")}>
          {bottomNav.map(({ id, icon: Icon }) => {
            const target = pages.find((p) => p.id === id)!;
            return (
              <a key={id} href={target.path} onClick={(event) => navigate(event, id)}
                aria-current={id === page ? "page" : undefined}>
                <Icon size={20} aria-hidden="true" />
                <span>{target.title}</span>
              </a>
            );
          })}
          <Sheet open={drawer} onOpenChange={setDrawer}>
            <SheetTrigger asChild>
              <button type="button" className="bottom-nav-menu" aria-label={m2t("openNavigation")}>
                <Menu size={20} aria-hidden="true" />
                <span>{m2t("navMenu")}</span>
              </button>
            </SheetTrigger>
            <SheetContent side="left" className="sidebar nav-drawer" aria-describedby={undefined}>
              <SheetTitle className="sr-only">{m2t("consoleNavigation")}</SheetTitle>
              {sidebar("mobile")}
            </SheetContent>
          </Sheet>
        </nav>
      </div>
    </div>
  );
}
