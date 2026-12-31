import { useEffect, useState, type ClipboardEvent, type FormEvent } from "react";
import {
  ArrowDownWideNarrow, ArrowUpRight, Braces, ChevronRight, Chrome, Ellipsis, History, KeyRound,
  LoaderCircle, MessageSquare, Monitor, Pencil, Plus, RefreshCw, ShieldCheck, Trash2, UserRound, X, Zap,
} from "lucide-react";
import { Dialog, DropdownMenu } from "radix-ui";
import { BouncyAccordion } from "@/components/motion/bouncy-accordion";
import { Button } from "@/components/motion/button/base";
import { Tabs, TabsList, TabsTrigger } from "@/components/motion/tabs";
import { accountName, quotaStale, remaining, type Accounts } from "@/components/console/accounts";
import { BrowserLogin } from "@/components/console/browser-login";
import { RoutingPanel } from "@/components/console/account-routing";
import { Badge, Busy, PageHeading, Trouble, type Notify } from "@/components/console/primitives";
import { useResource } from "@/hooks/use-resource";
import { errorText, PRIMARY_ACCOUNT, type AccountResponse, type ConsoleApi } from "@/lib/api";
import type { MuseAccount } from "@/lib/contracts";
import { stampLabel } from "@/lib/presentation";
import { dateTimeFormat, formatNumber, localizedBackendText, m2t } from "@/lib/language";


