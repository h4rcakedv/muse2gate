import { useEffect, useState, type ReactNode } from "react";
import {
  AudioLines, CircleAlert, FlaskConical, RadioTower,
  RefreshCw, Server, ShieldCheck, SlidersHorizontal, Sparkles, Waypoints, Zap,
} from "lucide-react";
import { Button, ButtonLink } from "@/components/motion/button/base";
import { Badge, Busy, PageHeading, Trouble, type Notify } from "@/components/console/primitives";
import { quotaStale, remaining, type Accounts } from "@/components/console/accounts";
import {
  ContentStockPanel,
  EncryptedBackupPanel,
  MonitorGridPanel,
  Stats7DayPanel,
} from "@/components/console/dashboard-extras";
import { getHeroMeta, heroByHour, type HeroThemeId } from "@/hooks/use-theme";
import { useResource, type Resource } from "@/hooks/use-resource";
import { errorText, type ConsoleApi } from "@/lib/api";
import { channelLabel, channelState, imChannels, imPlatforms } from "@/lib/channels";
import type { ChannelStatus, GatewayStatus, ImChannel, MuseAccount, Status } from "@/lib/contracts";
import { cookieStatus, stampLabel, timeLabel } from "@/lib/presentation";
import { ttsProviderLabels } from "@/lib/settings-fields";
import { localizedBackendText, m2t } from "@/lib/language";


type ChannelStatuses = ReadonlyMap<ChannelStatus["channel"], ChannelStatus>;

function SignalMap({ connected, channels }: { connected: boolean; channels: ChannelStatuses }) {
  const count = imChannels.length;
  const ports = imChannels.map((channel, index) => ({
    channel,
    y: count <= 1 ? 78 : 16 + (124 * index) / (count - 1),
    active: connected && channelState(channels.get(channel)).id === "connected",
  }));
  return (
    <svg aria-hidden="true" viewBox="0 0 216 156" className="gateway-map" fill="none">
      <g className="map-guides">
        <path d="M8 26h200M8 52h200M8 78h200M8 104h200M8 130h200M30 12v132M56 12v132M82 12v132M108 12v132M134 12v132M160 12v132M186 12v132" />
        <circle cx="108" cy="78" r="43" />
        <circle cx="108" cy="78" r="64" strokeDasharray="2 6" />
      </g>
      <path className="map-signal" data-online={connected} d="M31 78h53" />
      {ports.map(({ channel, y, active }) => <g key={channel}>
        <path className="map-signal map-branch" data-online={active} d={`M131 78c23 0 23 ${y - 78} 41 ${y - 78}h14`} />
        <circle className="map-port" data-online={active} cx="186" cy={y} r="3.5" />
      </g>)}
      <rect className="map-node" x="84" y="54" width="47" height="48" />
      <path className="map-glyph" d="M94 78h10m0 0 9-9h7m-16 9 9 9h7" />
      <circle className="map-port" data-online={connected} cx="31" cy="78" r="3.5" />
    </svg>
  );
}

