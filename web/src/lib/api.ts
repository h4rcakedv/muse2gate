import type {
  AboutInfo, AcpCleanupResponse, AcpStatusResponse, ActivityEvent, ActivityPage, ApprovalRequest, BackupInfo, BackupRestoreResult, ChatSendResponse, CompatCleanupResponse, CompatStatus,
  AccountRouting, GatewayStatus, GroupChat, GroupDeliveryRecord, GroupMember, GroupMessage, GroupOutputBinding, GroupOutputCandidate,
  Health, ImChannel, InfoOverview, InboundTriggerMode, LoginOptions, LoginProgress, LoginScreenGrant, MemberAccentColor,
  MuseAccount, MuseActivityInfo, RoutingChange, MuseConnectorInfo, MuseFileInfo, MuseGoalInfo, MuseMailInfo, MuseMessage,
  MuseSearchHit, MuseSession, MuseTaskInfo, OrchestrationMode, OutputSyncMode, ProactivePushConfig, ProxyConfigView, ProxyTestResponse, ProxyUpdateRequest,
  PushConfigResponse, PushPollNowResponse, PushSendRequest, PushSendResponse, ReplyStrategy, SessionId, SettingsUpdateResponse,
  SettingsView, Status, TelegramSyncCommandsResponse, TTSTestResponse, UpdateChannel, UpdateCheckResult, UpdateJobStatus,
} from "./contracts";
import { genericErrorMessage, languageHeaders, m2t, withLanguageQuery } from "./language";


export const TOKEN_KEY = "muse_connect_admin_token";
export const ACCOUNT_KEY = "muse_connect_profile";
export const LOG_LIMIT = 1000;
export const PRIMARY_ACCOUNT = "default";
export type AccountAction = "verify" | "quota" | "login" | "rename" | "remove" | "yolo";
export type AccountResponse = { id: string; accounts: MuseAccount[] };
export type ChatAction = "rename" | "pin" | "unpin" | "archive" | "unarchive";

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

export function errorText(error: unknown, fallback = m2t("theRequestFailedPleaseTryAgain")) {
  return error instanceof ApiError ? error.message : fallback;
}

async function request<T>(url: string, token: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  for (const [name, value] of Object.entries(languageHeaders())) headers.set(name, value);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(url, { ...options, headers, cache: "no-store" });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, m2t("errorNetwork"));
  }
  const payload: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload ? payload.detail : null;
    // Legacy Mandarin details are replaced with a localized generic message;
    // Indonesian/English details from the backend pass through.
    throw new ApiError(
      response.status,
      genericErrorMessage(response.status, typeof detail === "string" ? detail : null),
    );
  }
  if (payload === undefined) {
    if (response.status === 204) return undefined as T;
    throw new ApiError(response.status, m2t("errorInvalidResponse"));
  }
  return payload as T;
}

function json(method: "POST" | "PUT" | "PATCH", body: object, signal?: AbortSignal): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal };
}

type UpdateJobEnvelope = UpdateJobStatus | {
  ok?: boolean;
  job?: UpdateJobStatus;
  status?: UpdateJobStatus;
};

function readUpdateJob(result: UpdateJobEnvelope) {
  if ("state" in result) return result;
  return result.job ?? result.status;
}

export type GroupCreateRequest = {
  name: string;
  description?: string;
  orchestration_mode?: OrchestrationMode;
  reply_strategy?: ReplyStrategy;
};

export type GroupUpdateRequest = {
  name?: string;
  description?: string;
  orchestration_mode?: OrchestrationMode;
  reply_strategy?: ReplyStrategy;
  max_auto_rounds?: number;
  moderator_member_id?: string | null;
  archived?: boolean;
};

export type GroupMemberRequest = {
  account_id?: string;
  display_name?: string;
  role_prompt?: string;
  accent_color?: MemberAccentColor;
  auto_reply?: boolean;
  enabled?: boolean;
  sort_order?: number;
};