function Steps({ firefox }: { firefox?: boolean }) {
  return (
    <ol className="cookie-steps">
      <li>{m2t("logIn2")} <a href="https://muse.ai" target="_blank" rel="noreferrer">muse.ai <ArrowUpRight size={13} /></a>{m2t("thenPress")} <kbd>F12</kbd>  {m2t("openTheDeveloperTools")}</li>
      <li>{firefox ? <>{m2t("goToStorageCookiesThenSelect")} <code>https://muse.ai</code>.</>
        : <>{m2t("goToAppsStorageCookiesThen")} <code>https://muse.ai</code>.</>}</li>
      <li>{m2t("found")} <code>hatch_sess</code>{m2t("copyTheValueColumnAndPaste")}</li>
    </ol>
  );
}

type Action = "add" | "login" | "rename" | "remove";
type Editor = { action: Action; account?: MuseAccount };
const titles = { add: m2t("addAMuseAccount"), login: m2t("updateLogin"), rename: m2t("editAccountNotes"), remove: m2t("deleteAccount") };
const compactTime = () => dateTimeFormat({
  month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
});
const sampleTime = () => dateTimeFormat({
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
});

type RadarState = "waiting" | "working" | "ready" | "sleeping" | "unread";

function accountRadar(item: MuseAccount, verifyingId: string, loading: boolean): {
  id: RadarState;
  label: string;
  tone: "warning" | "success" | "neutral" | "danger";
} {
  if (!item.cookie_present || item.expired) {
    return { id: "unread", label: "Belum terbaca", tone: "danger" };
  }
  if (verifyingId === item.id || loading) {
    return { id: "working", label: "Bekerja", tone: "warning" };
  }
  if (item.quota_error || item.authenticated === false) {
    return { id: "waiting", label: "Menunggu", tone: "warning" };
  }
  if (item.connected && item.authenticated) {
    return { id: "ready", label: "Selesai", tone: "success" };
  }
  return { id: "sleeping", label: "Tidur", tone: "neutral" };
}

function Quota({ item }: { item: MuseAccount }) {
  const quota = item.quota;
  if (!quota) return <div className="account-quota">
    <span>{m2t("theRestOfThisWeek")}</span>
    <strong className="quota-empty">{item.cookie_present ? "Kuota belum terbaca" : m2t("viewAfterLoggingIn")}</strong>
  </div>;
  const amount = quota.remaining_percent;
  return <div className="account-quota" data-low={amount < 20}>
    <div className="quota-heading">
      <span>{quotaStale(item) ? m2t("remainingFromLastTime") : m2t("theRestOfThisWeek")}</span><strong>{remaining(item)}</strong>
    </div>
    <div className="quota-track" role="meter" aria-label={m2t("remainingQuotaForThisWeek")} aria-valuenow={amount}
      aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${amount}%` }} /></div>
    <div className="quota-details">
      <span>{m2t("used")} {Number(quota.used_percent.toFixed(1))}%</span>
      {quota.topup_balance !== null && (
        <span className="quota-topup-pill">+{formatNumber(quota.topup_balance)} token</span>
      )}
      {quota.resets_at && <span title={stampLabel(quota.resets_at)}>
        {compactTime().format(new Date(quota.resets_at))}  {m2t("reset")}
      </span>}
    </div>
  </div>;
}

function QuotaHistory({ item }: { item: MuseAccount }) {
  const rows = item.quota_history;
  const extra = rows.some((row) => row.topup_balance !== null);
  return <div className="quota-history" id={`history-${item.id}`}>
    <table aria-label={m2t("quotaHistoryFor", { 0: accountName(item) })}>
      <thead><tr><th>{m2t("synchronizeTime")}</th><th>{m2t("used")}</th><th>{m2t("remaining")}</th>{extra && <th>{m2t("additionalMorphemes")}</th>}</tr></thead>
      <tbody>
        {rows.slice().reverse().map((row) => <tr key={row.checked_at}>
          <td><time dateTime={row.checked_at} title={stampLabel(row.checked_at)}>{sampleTime().format(new Date(row.checked_at))}</time></td>
          <td>{Number(row.used_percent.toFixed(1))}%</td>
          <td data-low={row.remaining_percent < 20}>{row.remaining_percent > 0 && row.remaining_percent < 0.1
            ? "<0.1" : Number(row.remaining_percent.toFixed(1))}%</td>
          {extra && <td>{row.topup_balance == null ? "—" : formatNumber(row.topup_balance)}</td>}
        </tr>)}
      </tbody>
    </table>
  </div>;
}

function AccountDialog({ editor, close, save, api, onBound }: {
  editor: Editor; close: () => void; save: (label: string, cookie: string) => Promise<void>;
  api: ConsoleApi; onBound: (result: AccountResponse) => void;
}) {
  const { account, action } = editor;
  const [label, setLabel] = useState(account?.label ?? "");
  const [cookie, setCookie] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const login = action === "login" || action === "add";
  const options = useResource(api.loginOptions, login);
  const [preferred, setPreferred] = useState<"browser" | "manual">();
  const method = preferred ?? "browser";
  const browser = login && method === "browser";
  const maskTextarea = CSS.supports("-webkit-text-security", "disc");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (browser || saving || (login && !cookie.trim())) return;
    setSaving(true);
    setError("");
    try {
      await save(label.trim(), cookie.trim());
      close();
    } catch (failure) {
      setError(errorText(failure, m2t("theOperationFailedPleaseTryAgain")));
      setSaving(false);
    }
  }

  function capturePasswordPaste(event: ClipboardEvent<HTMLInputElement>) {
    const pasted = event.clipboardData.getData("text");
    if (!/[\r\n]/.test(pasted)) return;
    // Native password fields strip line breaks; keep the pasted Netscape or
    // formatted JSON value in form state on browsers without textarea masking.
    event.preventDefault();
    setCookie(pasted);
    setError("");
  }

  const field = {
    id: "cookie-input",
    value: cookie,
    readOnly: saving,
    autoComplete: "off",
    autoCapitalize: "off",
    spellCheck: false,
    "aria-invalid": !!error,
    "aria-describedby": error ? "cookie-error" : undefined,
    placeholder: m2t("pasteTheContentsOfHatchSess"),
  };

  return <Dialog.Root open onOpenChange={(open) => { if (!open && !saving) close(); }}>
    <Dialog.Portal>
      <Dialog.Overlay className="proxy-dialog-overlay" />
      <Dialog.Content className="panel proxy-dialog account-dialog" aria-describedby={account ? "profile-desc" : undefined}>
        <form className="account-form" onSubmit={submit}>
          <header><Dialog.Title>{action === "login" && !account?.cookie_present ? m2t("logInToMuse") : titles[action]}</Dialog.Title>
            <Dialog.Close asChild><Button variant="ghost" size="icon" aria-label={m2t("close")} disabled={saving}><X size={17} /></Button></Dialog.Close>
          </header>
          {account && <Dialog.Description id="profile-desc">
            {action === "remove" ? m2t("theLoginCredentialsForWillBe", { 0: accountName(account) }) : account.identity || accountName(account)}
          </Dialog.Description>}
          {login && <Tabs<"browser" | "manual"> value={method} variant="segment" onValueChange={(next) => {
            if (next !== method) { setPreferred(next); setError(""); setCookie(""); }
          }}>
            <TabsList aria-label={m2t("loginMethods")} className="login-methods">
              <TabsTrigger value="browser" disabled={saving}><Monitor size={15} />{m2t("webLogin")}</TabsTrigger>
              <TabsTrigger value="manual" disabled={saving}><KeyRound size={15} />{m2t("manualImport")}</TabsTrigger>
            </TabsList>
          </Tabs>}
          {(action === "add" || action === "rename") && <label className="profile-label">

            {m2t("accountNotes")}
            <input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={40} readOnly={saving}
              placeholder={m2t("optionalSuchAsWorkOrPersonal")} autoComplete="off" />
          </label>}
          {browser && options.data && <BrowserLogin api={api} options={options.data} label={label}
            launch={action === "login" && !preferred} renewing={!!account?.cookie_present}
            target={account?.id ?? null} saving={saving} setSaving={setSaving} onSaved={(result) => {
              onBound(result);
              close();
            }} />}
          {browser && !!options.error && <Trouble retry={() => void options.refresh()}>{m2t("failedToRetrieveTheBrowserS")}</Trouble>}
          {login && options.loading && !preferred && <Busy>{m2t("loadingLoginMethods")}</Busy>}
          {login && !browser && (!options.loading || preferred) && <>
            <label className="profile-label" htmlFor="cookie-input">Muse Cookie
              {maskTextarea
                ? <textarea {...field} className="cookie-input" rows={4}
                    onChange={(event) => { setCookie(event.target.value); setError(""); }} />
                : <input {...field} className="cookie-input" type="password" onPaste={capturePasswordPaste}
                    onChange={(event) => { setCookie(event.target.value); setError(""); }} />}
            </label>
            <BouncyAccordion classNames={{ item: "cookie-guide-item", trigger: "cookie-guide-trigger" }} items={[
              { id: "chromium", title: m2t("copyCookiesFromChromeEdge"), icon: <Chrome size={17} />, description: <Steps /> },
              { id: "firefox", title: m2t("copyCookiesFromFirefox"), icon: <Braces size={17} />, description: <Steps firefox /> },
            ]} />
          </>}
          {error && <p id="cookie-error" className="field-error" role="alert">{error}</p>}
          {!browser && <div className="proxy-dialog-actions">
            <Dialog.Close asChild><Button variant="outline" disabled={saving}>{m2t("cancel")}</Button></Dialog.Close>
            <Button type="submit" className={action === "remove" ? "remove-profile" : ""}
              disabled={saving || (login && !cookie.trim()) || (action === "rename" && label.trim() === account?.label)}>
              {saving && <LoaderCircle size={16} className="motion-safe:animate-spin" />}
              {login ? saving ? m2t("verifying3") : m2t("verifyAndSave") : action === "rename" ? m2t("saveNotes") : m2t("confirmRemoval")}
            </Button>
          </div>}
        </form>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}

export function CookiePage({ api, notify, accounts, mock, onUpdated, onRemoved, openChat, loginId, onLoginOpened }: {
  api: ConsoleApi; notify: Notify; accounts: Accounts; mock: boolean;
  loginId?: string; onLoginOpened: () => void;
  onUpdated: () => void; onRemoved: (id: string) => void; openChat: () => void;
}) {
  const [editor, setEditor] = useState<Editor>();
  const [verifying, setVerifying] = useState("");
  const [refreshAll, setRefreshAll] = useState(false);
  const [historyId, setHistoryId] = useState("");
  const [toggling, setToggling] = useState("");
  const [sortByQuota, setSortByQuota] = useState(false);
  const routes = useResource(api.getRouting);
  useEffect(() => {
    if (!loginId || !accounts.data) return;
    const account = accounts.data.find((item) => item.id === loginId);
    if (account) setEditor({ action: "login", account });
    onLoginOpened();
  }, [loginId, accounts.data, onLoginOpened]);
  const rows = [...(accounts.data ?? [])].sort((a, b) => {
    if (sortByQuota) {
      const qa = a.quota ? a.quota.remaining_percent : -1;
      const qb = b.quota ? b.quota.remaining_percent : -1;
      if (qb !== qa) return qb - qa;
    }
    return Number(b.id === api.accountId) - Number(a.id === api.accountId);
  });
  const radarCounts = rows.reduce(
    (acc, item) => {
      const r = accountRadar(item, verifying, accounts.refreshing.has(item.id));
      acc[r.id] += 1;
      return acc;
    },
    { working: 0, ready: 0, waiting: 0, sleeping: 0, unread: 0 },
  );
  const busy = !!accounts.switching || !!verifying || refreshAll || !!toggling;

  async function save(label: string, cookie: string) {
    if (!editor) return;
    const { action, account } = editor;
    if (action === "login" && account?.id === PRIMARY_ACCOUNT) {
      await api.updateCookie(cookie, account.vm_id);
      await accounts.refresh();
      onUpdated();
      notify({ title: m2t("theInitialAccountHasBeenUpdated"), status: "success" });
      void accounts.quota(PRIMARY_ACCOUNT, true);
      return;
    }
    const result = account && action !== "add"
      ? await api.accountAction(account.id, action, action === "login" ? { cookie } : action === "rename" ? { label } : {})
      : await api.addAccount(label, cookie);
    saved(result, action);
  }

  function saved(result: AccountResponse, action: Action) {
    accounts.update(() => result.accounts);
    if (action === "remove") onRemoved(result.id);
    if (action === "login" && result.id === api.accountId) onUpdated();
    if (action === "login" || action === "add") void accounts.quota(result.id, true);
    const messages = { add: m2t("accountAdded"), login: editor?.account?.cookie_present ? m2t("loginUpdated") : m2t("accountAlreadyLinked"), rename: m2t("noteSaved"), remove: m2t("theAccountHasBeenRemoved") };
    notify({ title: messages[action], status: "success" });
  }

  async function verify(id: string) {
    setVerifying(id);
    try {
      const result = await api.accountAction(id, "verify");
      accounts.update(() => result.accounts);
      notify({ title: m2t("loginVerificationSuccessful"), status: "success" });
    } catch (failure) {
      notify({ title: errorText(failure, m2t("accountVerificationFailed")), status: "error" });
      void accounts.refresh();
    } finally {
      setVerifying("");
      if (id === api.accountId) onUpdated();
    }
  }

  async function toggleYolo(item: MuseAccount) {
    setToggling(item.id);
    try {
      const result = await api.accountAction(item.id, "yolo", { enabled: !item.yolo_mode });
      accounts.update(() => result.accounts);
      if (item.id === api.accountId) onUpdated();
      notify({ title: m2t("yoloAutoApprovalFor", { 0: accountName(item), 1: item.yolo_mode ? m2t("disabledVerb") : m2t("enabledVerb") }), status: "success" });
    } catch (failure) {
      notify({ title: errorText(failure, m2t("failedToSwitchToYOLO")), status: "error" });
      void accounts.refresh();
    } finally {
      setToggling("");
    }
  }

  async function refresh() {
    setRefreshAll(true);
    try {
      for (const item of rows) if (item.cookie_present && !item.expired) await accounts.quota(item.id);
    } finally {
      setRefreshAll(false);
    }
  }

  return <div className="page cookie-page">
    <PageHeading title={m2t("accounts")}>
      {mock && <Badge>{m2t("simulatedData")}</Badge>}
      {rows.length > 1 && <Button variant={sortByQuota ? "primary" : "outline"} size="sm" className="action-button"
        aria-pressed={sortByQuota} onClick={() => setSortByQuota((prev) => !prev)}>
        <ArrowDownWideNarrow size={15} />{sortByQuota ? "Urut: Sisa Kuota" : "Urutkan Kuota"}
      </Button>}
      {rows.length > 1 && <Button variant="outline" size="sm" className="action-button"
        disabled={busy || accounts.refreshing.size > 0 || !rows.some((row) => row.cookie_present && !row.expired)} onClick={() => void refresh()}>
        <RefreshCw size={15} className={refreshAll ? "motion-safe:animate-spin" : ""} />{m2t("refreshAllLimits")}
      </Button>}
      <Button size="sm" className="action-button" onClick={() => setEditor({ action: "add" })} disabled={busy}>
        <Plus size={16} />{m2t("addAccount")}
      </Button>
    </PageHeading>
    {!!rows.length && (
      <div className="radar-strip" role="status" aria-label="Radar status akun">
        <span className="radar-pill" data-state="working"><i />Bekerja <strong>{radarCounts.working}</strong></span>
        <span className="radar-pill" data-state="ready"><i />Selesai <strong>{radarCounts.ready}</strong></span>
        <span className="radar-pill" data-state="waiting"><i />Menunggu <strong>{radarCounts.waiting}</strong></span>
        <span className="radar-pill" data-state="sleeping"><i />Tidur <strong>{radarCounts.sleeping}</strong></span>
        <span className="radar-pill" data-state="unread"><i />Belum terbaca <strong>{radarCounts.unread}</strong></span>
      </div>
    )}
    {!!accounts.error && <Trouble retry={() => void accounts.refresh()}>{m2t("failedToReadTheAccountList")}</Trouble>}
    {!accounts.data && accounts.loading && <Busy>{m2t("loadingAccount")}</Busy>}
    <div className="profile-list">
      <RoutingPanel api={api} accounts={accounts} routes={routes} notify={notify} />
      {rows.map((item) => {
        const active = api.accountId === item.id;
        const primary = item.id === PRIMARY_ACCOUNT;
        const name = accountName(item);
        const loading = accounts.refreshing.has(item.id);
        const online = item.connected && item.authenticated && !item.expired;
        const radar = accountRadar(item, verifying, loading);
        const assigned = item.is_service || !!routes.data && (Object.values(routes.data.channels).includes(item.id)
          || routes.data.keys.some((key) => key.account === item.id));
        const showHistory = historyId === item.id;
        return <section key={item.id} className="panel profile-row" data-active={active} aria-label={name}>
          <div className="profile-main">
            <div className="profile-identity">
              <span className="icon-tile">{item.is_service ? <ShieldCheck size={20} /> : <UserRound size={20} />}</span>
              <div><div className="profile-title"><h2>{name}</h2>
                {active && <Badge tone="success">{m2t("currently")}</Badge>}
                <Badge tone={radar.tone}>{radar.label}</Badge>
                {item.is_service && <Badge>{m2t("serviceAccount")}</Badge>}
                {item.quota?.plan && !mock && <span className="profile-plan">{item.quota.plan}</span>}
              </div>
              <div className="profile-sub">
                {item.label && item.identity && <span>{item.identity}</span>}
                <span data-verified={online} className={item.expired ? "account-expired" : undefined}
                  title={item.last_checked_at ? m2t("lastChecked", { 0: stampLabel(item.last_checked_at) }) : undefined}>
                  {verifying === item.id ? m2t("verifying2") : !item.cookie_present ? m2t("notLoggedIn") : item.expired ? m2t("loginHasExpired")
                    : online === null ? m2t("saved") : online ? m2t("online") : m2t("offline2")}
                </span>
              </div></div>
            </div>
            <Quota item={item} />
            <div className="profile-actions">
              {!item.cookie_present || item.expired
                ? <Button size="sm" disabled={busy} onClick={() => setEditor({ action: "login", account: item })}>
                    <KeyRound size={14} />{item.cookie_present ? m2t("logInAgain") : m2t("logInToMuse")}
                  </Button>
                : active ? <Button size="sm" variant="outline" disabled={busy} onClick={openChat}>
                    <MessageSquare size={14} />{m2t("enterTheConversation")}
                  </Button>
                : <Button size="sm" variant="outline" disabled={busy} onClick={() => void accounts.switchTo(item)}>
                    {accounts.switching === item.id ? m2t("verifying2") : m2t("switch")}<ChevronRight size={14} />
                  </Button>}
              {item.cookie_present && !item.expired && <Button size="icon" variant="ghost" className="refresh-quota" aria-label={m2t("refreshQuotaFor", { 0: name })} title={m2t("refreshQuota")}
                disabled={busy || loading} onClick={() => void accounts.quota(item.id)}>
                <RefreshCw size={16} className={loading ? "motion-safe:animate-spin" : ""} />
              </Button>}
              <DropdownMenu.Root>
                <DropdownMenu.Trigger asChild>
                  <Button variant="ghost" size="icon" title={m2t("accountManagement")} aria-label={m2t("accountActionsFor", { 0: name })} disabled={busy}>
                    <Ellipsis size={18} />
                  </Button>
                </DropdownMenu.Trigger>
                <DropdownMenu.Portal>
                  <DropdownMenu.Content className="menu-surface account-menu profile-actions-menu" sideOffset={6} align="end" collisionPadding={10}>
                    <DropdownMenu.Item onSelect={() => setEditor({ action: "rename", account: item })}><Pencil size={15} />{m2t("editNotes")}</DropdownMenu.Item>
                    {item.cookie_present && <DropdownMenu.Item onSelect={() => void verify(item.id)}><ShieldCheck size={15} />{m2t("reVerify")}</DropdownMenu.Item>}
                    {item.cookie_present && <DropdownMenu.Item disabled={loading} onSelect={() => setEditor({ action: "login", account: item })}><KeyRound size={15} />{m2t("updateLogin")}</DropdownMenu.Item>}
                    {!primary && !active && <>
                      <DropdownMenu.Separator />
                      <DropdownMenu.Item className="remove-item" disabled={loading || assigned} onSelect={() => setEditor({ action: "remove", account: item })}>
                        <Trash2 size={15} />{assigned ? m2t("firstCancelTheAssignment") : m2t("deleteAccount2")}
                      </DropdownMenu.Item>
                    </>}
                  </DropdownMenu.Content>
                </DropdownMenu.Portal>
              </DropdownMenu.Root>
            </div>
          </div>
          {(item.cookie_present || item.yolo_mode) && <footer>
            <Button variant="ghost" size="sm" className="yolo-switch" aria-pressed={item.yolo_mode}
              title={item.yolo_mode ? m2t("turnOffAutomaticApproval") : m2t("automaticallyApproveAllRequestsFromThis")}
              disabled={busy || (item.expired && !item.yolo_mode)} onClick={() => void toggleYolo(item)}>
              {toggling === item.id ? <LoaderCircle size={14} className="motion-safe:animate-spin" /> : <Zap size={14} />}
              {item.yolo_mode ? m2t("turnOffYOLO") : m2t("enableYOLO")}
            </Button>
            {item.quota && item.quota.topup_balance !== null && <span>{m2t("additionalMorphemes")} <strong>{formatNumber(item.quota.topup_balance)}</strong>
              {item.quota.topup_total !== null && ` / ${formatNumber(item.quota.topup_total)}`}</span>}
            {(item.quota || loading) && <span>{loading ? m2t("refreshing") : m2t("updatedOn", { 0: stampLabel(item.quota!.checked_at) })}</span>}
            {!!item.quota_history.length && <Button variant="ghost" size="sm" className="quota-history-button"
              aria-controls={showHistory ? `history-${item.id}` : undefined} aria-expanded={showHistory}
              onClick={() => setHistoryId(showHistory ? "" : item.id)}>
              <History size={14} />{showHistory ? m2t("hideHistory") : m2t("creditLimitHistory")}
            </Button>}
          </footer>}
          {showHistory && !!item.quota_history.length && <QuotaHistory item={item} />}
          {item.quota_error && <p className="field-error" role="alert">{localizedBackendText(item.quota_error)}</p>}
        </section>;
      })}
    </div>
    {editor && <AccountDialog editor={editor} close={() => setEditor(undefined)} save={save} api={api}
      onBound={(result) => saved(result, editor.action)} />}
  </div>;
}
