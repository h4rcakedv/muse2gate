import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { ArrowRight, KeyRound, LoaderCircle, RefreshCw } from "lucide-react";
import { MotionConfig } from "motion/react";
import { AnimatedToastStack, useAnimatedToastStack } from "@/components/motion/animated-toast-stack";
import { Button } from "@/components/motion/button/base";
import { ErrorBoundary } from "@/components/console/error-boundary";
import { Busy, GateCard, Trouble } from "@/components/console/primitives";
import { Shell, usePage } from "@/components/console/shell";
import { accountName, AccountMenu, useAccounts } from "@/components/console/accounts";
import { sessionKey, useLiveActivity } from "@/hooks/use-live-activity";
import { useResource } from "@/hooks/use-resource";
import { useTheme } from "@/hooks/use-theme";
import { ACCOUNT_KEY, ApiError, createApi, errorText, health, PRIMARY_ACCOUNT, TOKEN_KEY, verify } from "@/lib/api";
import { isImChannel } from "@/lib/channels";
import type { ActivityEvent, ApprovalRequest, Health } from "@/lib/contracts";
import { LocaleProvider } from "@/lib/i18n";
import type { HistorySearch } from "@/pages/info";
import type { AccountDrafts } from "@/pages/chat";
import { OverviewPage } from "@/pages/overview";
import { languageNamespaces, localeTag, m2t } from "@/lib/language";


function storageGet(kind: "localStorage" | "sessionStorage", key: string): string | null {
  try {
    return window[kind].getItem(key);
  } catch {
    return null;
  }
}

function storageSet(kind: "localStorage" | "sessionStorage", key: string, value: string): void {
  try {
    window[kind].setItem(key, value);
  } catch {
    return;
  }
}

function storageRemove(kind: "localStorage" | "sessionStorage", key: string): void {
  try {
    window[kind].removeItem(key);
  } catch {
    return;
  }
}

const AboutPage = lazy(() => import("@/pages/about").then(({ AboutPage }) => ({ default: AboutPage })));
const AcpPage = lazy(() => import("@/pages/acp").then(({ AcpPage }) => ({ default: AcpPage })));
const ActivityPage = lazy(() => import("@/pages/activity").then(({ ActivityPage }) => ({ default: ActivityPage })));
const ApiAccessPage = lazy(() => import("@/pages/api-access").then(({ ApiAccessPage }) => ({ default: ApiAccessPage })));
const ApprovalsPage = lazy(() => import("@/pages/approvals").then(({ ApprovalsPage }) => ({ default: ApprovalsPage })));
const ChatPage = lazy(() => import("@/pages/chat").then(({ ChatPage }) => ({ default: ChatPage })));
const CookiePage = lazy(() => import("@/pages/cookie").then(({ CookiePage }) => ({ default: CookiePage })));
const GroupChatPage = lazy(() => import("@/pages/group-chat").then(({ GroupChatPage }) => ({ default: GroupChatPage })));
const InfoPage = lazy(() => import("@/pages/info").then(({ InfoPage }) => ({ default: InfoPage })));
const ProxyPage = lazy(() => import("@/pages/proxy").then(({ ProxyPage }) => ({ default: ProxyPage })));
const PushPage = lazy(() => import("@/pages/push").then(({ PushPage }) => ({ default: PushPage })));
const SettingsPage = lazy(() => import("@/pages/settings").then(({ SettingsPage }) => ({ default: SettingsPage })));
const StatsPage = lazy(() => import("@/pages/stats").then(({ StatsPage }) => ({ default: StatsPage })));