function Gateway({ gateway, channels, account, manage }: {
  gateway: GatewayStatus; channels: ChannelStatuses; account?: MuseAccount; manage: () => void;
}) {
  const cookie = cookieStatus(gateway);
  return (
    <section className="gateway-panel" aria-labelledby="gateway-title">
      <div className="gateway-head">
        <span className="gateway-icon"><Server size={20} aria-hidden="true" /></span>
        <div>
          <h2 id="gateway-title">{m2t("museUpstreamGateway")}</h2>
          <div className="gateway-status-line">
            <span className="gateway-led" data-online={gateway.connected} />
            <span>{gateway.connected ? m2t("connected") : m2t("notConnected")}</span>
            {gateway.mock_mode && <span className="gateway-mode">Mock</span>}
          </div>
        </div>
      </div>
      <div className="gateway-main">
        <dl className="gateway-data">
          <div><dt>{m2t("certificationStatus")}</dt><dd>{account?.expired ? m2t("loginHasExpired") : gateway.authenticated ? m2t("verified") : m2t("notVerified")}</dd></div>
          <div><dt>Cookie</dt><dd>{account?.expired ? m2t("needsToBeUpdated") : cookie.label}</dd></div>
          <div><dt>VM ID</dt><dd className="technical">{gateway.vm_id || "—"}</dd></div>
          <div><dt>{m2t("account")}</dt><dd className="technical">{gateway.identity || "—"}</dd></div>
        </dl>
        <SignalMap connected={gateway.connected} channels={channels} />
      </div>
      {gateway.last_error && <div className="gateway-error" role="alert"><CircleAlert size={16} />{localizedBackendText(gateway.last_error)}</div>}
      {account?.quota && <button type="button" className="gateway-quota" onClick={manage}>
        <span>{gateway.mock_mode ? m2t("simulatedWeeklyQuota") : m2t("theRestOfThisWeek")}{quotaStale(account) ? m2t("lastTime") : ""}</span>
        <span className="quota-track"><span style={{ width: `${account.quota.remaining_percent}%` }} /></span>
        <strong>{remaining(account)}</strong>
      </button>}
      {!account?.quota && account?.quota_error && <button type="button" className="gateway-quota" onClick={manage}>

        {m2t("failedToRetrieveTheWeeklyQuota")}
      </button>}
      <div className="gateway-foot">
        <span>{m2t("lastCheckup")}</span>
        {gateway.last_checked_at
          ? <time dateTime={gateway.last_checked_at} title={stampLabel(gateway.last_checked_at)}>{timeLabel(gateway.last_checked_at)}</time>
          : <span>{m2t("notYetChecked")}</span>}
      </div>
    </section>
  );
}

function channelMode(channel: ImChannel, status: ChannelStatus | undefined) {
  const { protocol } = imPlatforms[channel];
  if (channel !== "qq" || !status?.enabled) return protocol;
  const mode = typeof status.extra.mode === "string" ? status.extra.mode : status.detail;
  // Allowlist: matches legacy Mandarin mode strings from the backend.
  return /reverse|反向/i.test(mode) ? m2t("reverseWebSocket2", { 0: protocol })
    : /forward|正向/i.test(mode) ? m2t("forwardWebSocket2", { 0: protocol }) : protocol;
}

function readableDetail(detail: string) {
  return detail.replace(/^disabled$/i, "").replace(/^reverse ws listening on\b/i, m2t("monitoring"))
    .replace(/^forward ws connected to\b/i, m2t("connectedTo"));
}

function ChannelCard({ channel, status, action }: { channel: ImChannel; status?: ChannelStatus; action?: ReactNode }) {
  const { icon: Icon, label } = imPlatforms[channel];
  const state = channelState(status);
  const detail = status && readableDetail(status.detail);
  return (
    <section className="channel-panel panel">
      <div className="channel-line">
        <span className="icon-tile"><Icon size={19} aria-hidden="true" /></span>
        <div className="channel-identity"><h3>{label}</h3><span>{channelMode(channel, status)}</span></div>
        <Badge tone={state.tone}>{state.id === "waiting" ? m2t("notConnected") : state.label}</Badge>
      </div>
      {detail && <p className="channel-detail">{detail}</p>}
      {action && <div className="channel-actions">{action}</div>}
    </section>
  );
}

function TelegramCommandSync({ status, api, notify }: { status?: ChannelStatus; api: ConsoleApi; notify: Notify }) {
  const [syncing, setSyncing] = useState(false);
  const disabled = syncing || !status?.enabled || !status.connected;

  async function sync() {
    if (disabled) return;
    setSyncing(true);
    try {
      const result = await api.syncTelegramCommands();
      const synced = result.ok && result.synced;
      const scopes = result.scopes?.length ? m2t("synchronizationRange") + result.scopes.join(", ") : "";
      notify({
        title: synced ? m2t("telegramCommandsHaveBeenSynced") : m2t("synchronizationCommandFailed"),
        description: [result.detail || (synced ? "" : m2t("pleaseTryAgainLater")), scopes].filter(Boolean).join("，"),
        status: synced ? "success" : "error",
      });
    } catch (error) {
      notify({ title: m2t("synchronizationCommandFailed"), description: errorText(error), status: "error" });
    } finally {
      setSyncing(false);
    }
  }

  return (
    <Button variant="outline" size="sm" className="action-button"
      disabled={disabled} aria-busy={syncing} onClick={() => void sync()}>
      <RefreshCw size={15} className={syncing ? "motion-safe:animate-spin" : ""} aria-hidden="true" />{m2t("synchronizationCommands")}
    </Button>
  );
}