export type GroupOutputRequest = {
  channel: ImChannel;
  scope: "group" | "private";
  chat_id: string;
  thread_id?: string | null;
  label?: string;
  enabled?: boolean;
  sync_mode?: OutputSyncMode;
  include_user_messages?: boolean;
  include_attachments?: boolean;
  inbound_enabled?: boolean;
  inbound_trigger?: InboundTriggerMode;
  inbound_prefix?: string;
};

export const health = (signal?: AbortSignal) => request<Health>("/healthz", "", { signal });
export const verify = (token: string, signal?: AbortSignal) =>
  request<{ ok: boolean; auth_required: boolean }>("/api/auth/verify", "", json("POST", { token }, signal));

function withToken(url: URL, token: string) {
  if (token) url.searchParams.set("token", token);
  return url.pathname + url.search;
}

export function backupDownloadPath(backupId: string, ticket?: string) {
  const path = `/api/system/backups/${encodeURIComponent(backupId)}/download`;
  return ticket ? `${path}?ticket=${encodeURIComponent(ticket)}` : path;
}

export function createApi(token: string, accountId = PRIMARY_ACCOUNT) {
  function scoped<T>(path: string, options: RequestInit) {
    const headers = new Headers(options.headers);
    if (accountId !== PRIMARY_ACCOUNT) headers.set("X-Muse-Account", accountId);
    return request<T>(path, token, { ...options, headers });
  }
  const get = <T>(path: string, signal?: AbortSignal) => scoped<T>(path, { signal });
  const post = <T>(path: string, body: object) => scoped<T>(path, json("POST", body));
  const put = <T>(path: string, body: object) => scoped<T>(path, json("PUT", body));
  const patch = <T>(path: string, body: object) => scoped<T>(path, json("PATCH", body));
  const remove = <T>(path: string) => scoped<T>(path, { method: "DELETE" });
  function browserLogin<T>(action: string, ticket: string, body: object = {}) {
    return scoped<T>(`/api/browser-login/${action}`, {
      ...json("POST", body), keepalive: action === "cancel",
      headers: { "Content-Type": "application/json", "X-Muse-Login": ticket },
    });
  }
  function streamUrl(url: URL) {
    withLanguageQuery(url);
    if (accountId !== PRIMARY_ACCOUNT) url.searchParams.set("account", accountId);
    else url.searchParams.delete("account");
    return withToken(url, token);
  }
  function mediaUrl(path: string | null | undefined) {
    if (!path) return undefined;
    try {
      const url = new URL(path, location.origin);
      // Only forward the administrator token to the local media endpoint.
      if (url.origin !== location.origin || !url.pathname.startsWith("/api/media/")) return undefined;
      if (url.searchParams.has("account")) return withToken(url, token);
      return streamUrl(url);
    } catch {
      return undefined;
    }
  }

  return {
    accountId,
    accounts: async (signal?: AbortSignal) => (await get<{ accounts: MuseAccount[] }>("/api/accounts", signal)).accounts,
    getRouting: (signal: AbortSignal) => get<AccountRouting>("/api/account-routing", signal),
    updateRouting: (body: RoutingChange) => put<AccountRouting>("/api/account-routing", body),
    loginOptions: (signal: AbortSignal) => get<LoginOptions>("/api/browser-login", signal),
    startBrowserLogin: (target: string | null) =>
      post<LoginProgress & { ticket: string }>("/api/browser-login/start", { target, automatic: true }),
    loginScreen: (ticket: string) => browserLogin<LoginScreenGrant>("screen", ticket),
    loginProgress: (ticket: string) => browserLogin<LoginProgress>("status", ticket),
    verifyBrowserLogin: (ticket: string) => browserLogin<LoginProgress>("verify", ticket),
    confirmBrowserLogin: (ticket: string, label: string) =>
      browserLogin<AccountResponse>("confirm", ticket, { label }),
    cancelBrowserLogin: (ticket: string) => browserLogin("cancel", ticket),
    addAccount: (label: string, cookie: string) => post<AccountResponse>("/api/accounts", { label, cookie }),
    accountAction: (id: string, action: AccountAction, body: object = {}) =>
      post<AccountResponse>(`/api/accounts/${encodeURIComponent(id)}/${action}`, body),
    status: (signal?: AbortSignal) => get<Status>("/api/status", signal),
    getSettings: (signal?: AbortSignal) => get<SettingsView>("/api/settings", signal),
    updateSettings: (patch: Record<string, unknown>) => put<SettingsUpdateResponse>("/api/settings", patch),
    resetSettings: (section?: string) => post<SettingsUpdateResponse>("/api/settings/reset", section === undefined ? {} : { section }),
    testTts: (body?: { text?: string; voice?: Record<string, unknown> }) => post<TTSTestResponse>("/api/settings/tts/test", body ?? {}),
    getAbout: (signal?: AbortSignal) => get<AboutInfo>("/api/system/about", signal),
    checkUpdate: (force = false, signal?: AbortSignal, channel?: UpdateChannel) => {
      const query = new URLSearchParams({ force: force ? "true" : "false" });
      if (channel) query.set("channel", channel);
      return get<UpdateCheckResult>(`/api/system/update-check?${query}`, signal);
    },
    getUpdateStatus: async (signal?: AbortSignal) => {
      const result = await get<UpdateJobEnvelope>("/api/system/update/status", signal);
      return readUpdateJob(result);
    },
    applyUpdate: async (body?: { target_version?: string; create_backup?: boolean; channel?: UpdateChannel }) => {
      const result = await post<UpdateJobEnvelope>("/api/system/update/apply", body ?? {});
      return readUpdateJob(result);
    },
    updateEventsUrl: () => streamUrl(new URL("/api/system/update/events", location.origin)),
    listBackups: async (signal?: AbortSignal) => {
      const result = await get<BackupInfo[] | { backups: BackupInfo[] }>("/api/system/backups", signal);
      return Array.isArray(result) ? result : result.backups;
    },
    createBackup: async (note?: string, includeSecrets = true) => {
      const result = await post<BackupInfo | { backup: BackupInfo }>("/api/system/backups", {
        note: note ?? "",
        include_secrets: includeSecrets,
      });
      return "backup_id" in result ? result : result.backup;
    },
    restoreBackup: (backupId: string, createPreSnapshot = true) =>
      post<BackupRestoreResult>(`/api/system/backups/${encodeURIComponent(backupId)}/restore`, {
        create_pre_snapshot: createPreSnapshot,
      }),
    createStreamTicket: (scope: "backup_download" | "stream" = "stream", oneTime = false) =>
      post<{ ticket: string; expires_in: number }>("/api/auth/stream-ticket", {
        scope,
        one_time: oneTime,
      }),
    downloadBackup: async (backupId: string, filename: string) => {
      let ticket = "";
      try {
        const issued = await post<{ ticket: string; expires_in: number }>(
          "/api/auth/stream-ticket",
          { scope: "backup_download", one_time: true },
        );
        ticket = issued.ticket;
      } catch {
        // Older servers or deployments without admin auth can still download directly.
      }
      const path = backupDownloadPath(backupId, ticket || undefined);
      const response = await fetch(path, {
        cache: "no-store",
        headers: { ...languageHeaders(), ...(!ticket && token ? { Authorization: `Bearer ${token}` } : {}) },
      });
      if (!response.ok) throw new ApiError(response.status, m2t("downloadFailedHTTP", { 0: response.status }));
      const blobUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
    },
    deleteBackup: (backupId: string) => remove<{ ok: boolean }>(`/api/system/backups/${encodeURIComponent(backupId)}`),
    groups: async (includeArchived = false, signal?: AbortSignal) => {
      const result = await get<GroupChat[] | { groups: GroupChat[] }>(
        `/api/groups?include_archived=${includeArchived ? "true" : "false"}`, signal);
      return Array.isArray(result) ? result : result.groups;
    },
    createGroup: async (body: GroupCreateRequest) => {
      const result = await post<GroupChat | { group: GroupChat }>("/api/groups", body);
      return "group_id" in result ? result : result.group;
    },
    getGroup: async (groupId: string, signal?: AbortSignal) => {
      const result = await get<GroupChat | { group: GroupChat }>(`/api/groups/${encodeURIComponent(groupId)}`, signal);
      return "group_id" in result ? result : result.group;
    },
    updateGroup: async (groupId: string, body: GroupUpdateRequest) => {
      const result = await patch<GroupChat | { group: GroupChat }>(`/api/groups/${encodeURIComponent(groupId)}`, body);
      return "group_id" in result ? result : result.group;
    },
    deleteGroup: (groupId: string) => remove<{ ok: boolean }>(`/api/groups/${encodeURIComponent(groupId)}`),
    addGroupMember: async (groupId: string, body: GroupMemberRequest) => {
      const result = await post<GroupMember | { member: GroupMember; group: GroupChat }>(
        `/api/groups/${encodeURIComponent(groupId)}/members`, body);
      return "member_id" in result ? result : result.member;
    },
    updateGroupMember: async (groupId: string, memberId: string, body: GroupMemberRequest) => {
      const result = await patch<GroupMember | { member: GroupMember; group: GroupChat }>(
        `/api/groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(memberId)}`, body);
      return "member_id" in result ? result : result.member;
    },
    removeGroupMember: (groupId: string, memberId: string) =>
      remove<{ ok: boolean }>(`/api/groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(memberId)}`),
    groupMessages: (groupId: string, signal?: AbortSignal, { beforeId, limit = 40 }: {
      beforeId?: number; limit?: number;
    } = {}) => {
      const query = new URLSearchParams({ limit: String(limit) });
      if (beforeId !== undefined) query.set("before_id", String(beforeId));
      return get<{ messages: GroupMessage[]; has_more: boolean }>(
        `/api/groups/${encodeURIComponent(groupId)}/messages?${query}`, signal);
    },
    sendGroupMessage: (groupId: string, text: string, mentionedMemberIds: string[], files: File[]) => {
      type SendResult = { message: GroupMessage; round_id: string; triggered_member_ids: string[] };
      if (!files.length) {
        return post<SendResult>(`/api/groups/${encodeURIComponent(groupId)}/messages`, {
          text, mentioned_member_ids: mentionedMemberIds,
        });
      }
      const body = new FormData();
      body.set("text", text);
      body.set("mentioned_member_ids", JSON.stringify(mentionedMemberIds));
      for (const file of files) body.append("files", file);
      return scoped<SendResult>(
        `/api/groups/${encodeURIComponent(groupId)}/messages`, { method: "POST", body });
    },
    stopGroupRound: (groupId: string) =>
      post<{ ok: boolean; stopped?: boolean }>(`/api/groups/${encodeURIComponent(groupId)}/stop`, {}),
    groupOutputCandidates: async (groupId: string, signal?: AbortSignal) => {
      const result = await get<GroupOutputCandidate[] | { candidates: GroupOutputCandidate[] }>(
        `/api/groups/${encodeURIComponent(groupId)}/outputs/candidates`, signal);
      return Array.isArray(result) ? result : result.candidates;
    },
    addGroupOutput: async (groupId: string, body: GroupOutputRequest) => {
      const result = await post<GroupOutputBinding | { output: GroupOutputBinding; group: GroupChat }>(
        `/api/groups/${encodeURIComponent(groupId)}/outputs`, body);
      return "binding_id" in result ? result : result.output;
    },
    updateGroupOutput: async (groupId: string, bindingId: string, body: Partial<GroupOutputRequest>) => {
      const result = await patch<GroupOutputBinding | { output: GroupOutputBinding; group: GroupChat }>(
        `/api/groups/${encodeURIComponent(groupId)}/outputs/${encodeURIComponent(bindingId)}`, body);
      return "binding_id" in result ? result : result.output;
    },
    removeGroupOutput: (groupId: string, bindingId: string) =>
      remove<{ ok: boolean }>(`/api/groups/${encodeURIComponent(groupId)}/outputs/${encodeURIComponent(bindingId)}`),
    testGroupOutput: (groupId: string, bindingId: string) =>
      post<{ ok: boolean; error?: string | null }>(
        `/api/groups/${encodeURIComponent(groupId)}/outputs/${encodeURIComponent(bindingId)}/test`, {}),
    deliverGroupMessage: (groupId: string, messageId: number, bindingIds?: string[]) =>
      post<{ deliveries?: GroupDeliveryRecord[] }>(
        `/api/groups/${encodeURIComponent(groupId)}/messages/${messageId}/deliver`,
        bindingIds?.length ? { binding_ids: bindingIds } : {}),
    groupEventsUrl: (groupId: string) =>
      streamUrl(new URL(`/api/groups/${encodeURIComponent(groupId)}/events`, location.origin)),
    getAcpStatus: (signal?: AbortSignal) => get<AcpStatusResponse>("/api/acp/status", signal),
    deleteAcpSession: (sessionId: string) => request<{ ok: boolean; session_id: string }>(
      `/api/acp/sessions/${encodeURIComponent(sessionId)}`, token, { method: "DELETE" }),
    cleanupAcpThreads: (all?: boolean) => post<AcpCleanupResponse>("/api/acp/cleanup", { all: Boolean(all) }),
    compatStatus: (signal?: AbortSignal, paging?: { page?: number; pageSize?: number }) => {
      const query = new URLSearchParams();
      if (paging?.page !== undefined) query.set("page", String(paging.page));
      if (paging?.pageSize !== undefined) query.set("page_size", String(paging.pageSize));
      const suffix = query.toString() ? `?${query}` : "";
      return get<CompatStatus>(`/api/compat/status${suffix}`, signal);
    },
    deleteCompatSession: (key: string) => scoped<{ ok: boolean; removed: boolean; conversation_key: string }>(
      `/api/compat/sessions/${encodeURIComponent(key)}`, { method: "DELETE" }),
    cleanupCompat: (all: boolean) => post<CompatCleanupResponse>("/api/compat/cleanup", { all }),
    syncTelegramCommands: () => request<TelegramSyncCommandsResponse>(
      "/api/channels/telegram/sync-commands", token, { method: "POST" }),
    getPushConfig: (signal?: AbortSignal) => get<PushConfigResponse>("/api/push/config", signal),
    updatePushConfig: (patch: Partial<ProactivePushConfig>) => put<PushConfigResponse>("/api/push/config", patch),
    sendPushMessage: (body: PushSendRequest) => post<PushSendResponse>("/api/push/send", body),
    pollPushNow: () => request<PushPollNowResponse>("/api/push/poll-now", token, { method: "POST" }),
    updateCookie: (cookie: string, expected_vm: string) =>
      post<{ ok: boolean; gateway: GatewayStatus }>("/api/cookie", { cookie, expected_vm }),
    proxy: (signal?: AbortSignal) => get<ProxyConfigView>("/api/proxy", signal),
    updateProxy: (body: ProxyUpdateRequest) => put<{ ok: boolean; proxy: ProxyConfigView }>("/api/proxy", body),
    resetProxy: () => post<{ ok: boolean; proxy: ProxyConfigView }>("/api/proxy/reset", {}),
    testProxy: (candidate?: ProxyUpdateRequest) => post<ProxyTestResponse>("/api/proxy/test", candidate ?? {}),
    chats: async (signal?: AbortSignal) => (await get<{ sessions: MuseSession[] }>("/api/chats?include_archived=true", signal)).sessions,
    updateChat: async (session_id: string, action: ChatAction, title?: string) =>
      (await post<{ sessions: MuseSession[] }>("/api/chats/action", { session_id, action, title })).sessions,
    createChat: (title: string) => post<{ session: MuseSession }>("/api/chats", { title }),
    messages: async (session_id: SessionId, signal?: AbortSignal, { beforeSeq, limit = 50 }: {
      beforeSeq?: number; limit?: number;
    } = {}) => {
      const query = new URLSearchParams({ limit: String(limit) });
      if (session_id !== null) query.set("session_id", session_id);
      if (beforeSeq !== undefined) query.set("before_seq", String(beforeSeq));
      return (await get<{ session_id: SessionId; messages: MuseMessage[] }>(`/api/chats/messages?${query}`, signal)).messages;
    },
    send: (text: string, session_id: SessionId, files: File[]) => {
      if (!files.length) return post<ChatSendResponse>("/api/chat/send", { text, session_id });
      const body = new FormData();
      body.set("text", text);
      body.set("session_id", session_id ?? "");
      for (const file of files) body.append("files", file);
      return scoped<ChatSendResponse>("/api/chat/send", { method: "POST", body });
    },
    approvals: async (signal?: AbortSignal) => (await get<{ approvals: ApprovalRequest[] }>("/api/approvals", signal)).approvals,
    decide: (id: string, decision: string) =>
      post<{ approval: ApprovalRequest }>(`/api/approvals/${encodeURIComponent(id)}/decide`, { decision }),
    activities: async (signal?: AbortSignal, limit = 30) =>
      (await get<{ activities: ActivityEvent[] }>(`/api/activities?limit=${limit}`, signal)).activities,
    activitiesPage: (
      params: {
        page: number;
        pageSize: number;
        kind?: string;
        level?: string;
        channel?: string;
        q?: string;
        sinceHours?: number;
      },
      signal?: AbortSignal,
    ) => {
      const query = new URLSearchParams({
        page: String(params.page),
        page_size: String(params.pageSize),
      });
      if (params.kind && params.kind !== "all") query.set("kind", params.kind);
      if (params.level && params.level !== "all") query.set("level", params.level);
      if (params.channel && params.channel !== "all") query.set("channel", params.channel);
      if (params.q?.trim()) query.set("q", params.q.trim());
      if (params.sinceHours) query.set("since_hours", String(params.sinceHours));
      return get<ActivityPage>(`/api/activities?${query}`, signal);
    },
    exportLogs: async (ids: number[], signal: AbortSignal) => {
      const report = await scoped<{ count: number; exported_at: string }>(
        "/api/activities/export", json("POST", { ids }, signal),
      );
      if (signal.aborted) return;
      const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `muse2gate-${new Date(report.exported_at).toISOString().slice(0, 19).replace(/[-:]/g, "")}Z.json`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    },
    exportFilteredLogs: async (
      params: { kind?: string; level?: string; channel?: string; q?: string; sinceHours?: number },
      signal: AbortSignal,
    ) => {
      const query = new URLSearchParams();
      if (params.kind && params.kind !== "all") query.set("kind", params.kind);
      if (params.level && params.level !== "all") query.set("level", params.level);
      if (params.channel && params.channel !== "all") query.set("channel", params.channel);
      if (params.q?.trim()) query.set("q", params.q.trim());
      if (params.sinceHours) query.set("since_hours", String(params.sinceHours));
      const suffix = query.toString() ? `?${query}` : "";
      const report = await get<{ count: number; exported_at: string }>(`/api/activities/export${suffix}`, signal);
      if (signal.aborted) return 0;
      const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `muse2gate-${new Date(report.exported_at).toISOString().slice(0, 19).replace(/[-:]/g, "")}Z.json`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      return report.count;
    },
    infoOverview: (signal?: AbortSignal) => get<InfoOverview>("/api/info/overview", signal),
    infoTasks: (signal?: AbortSignal) =>
      get<{ tasks: MuseTaskInfo[] }>("/api/info/tasks", signal).then((r) => r.tasks),
    infoGoals: (signal?: AbortSignal) =>
      get<{ goals: MuseGoalInfo[] }>("/api/info/goals", signal).then((r) => r.goals),
    infoMail: (limit = 10, signal?: AbortSignal) => get<MuseMailInfo>(`/api/info/mail?limit=${limit}`, signal),
    infoConnectors: (connectedOnly = true, signal?: AbortSignal) =>
      get<{ connectors: MuseConnectorInfo[] }>(`/api/info/connectors?connected_only=${connectedOnly}`, signal)
        .then((r) => r.connectors),
    infoActivity: (limit = 15, signal?: AbortSignal) =>
      get<{ activities: MuseActivityInfo[] }>(`/api/info/activity?limit=${limit}`, signal).then((r) => r.activities),
    infoFiles: (sessionId: SessionId = null, limit = 20, signal?: AbortSignal) => {
      const query = new URLSearchParams({ limit: String(limit) });
      if (sessionId !== null) query.set("session_id", sessionId);
      return get<{ session_id: SessionId; files: MuseFileInfo[] }>(`/api/info/files?${query}`, signal);
    },
    uploadFiles: (files: File[]) => {
      const body = new FormData();
      for (const file of files) body.append("files", file);
      return scoped<{ files: MuseFileInfo[] }>("/api/info/files/upload", { method: "POST", body });
    },
    infoSearch: (q: string, sessionId: SessionId = null, limit = 15, signal?: AbortSignal) => {
      const query = new URLSearchParams({ q, limit: String(limit) });
      if (sessionId !== null) query.set("session_id", sessionId);
      return get<{ query: string; session_id: SessionId; hits: MuseSearchHit[] }>(`/api/info/search?${query}`, signal);
    },
    eventsUrl: () => streamUrl(new URL("/api/events", location.origin)),
    mediaUrl,
    downloadMedia: async (path: string, filename: string) => {
      const url = mediaUrl(path);
      if (!url) throw new ApiError(0, m2t("theAttachmentURLIsInvalid"));
      const response = await fetch(url, {
        cache: "no-store",
        headers: { ...languageHeaders(), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      });
      if (!response.ok) throw new ApiError(response.status, m2t("downloadFailedHTTP", { 0: response.status }));
      const blobUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
    },
    mock: (kind: "proactive" | "approval") => post<{ ok: boolean }>("/api/mock/trigger", {
      kind,
      title: kind === "approval" ? m2t("simulateAnApprovalRequest") : m2t("simulateProactivePushNotifications"),
      text: kind === "approval" ? m2t("confirmWhetherToAllowMuseTo") : m2t("thisIsASimulatedPushNotification"),
    }),
    testRecentApprovals: (signal?: AbortSignal) =>
      get<{
        results: Array<{
          approval_id: string;
          title: string;
          category: string;
          is_purchase: boolean;
          hosts: string[];
          connector: string | null;
          method: string | null;
          connector_method: string | null;
          decision: "auto_approve" | "manual";
          reason: string;
          original_status: string;
          original_decision: string | null;
        }>;
        rules: {
          yolo_mode: boolean;
          trusted_sites: string;
          trusted_actions: string;
          trusted_chats: string;
        };
      }>("/api/approvals/recent-test", signal),
    statsSummary: (signal?: AbortSignal) =>
      get<{
        days: Array<{
          date: string;
          auto_approved: number;
          manual_held: number;
          purchase_held: number;
          failed: number;
          pushes: number;
        }>;
        totals: {
          auto_approved: number;
          manual_held: number;
          purchase_held: number;
          failed: number;
          pushes: number;
          total_events: number;
        };
      }>("/api/stats/summary", signal),
    getContents: (signal?: AbortSignal) =>
      get<{ items: Array<{ id: string; folder: string; title: string; text: string }> }>("/api/contents", signal),
    saveContents: (items: Array<{ id: string; folder: string; title: string; text: string }>) =>
      put<{ items: Array<{ id: string; folder: string; title: string; text: string }> }>("/api/contents", { items }),
    exportEncryptedBackup: (password: string) =>
      post<{ bundle: Record<string, unknown> }>("/api/backup/export-encrypted", { password }),
    importEncryptedBackup: (password: string, bundle: Record<string, unknown>) =>
      post<{ ok: boolean; restored_contents: number; restored_rules: boolean }>(
        "/api/backup/import-encrypted",
        { password, bundle },
      ),
  };
}

export type ConsoleApi = ReturnType<typeof createApi>;