function Console({
  healthInfo, token, onLogout, onExpired, appearance, accountId, selectAccount, drafts,
}: {
  healthInfo: Health;
  token: string;
  onLogout: () => void;
  onExpired: () => void;
  appearance: ReturnType<typeof useTheme>;
  accountId: string;
  selectAccount: (id: string) => void;
  drafts: AccountDrafts;
}) {
  const { toasts, showToast: notify, dismissToast, pause, resume } = useAnimatedToastStack({ limit: 4 });
  const api = useMemo(() => createApi(token, accountId), [token, accountId]);
  const status = useResource(api.status);
  const [updateRequest, setUpdateRequest] = useState({ force: false });
  const readUpdate = useCallback((signal: AbortSignal) => api.checkUpdate(updateRequest.force, signal), [api, updateRequest]);
  const updateCheck = useResource(readUpdate);
  const [decisions, setDecisions] = useState(() => new Map<string, ApprovalRequest>());
  const settingsDirty = useRef(false);
  const onDirtyChange = useCallback((dirty: boolean) => { settingsDirty.current = dirty; }, []);
  const confirmLeave = useCallback(() => !settingsDirty.current || window.confirm(m2t("theSystemSettingsHaveNotBeen")), []);
  const { page, go } = usePage(confirmLeave);
  const yoloMode = status.data?.yolo_mode;
  const approvals = useResource(api.approvals, page === "approvals" && !!status.data && !yoloMode);
  const accounts = useAccounts(api, notify, selectAccount, confirmLeave, page);
  const [loginId, setLoginId] = useState<string>();
  const manage = useRef<(id?: string) => void>(() => {});
  manage.current = (id) => { if (go("cookie")) setLoginId(id); };
  const alerted = useRef(new Set<string>());
  useEffect(() => {
    if (!accounts.data) return;
    const expired = accounts.data.filter((item) => item.expired);
    for (const item of expired) {
      if (alerted.current.has(item.id)) continue;
      notify({
        status: "error", title: m2t("sessionExpired", { 0: accountName(item) }), duration: 12_000,
        action: { label: m2t("logInAgain"), onClick: (toast) => { dismissToast(toast.id); manage.current(item.id); } },
      });
    }
    alerted.current = new Set(expired.map((item) => item.id));
  }, [accounts.data, notify, dismissToast]);
  const missingAccount = accountId !== PRIMARY_ACCOUNT && !!accounts.data && !accounts.current;
  const refreshAccounts = accounts.refresh;
  useEffect(() => {
    if (missingAccount) drafts.delete(accountId);
  }, [accountId, missingAccount, drafts]);
  const [chatVisited, setChatVisited] = useState(page === "chat");
  const [chatKey, setChatKey] = useState(drafts.get(accountId)?.selected ?? sessionKey(null));
  const [historySearch, setHistorySearch] = useState<HistorySearch>();
  const refreshStatus = status.refresh;
  const refreshApprovals = approvals.refresh;

  useEffect(() => {
    if (page === "chat") setChatVisited(true);
    if (page !== "chat" && page !== "info") setHistorySearch(undefined);
  }, [page]);

  const gatewayAuthenticated = status.data?.gateway.authenticated;
  const previousAuth = useRef<boolean | undefined>(undefined);
  useEffect(() => {
    // Retry once on auth recovery. A failed request also changes approvals.error.
    if (previousAuth.current === false && gatewayAuthenticated && approvals.error) void refreshApprovals();
    previousAuth.current = gatewayAuthenticated;
  }, [gatewayAuthenticated, approvals.error, refreshApprovals]);

  useEffect(() => {
    const timer = setInterval(() => {
      if (!document.hidden) void refreshStatus();
    }, 15_000);
    return () => clearInterval(timer);
  }, [refreshStatus]);

  useEffect(() => {
    if (!healthInfo.auth_required || !(status.error instanceof ApiError) || status.error.status !== 401) return;
    const controller = new AbortController();
    // A protected endpoint can also return 401 when Muse's upstream Cookie
    // expires. Verify the administrator token independently before signing out.
    void verify(token, controller.signal).then(
      (result) => { if (!controller.signal.aborted && !result.ok) onExpired(); },
      (error: unknown) => {
        if (!controller.signal.aborted && error instanceof ApiError && error.status === 401) onExpired();
      },
    );
    return () => controller.abort();
  }, [status.error, healthInfo.auth_required, token, onExpired]);

  // The SSE subscription stays mounted when the approvals page opens or closes.
  const readPending = useRef(refreshApprovals);
  readPending.current = refreshApprovals;
  const handleActivity = useCallback((event: ActivityEvent) => {
    if (event.kind === "approval" || event.kind === "auth") void readPending.current();
    if (event.kind === "auth") void refreshAccounts();
    if (["auth", "channel", "network", "approval"].includes(event.kind) || event.metadata?.yolo_mode !== undefined) void refreshStatus();
  }, [refreshAccounts, refreshStatus]);
  const handleReconnect = useCallback(() => {
    void refreshStatus();
    void readPending.current();
  }, [refreshStatus]);
  const live = useLiveActivity(api, handleActivity, handleReconnect);
  // The gateway can return pending requests only. Keep the decisions confirmed
  // by this console visible when subsequent stream-triggered reads arrive.
  const visibleApprovals = useMemo(() => {
    if (!approvals.data) return undefined;
    const entries = new Map(decisions);
    for (const approval of approvals.data) {
      if (approval.status !== "pending" || !entries.has(approval.approval_id)) entries.set(approval.approval_id, approval);
    }
    return [...entries.values()];
  }, [decisions, approvals.data]);
  const pending = yoloMode ? undefined : page === "approvals" && visibleApprovals && !approvals.error
    ? visibleApprovals.filter((approval) => approval.status === "pending").length
    : status.data?.pending_approvals_count ?? undefined;
  const connectedChannels = status.data?.channels.filter(({ channel, enabled, connected }) =>
    isImChannel(channel) && enabled && connected).length;

  if (missingAccount) return <GateCard>
    <Trouble>{m2t("theMuseAccountYouUsedLast")}</Trouble>
    <Button onClick={() => { go("cookie"); selectAccount(PRIMARY_ACCOUNT); }}>{m2t("goToAccountManagement")}</Button>
  </GateCard>;

  return <ErrorBoundary>
    <Shell page={page} go={go} pending={pending} connectedChannels={connectedChannels} stream={live.state}
      accountMenu={<AccountMenu accounts={accounts} manage={manage.current} />}
      version={healthInfo.version} hasUpdate={!!updateCheck.data?.has_update && !updateCheck.data.error} {...appearance}
      onLogout={healthInfo.auth_required ? () => { if (confirmLeave()) onLogout(); } : undefined}>
      {page === "overview" && <OverviewPage status={status} api={api} notify={notify} go={go} accounts={accounts} />}
      <ErrorBoundary>
      <Suspense fallback={<Busy>{m2t("loadingPage")}</Busy>}>
        {page === "info" && <InfoPage api={api} go={go} notify={notify} initialSearch={historySearch} sessionRevision={live.sessionRevision}
          openChat={(id, search) => {
            setHistorySearch(search);
            setChatKey(sessionKey(id));
            go("chat");
          }} />}
        {page === "acp" && <AcpPage api={api} notify={notify} accounts={accounts} />}
        {page === "api-access" && <ApiAccessPage api={api} notify={notify} go={go} />}
        {page === "cookie" && <CookiePage accounts={accounts} api={api} notify={notify} mock={healthInfo.mock_mode}
          loginId={loginId} onLoginOpened={() => setLoginId(undefined)}
          openChat={() => go("chat")}
          onRemoved={(id) => drafts.delete(id)}
          onUpdated={() => { void refreshStatus(); void refreshApprovals(); }} />}
        {page === "proxy" && <ProxyPage api={api} notify={notify} onUpdated={() => void refreshStatus()} />}
        {page === "push" && <PushPage api={api} notify={notify} onUpdated={() => void refreshStatus()} />}
        {page === "settings" && <SettingsPage api={api} notify={notify} channels={status.data?.channels} onDirtyChange={onDirtyChange}
          onUpdated={({ channel_statuses, reloaded_sections }) => {
            status.update((current) => current && { ...current, channels: channel_statuses });
            if (reloaded_sections.includes("muse")) void refreshAccounts();
            void refreshStatus();
            if (reloaded_sections.includes("update")) {
              updateCheck.update(() => undefined);
              setUpdateRequest({ force: true });
            }
          }} />}
        {page === "about" && <AboutPage api={api} notify={notify} update={updateCheck}
          onCheck={() => setUpdateRequest({ force: true })} go={(target) => void go(target)} />}
        {page === "group-chat" && <GroupChatPage api={api} accounts={accounts} notify={notify} />}
        {page === "approvals" && !status.data && (status.error
          ? <Trouble retry={() => void refreshStatus()}>{m2t("failedToReadTheApprovalMode")}</Trouble> : <Busy>{m2t("loadingApprovalMode")}</Busy>)}
        {page === "approvals" && status.data && <ApprovalsPage approvals={{ ...approvals, data: visibleApprovals }} api={api} notify={notify}
          yoloMode={!!yoloMode} events={live.events} readFailures={status.data.approval_read_failures ?? 0}
          showLogs={() => go("activity")} onModeChange={(enabled) => {
            status.update((current) => current && { ...current, yolo_mode: enabled });
            void refreshAccounts();
          }}
          onDecided={(saved) => {
            if (saved.status !== "pending") setDecisions((current) => new Map(current).set(saved.approval_id, saved));
            void refreshApprovals();
          }} />}
        {page === "activity" && <ActivityPage live={live} api={api} notify={notify} />}
        {page === "stats" && <StatsPage api={api} status={status} go={go} />}
        {(chatVisited || page === "chat") && (
          <div className="chat-route" hidden={page !== "chat"}>
            <ChatPage api={api} live={live} active={page === "chat"} notify={notify} drafts={drafts}
              selectedKey={chatKey} onSelect={(key) => {
                setChatKey(key);
                setHistorySearch(undefined);
              }} onSearch={() => {
                setHistorySearch(historySearch ?? { scope: chatKey === sessionKey(null) ? "all" : chatKey, query: "", limit: 15 });
                go("info");
              }} />
          </div>
        )}
      </Suspense>
      </ErrorBoundary>
    </Shell>
    <AnimatedToastStack toasts={toasts} onDismiss={dismissToast} position="top-right" fixed
      onPause={pause} onResume={resume}
      labels={{ dismiss: m2t("closeNotification"), region: m2t("notifications"), more: m2t("thereAreMoreNotifications") }} />
  </ErrorBoundary>;
}