function DataRow({ name, children }: { name: string; children: ReactNode }) {
  return <div className="data-row"><dt>{name}</dt><dd>{children}</dd></div>;
}

const voiceMode = { auto: m2t("followTheVoicePrompt"), on: m2t("alwaysSendVoiceMessages"), off: m2t("sendTextOnly") };
type SettingsPage = "push" | "proxy" | "settings" | "cookie" | "stats";
type GoToSettings = (page: SettingsPage) => void;

function SettingsLink({ page, go, children }: { page: SettingsPage; go: GoToSettings; children: ReactNode }) {
  return <ButtonLink href={`/${page}`} variant={page === "settings" ? "outline" : "ghost"} size="sm" className="action-button settings-overview-link"
    onClick={(event) => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      go(page);
    }}>
    {children}
  </ButtonLink>;
}

function ImOverview({ channels, api, notify, go }: { channels: ChannelStatuses; api: ConsoleApi; notify: Notify; go: GoToSettings }) {
  const cards = imChannels.filter((channel) => channel === "telegram" || channels.get(channel)?.enabled);
  const disabled = imChannels.filter((channel) => !cards.includes(channel) && channels.has(channel));
  const unreported = imChannels.filter((channel) => !cards.includes(channel) && !channels.has(channel));
  const priority = (channel: ImChannel) => channels.get(channel)?.connected ? 0 : channels.get(channel)?.enabled ? 1 : 2;

  return <section className="overview-channels" aria-labelledby="overview-channels-title">
    <header className="overview-channels-header">
      <div className="section-heading"><Waypoints size={19} aria-hidden="true" /><h2 id="overview-channels-title">{m2t("imIntegrationChannels")}</h2></div>
      <SettingsLink page="settings" go={go}><SlidersHorizontal size={15} aria-hidden="true" />{m2t("managementChannels")}</SettingsLink>
    </header>
    <div className="overview-channel-grid">
      {cards.sort((a, b) => priority(a) - priority(b)).map((channel) => <ChannelCard key={channel} channel={channel}
        status={channels.get(channel)} action={channel === "telegram" && <TelegramCommandSync status={channels.get(channel)} api={api} notify={notify} />} />)}
    </div>
    {([[m2t("disabled"), disabled], [m2t("notReported"), unreported]] as const).map(([label, items]) => !!items.length && (
      <div className="overview-channel-summary" key={label} aria-label={label}>
        <span>{label}</span>
        <ul>{items.map((channel) => <li key={channel} title={imPlatforms[channel].label}>{imPlatforms[channel].tag}</li>)}</ul>
      </div>
    ))}
  </section>;
}