function SignIn({ onSignIn, initialError }: { onSignIn: (token: string) => void; initialError: string }) {
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(initialError);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const candidate = token.trim();
    if (!candidate || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await verify(candidate);
      if (!result.ok) throw new ApiError(401, m2t("theAdministratorTokenIsInvalid"));
      onSignIn(candidate);
    } catch (failure) {
      setError(failure instanceof ApiError && failure.status === 401
        ? m2t("theAdministratorTokenIsInvalidPlease")
        : errorText(failure, m2t("verificationFailedPleaseTryAgain")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <GateCard>
      <h2 className="gate-heading">{m2t("loginTitle")}</h2>
      <p className="gate-subtitle">{m2t("loginSubtitle")}</p>
      <form className="gate-form" onSubmit={submit}>
        <label htmlFor="admin-token">{m2t("adminToken")}</label>
        <div className="token-field"><KeyRound size={18} aria-hidden="true" />
          <input id="admin-token" type="password" autoComplete="current-password" autoCapitalize="off"
            spellCheck={false} required value={token} readOnly={busy} autoFocus
            aria-invalid={!!error} aria-describedby={error ? "token-error" : undefined}
            onChange={(event) => { setToken(event.target.value); setError(""); }} />
        </div>
        {error && <p className="field-error" id="token-error" role="alert">{error}</p>}
        <Button type="submit" disabled={!token.trim() || busy} className="gate-submit">
          {busy ? <>{m2t("verifying")}<LoaderCircle className="motion-safe:animate-spin" size={16} /></>
            : <>{m2t("enterConsole")}<ArrowRight size={17} /></>}
        </Button>
        <p className="gate-note">{m2t("loginNote")}</p>
      </form>
    </GateCard>
  );
}

export function App() {
  const appearance = useTheme();
  const drafts = useRef<AccountDrafts>(new Map());
  const [accountId, setAccountId] = useState(() => storageGet("sessionStorage", ACCOUNT_KEY) || PRIMARY_ACCOUNT);
  const selectAccount = useCallback((id: string) => {
    storageSet("sessionStorage", ACCOUNT_KEY, id);
    setAccountId(id);
  }, []);
  const [info, setInfo] = useState<Health>();
  const [token, setToken] = useState<string | null>(null);
  const [bootError, setBootError] = useState("");
  const [signInError, setSignInError] = useState("");
  const [bootAttempt, setBootAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    setBootError("");
    void (async () => {
      try {
        const result = await health(signal);
        if (signal.aborted) return;
        if (!result.ok) throw new ApiError(503, m2t("theMuse2gateServiceIsNotReady"));
        const saved = result.auth_required ? storageGet("localStorage", TOKEN_KEY) : null;
        let verified: string | null = result.auth_required ? null : "";
        if (saved) {
          try {
            if (!(await verify(saved, signal)).ok) throw new ApiError(401, m2t("theAdministratorTokenIsInvalid"));
            verified = saved;
          } catch (error) {
            if (signal.aborted) return;
            if (!(error instanceof ApiError) || error.status !== 401) throw error;
            storageRemove("localStorage", TOKEN_KEY);
            setSignInError(m2t("theSavedTokenHasExpiredPlease"));
          }
        }
        if (signal.aborted) return;
        setInfo(result);
        setToken(verified);
      } catch (error) {
        if (!signal.aborted) setBootError(errorText(error, m2t("failedToCheckTheServiceStatus")));
      }
    })();
    return () => controller.abort();
  }, [bootAttempt]);

  const signIn = (verified: string) => {
    storageSet("localStorage", TOKEN_KEY, verified);
    setSignInError("");
    setToken(verified);
  };
  const logout = useCallback(() => {
    drafts.current.clear();
    storageRemove("sessionStorage", ACCOUNT_KEY);
    setAccountId(PRIMARY_ACCOUNT);
    storageRemove("localStorage", TOKEN_KEY);
    setSignInError("");
    setToken(null);
  }, []);
  const expire = useCallback(() => {
    drafts.current.clear();
    storageRemove("sessionStorage", ACCOUNT_KEY);
    setAccountId(PRIMARY_ACCOUNT);
    storageRemove("localStorage", TOKEN_KEY);
    setSignInError(m2t("theAdministratorTokenHasExpiredPlease"));
    setToken(null);
  }, []);

  return (
    <LocaleProvider locale={localeTag()} messages={languageNamespaces()}>
    <MotionConfig reducedMotion="user">
      {!info ? (
        <GateCard>
          {bootError ? <>
            <Trouble>{bootError}</Trouble>
            <Button variant="outline" onClick={() => setBootAttempt((count) => count + 1)}><RefreshCw size={16} />{m2t("retry")}</Button>
          </> : <Busy>{m2t("checkingServiceStatus")}</Busy>}
        </GateCard>
      ) : token === null ? (
        <SignIn onSignIn={signIn} initialError={signInError} />
      ) : (
        <Console key={accountId} accountId={accountId} selectAccount={selectAccount} drafts={drafts.current}
          healthInfo={info} token={token} onLogout={logout} onExpired={expire} appearance={appearance} />
      )}
    </MotionConfig>
    </LocaleProvider>
  );
}