function Capabilities({ status, go }: { status: Status; go: GoToSettings }) {
  const { media, proxy } = status;
  const proxyEnabled = proxy?.enabled ?? status.proxy_configured;
  return (
    <div className="overview-lower">
      <section className="panel data-panel" aria-labelledby="multimodal-title">
        <div className="section-heading"><AudioLines size={19} /><h2 id="multimodal-title">{m2t("multimodal")}</h2></div>
        <dl>
          <DataRow name={m2t("speechRecognition")}>
            {media.stt_model && <span className="technical">{media.stt_model}</span>}
            <Badge tone={media.stt_configured ? "success" : "neutral"}>{media.stt_configured ? m2t("ready2") : m2t("notConfigured")}</Badge>
          </DataRow>
          <DataRow name={m2t("speechSynthesis")}>
            <Badge>{ttsProviderLabels[media.tts_provider ?? "edge"]}</Badge>
            <span className="technical">{media.tts_voice || "—"}</span>
            <span className="data-subtle">{voiceMode[media.tts_default_mode] ?? media.tts_default_mode}</span>
            {media.tts_configured === false && <Badge tone="warning">{m2t("notConfigured")}</Badge>}
          </DataRow>
          <DataRow name="FFmpeg"><Badge tone={media.ffmpeg_available ? "success" : "neutral"}>
            {media.ffmpeg_available ? m2t("available") : m2t("notReady")}
          </Badge></DataRow>
        </dl>
      </section>
      <section className="panel data-panel" aria-labelledby="push-title">
        <div className="section-heading"><Waypoints size={19} /><h2 id="push-title">{m2t("routingAndPushNotifications")}</h2></div>
        <dl>
          <DataRow name={m2t("proactivePushTargets")}>
            <span>{status.push_targets.map(channelLabel).join(", ") || m2t("notConfigured")}</span>
            <SettingsLink page="push" go={go}>{m2t("configurationPush")}</SettingsLink>
          </DataRow>
          <DataRow name={m2t("networkProxy")}>
            {proxy?.default_proxy_masked && <span className="technical data-subtle proxy-overview-address">{proxy.default_proxy_masked}</span>}
            <Badge tone={proxy?.proxy_only ? "warning" : proxyEnabled ? "success" : "neutral"}>
              {proxy?.proxy_only ? m2t("availableOnlyThroughDistributors") : proxyEnabled ? m2t("enabled") : m2t("directConnection")}
            </Badge>
            <SettingsLink page="proxy" go={go}>{m2t("configureAProxy")}</SettingsLink>
          </DataRow>
          <DataRow name={m2t("sessionBinding")}><span className="technical">{status.active_bindings_count}</span></DataRow>
        </dl>
      </section>
    </div>
  );
}

function HeroBanner({ data, account, onAccounts }: {
  data: Status; account?: MuseAccount; onAccounts: () => void;
}) {
  const [heroId, setHeroId] = useState<HeroThemeId>(() => {
    const attr = document.documentElement.dataset.hero;
    if (attr === "pagi" || attr === "siang" || attr === "sore" || attr === "senja" || attr === "malam") return attr;
    return heroByHour(new Date().getHours());
  });

  useEffect(() => {
    const sync = () => {
      const attr = document.documentElement.dataset.hero;
      if (attr === "pagi" || attr === "siang" || attr === "sore" || attr === "senja" || attr === "malam") {
        setHeroId(attr);
      }
    };
    const obs = new MutationObserver(sync);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-hero"] });
    return () => obs.disconnect();
  }, []);

  const hero = getHeroMeta(heroId);
  const pending = data.pending_approvals_count ?? 0;
  const connectedChannels = data.channels.filter((c) => c.connected).length;
  const radarLabel = !data.gateway.connected
    ? "Tidur"
    : pending > 0
      ? "Menunggu persetujuan"
      : data.gateway.authenticated
        ? "Siap & aktif"
        : "Perlu verifikasi";

  return (
    <section className="hero-banner" aria-label="Ringkasan hero">
      <div className="hero-banner-copy">
        <span className="hero-eyebrow"><Sparkles size={13} aria-hidden="true" />Tema {hero.label}</span>
        <h2>{hero.greeting}{data.gateway.identity ? `, ${data.gateway.identity}` : ""}</h2>
        <p>{radarLabel} · {connectedChannels} kanal aktif · {pending} izin menunggu</p>
      </div>
      <div className="hero-banner-stats">
        <button type="button" className="hero-stat" onClick={onAccounts}>
          <span>Sisa kuota</span>
          <strong>{account?.quota ? remaining(account) : "Belum terbaca"}</strong>
        </button>
        <div className="hero-stat">
          <span>Auto-approve</span>
          <strong>
            <Zap size={14} aria-hidden="true" />
            {data.yolo_mode ? "YOLO Aktif" : "Aturan Aktif"}
          </strong>
        </div>
      </div>
    </section>
  );
}

export function OverviewPage({ status, api, notify, go, accounts }: {
  status: Resource<Status>; api: ConsoleApi; notify: Notify; go: GoToSettings; accounts: Accounts;
}) {
  const account = accounts.current;
  const [triggering, setTriggering] = useState<"proactive" | "approval" | null>(null);
  const data = status.data;
  const channels = new Map(data?.channels.map((channel) => [channel.channel, channel]));
  // Status lists registered adapters; settings also report platforms with no adapter running.
  const missing = data ? imChannels.filter((channel) => !channels.has(channel)) : [];
  const settings = useResource(api.getSettings, missing.length > 0);
  const refreshing = status.loading || settings.loading || accounts.refreshing.has(api.accountId);
  for (const channel of missing) {
    const configured = settings.data?.channels[channel];
    if (configured) channels.set(channel, { channel, enabled: configured.enabled, connected: false, detail: "", extra: {} });
  }

  function refresh() {
    void status.refresh();
    if (account?.cookie_present) void accounts.quota(account.id);
    if (missing.length) void settings.refresh();
  }

  async function trigger(kind: "proactive" | "approval") {
    if (triggering) return;
    setTriggering(kind);
    try {
      await api.mock(kind);
      notify({ title: kind === "proactive" ? m2t("simulatedActivePushHasBeenTriggered") : m2t("simulatedManualApprovalHasBeenTriggered"), status: "success" });
    } catch (error) {
      notify({ title: m2t("triggerFailed"), description: errorText(error), status: "error" });
    } finally {
      setTriggering(null);
    }
  }

  return (
    <div className="page overview-page">
      <PageHeading title={m2t("home")}>
        {status.updatedAt && <span className="refreshed" title={stampLabel(status.updatedAt)}>

          {m2t("updatedOn2")} <time dateTime={new Date(status.updatedAt).toISOString()}>{timeLabel(status.updatedAt)}</time>
        </span>}
        <Button variant="outline" size="sm" className="action-button" onClick={refresh} disabled={refreshing}>
          <RefreshCw size={15} className={refreshing ? "motion-safe:animate-spin" : ""} />{m2t("refresh")}
        </Button>
      </PageHeading>
      {!!status.error && <Trouble retry={() => void status.refresh()}>{errorText(status.error, m2t("failedToReadTheGatewayStatus"))}</Trouble>}
      {!data && status.loading && <Busy>{m2t("readingGatewayStatus")}</Busy>}
      {data && <>
        <HeroBanner data={data} account={account} onAccounts={() => go("cookie")} />
        <Gateway gateway={data.gateway} channels={channels} account={account} manage={() => go("cookie")} />
        <Stats7DayPanel api={api} onOpenStats={() => go("stats")} />
        <MonitorGridPanel accounts={accounts} activeId={api.accountId} onOpenAccounts={() => go("cookie")} />
        <ImOverview channels={channels} api={api} notify={notify} go={go} />
        <Capabilities status={data} go={go} />
        <ContentStockPanel api={api} notify={notify} />
        <EncryptedBackupPanel api={api} notify={notify} />
        {data.mock_mode && (
          <section className="mock-tools" aria-labelledby="mock-title">
            <div className="mock-title"><FlaskConical size={18} /><h2 id="mock-title">{m2t("mockDebuggingTool")}</h2></div>
            <div className="mock-actions">
              <Button variant="outline" size="sm" className="action-button"
                disabled={triggering !== null} onClick={() => void trigger("proactive")}>
                <RadioTower size={15} />{triggering === "proactive" ? m2t("triggering") : m2t("triggerSimulatedActivePush")}
              </Button>
              <Button variant="outline" size="sm" className="action-button"
                disabled={triggering !== null} onClick={() => void trigger("approval")}>
                <ShieldCheck size={15} />{triggering === "approval" ? m2t("triggering") : m2t("triggerASimulatedManualApproval")}
              </Button>
            </div>
          </section>
        )}
      </>}
    </div>
  );
}
