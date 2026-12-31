import { imPlatforms, isImChannel } from "./channels";
import type { CompatMode, ImChannel, SettingsView, TtsProvider } from "./contracts";
import { m2t } from "./language";


type SettingsSections = SettingsView["channels"] &
  Pick<SettingsView, "voice" | "muse" | "browser" | "acp" | "media" | "logging" | "update" | "api">;
export type SettingsSection = keyof SettingsSections;
export type SettingValue = string | boolean;
export type SettingsEdits = Partial<Record<SettingsSection, Record<string, SettingValue>>>;
type SettingValues = Record<string, string | boolean | number>;

const BYTES_PER_MB = 1024 * 1024;

export type SettingWhen =
  | "forward"
  | "webhook"
  | { field: string; values: readonly string[] }
  | { field: string; value: boolean };

export type SettingField<Key extends string = string> = {
  key: Key;
  label: string;
  hint?: string;
  wide?: boolean;
  when?: SettingWhen;
} & (
  | { kind: "text"; placeholder?: string; presets?: readonly string[] }
  | { kind: "textarea"; placeholder?: string }
  | { kind: "secret"; multiple?: boolean }
  | { kind: "switch" }
  | { kind: "select"; options: ReadonlyArray<readonly [value: string, label: string]> }
  | { kind: "number"; min: number; max: number; integer?: boolean; unit?: "mb" }
);

export const enabledField = { key: "enabled", label: m2t("enableThisPlatform"), kind: "switch" } as const;
export const accessFields = [
  { key: "admin_users", label: m2t("administratorID"), kind: "text", placeholder: m2t("commaSeparated") },
  { key: "allowed_users", label: m2t("allowedUserIDs"), kind: "text", placeholder: m2t("commaSeparated") },
  { key: "allowed_groups", label: m2t("allowedGroupIDs"), kind: "text", placeholder: m2t("commaSeparated") },
] as const;

export const ttsProviderLabels = {
  edge: "Edge TTS",
  cartesia: "Cartesia",
  openai: m2t("openaiCompatible"),
  elevenlabs: "ElevenLabs",
  custom: m2t("customTTS"),
} satisfies Record<TtsProvider, string>;

export const edgeVoiceOptions = [
  ["zh-CN-XiaoxiaoNeural", m2t("xiaoxiaoFemaleDefault")],
  ["zh-CN-XiaoyiNeural", m2t("xiaoyiFemale")],
  ["zh-CN-YunxiNeural", m2t("yunxiMale")],
  ["zh-CN-YunjianNeural", m2t("yunjianMale")],
  ["zh-CN-YunyangNeural", m2t("yunyangMaleNews")],
  ["zh-CN-YunxiaNeural", m2t("yunxiaMaleTeen")],
  ["zh-CN-liaoning-XiaobeiNeural", m2t("xiaobeiNortheasternDialect")],
  ["zh-CN-shaanxi-XiaoniNeural", m2t("xiaoniShaanxiDialect")],
  ["zh-HK-HiuGaaiNeural", m2t("hiugaaiCantoneseFemale")],
  ["zh-HK-HiuMaanNeural", m2t("hiumaanCantoneseFemale")],
  ["zh-HK-WanLungNeural", m2t("wanlungCantoneseMale")],
  ["zh-TW-HsiaoChenNeural", m2t("hsiaochenTaiwanFemale")],
  ["zh-TW-YunJheNeural", m2t("yunjheTaiwanMale")],
  ["zh-TW-HsiaoYuNeural", m2t("hsiaoyuTaiwanFemale")],
] as const satisfies ReadonlyArray<readonly [string, string]>;

export const ttsRateOptions = [
  ["-50%", m2t("n05")],
  ["-25%", m2t("n075")],
  ["+0%", m2t("n1Default")],
  ["+25%", m2t("n125")],
  ["+50%", m2t("n15")],
  ["+100%", m2t("n2")],
] as const satisfies ReadonlyArray<readonly [string, string]>;

export const compatModeLabels = {
  side: m2t("sideChat"),
  main: m2t("mainChat"),
  ephemeral: m2t("spontaneousConversation"),
} satisfies Record<CompatMode, string>;

const whenFilesEnabled = { field: "files_enabled", value: true } as const;
const whenToolsEnabled = { field: "tools_enabled", value: true } as const;

export const apiSettingsFields = {
  enabled: { key: "enabled", label: m2t("enableTheV1CompatibleInterface"), kind: "switch" },
  keys: {
    key: "keys",
    label: m2t("apiKey"),
    kind: "secret",
    multiple: true,
    wide: true,
    hint: m2t("ifLeftBlankOnlyADMINTOKEN"),
  },
  basics: [
    {
      key: "default_mode",
      label: m2t("defaultSessionMode"),
      kind: "select",
      options: [
        ["side", m2t("recommended", { 0: compatModeLabels.side })],
        ["main", m2t("sharedWithIM", { 0: compatModeLabels.main })],
        ["ephemeral", m2t("deleteAfterUse", { 0: compatModeLabels.ephemeral })],
      ],
    },
    { key: "max_prompt_chars", label: m2t("maximumPromptLengthCharacters"), kind: "number", min: 4000, max: 2000000, integer: true },
  ],
  files: [
    { key: "files_enabled", label: m2t("enableFileUploads"), kind: "switch" },
    { key: "file_max_bytes", label: m2t("maximumFileSizeMB"), kind: "number", min: 1024, max: 33554432, unit: "mb", when: whenFilesEnabled },
    { key: "file_total_bytes", label: m2t("totalSingleKeyCapacityMB"), kind: "number", min: 1024, max: 536870912, unit: "mb", when: whenFilesEnabled },
    { key: "file_ttl_hours", label: m2t("documentRetentionPeriodHours"), kind: "number", min: 1, max: 720, integer: true, when: whenFilesEnabled },
  ],
  tools: [
    { key: "tools_enabled", label: m2t("enableToolCalls"), kind: "switch" },
    { key: "tool_validation", label: m2t("validationToolParameters"), kind: "switch", when: whenToolsEnabled },
    { key: "tool_nudge", label: m2t("toolCallReminder"), kind: "switch", when: whenToolsEnabled },
    { key: "tool_repair_retries", label: m2t("numberOfRetryAttemptsForParameter"), kind: "number", min: 0, max: 3, integer: true, when: whenToolsEnabled },
    { key: "tool_repeat_limit", label: m2t("maximumNumberOfRepeatedCalls0"), kind: "number", min: 0, max: 20, integer: true, when: whenToolsEnabled },
  ],
  sessions: [
    { key: "conversations_enabled", label: m2t("enableConversationIdForSessionPersistence"), kind: "switch" },
    { key: "lock_timeout_sec", label: m2t("sessionLockWaitSeconds"), kind: "number", min: 1, max: 900, integer: true },
    { key: "rate_limit_per_min", label: m2t("speedLimitPerMinute0No"), kind: "number", min: 0, max: 6000, integer: true },
    { key: "max_concurrency", label: m2t("maximumNumberOfConcurrentRequests"), kind: "number", min: 1, max: 64, integer: true },
    { key: "retry_max", label: m2t("numberOfRetriesForUpstreamFailures"), kind: "number", min: 0, max: 5, integer: true },
    { key: "side_idle_hours", label: m2t("cleanupOfIdleBranchesHours0"), kind: "number", min: 0, max: 8760, integer: true },
  ],
} as const;

const ttsProviderOptions = [
  ["edge", m2t("edgeTTSFreeBuiltIn")],
  ["cartesia", "Cartesia (Sonic)"],
  ["openai", m2t("openaiCompatibleKokoroCosyVoiceNewAPI")],
  ["elevenlabs", "ElevenLabs"],
  ["custom", m2t("customHTTPTTS")],
] as const satisfies ReadonlyArray<readonly [TtsProvider, string]>;

const remoteTts = {
  field: "tts_provider",
  values: ttsProviderOptions.filter(([provider]) => provider !== "edge").map(([provider]) => provider),
};
const customTts = { field: "tts_provider", values: ["custom"] } as const;
const ttsFields = [
  { key: "tts_provider", label: m2t("provider"), kind: "select", options: ttsProviderOptions, wide: true },
  { key: "tts_api_base_url", label: m2t("ttsAPIURL"), kind: "text", when: remoteTts, wide: true },
  { key: "tts_api_key", label: "TTS API Key", kind: "secret", when: remoteTts, wide: true },
  { key: "tts_model", label: m2t("synthesisModel"), kind: "text", when: remoteTts },
  { key: "tts_voice", label: m2t("voice"), kind: "text" },
  {
    key: "tts_language",
    label: m2t("artificialLanguages"),
    kind: "text",
    when: { field: "tts_provider", values: ["cartesia", "elevenlabs", "custom"] },
    placeholder: "zh / en / ja",
  },
  {
    key: "tts_cartesia_version",
    label: m2t("cartesiaAPIVersion"),
    kind: "text",
    when: { field: "tts_provider", values: ["cartesia"] },
    placeholder: "2026-08-14",
  },
  {
    key: "tts_default_mode",
    label: m2t("defaultReplyMethod"),
    kind: "select",
    options: [
      ["auto", m2t("followTheVoicePrompt")],
      ["on", m2t("alwaysSendVoiceMessages")],
      ["off", m2t("sendTextOnly")],
    ],
  },
  {
    key: "tts_rate",
    label: m2t("speechRate"),
    kind: "select",
    options: ttsRateOptions,
    when: { field: "tts_provider", values: ["edge", "openai", "custom"] },
  },
  {
    key: "tts_custom_headers",
    label: m2t("customRequestHeadersJSON"),
    kind: "textarea",
    when: customTts,
    placeholder: '{"X-API-Key": "{{api_key}}"}',
  },
  {
    key: "tts_custom_body",
    label: m2t("customRequestBodyTemplateJSON"),
    kind: "textarea",
    when: customTts,
    placeholder: '{"text": "{{text}}", "voice": "{{voice}}", "format": "mp3"}',
    hint: m2t("supports"),
  },
] as const satisfies readonly SettingField<keyof SettingsView["voice"]>[];

type TtsFieldPresentation = {
  label?: string;
  hint?: string;
  placeholder?: string;
  presets?: readonly string[];
  wide?: boolean;
  kind?: "select";
  options?: ReadonlyArray<readonly [string, string]>;
};
const ttsFieldOverrides: Record<TtsProvider, Partial<Record<typeof ttsFields[number]["key"], TtsFieldPresentation>>> = {
  edge: {
    tts_voice: { kind: "select", options: edgeVoiceOptions, wide: true },
  },
  cartesia: {
    tts_api_base_url: { placeholder: m2t("httpsApiCartesiaAiLeaveBlank") },
    tts_api_key: { hint: m2t("ifLeftBlankRevertToThe") },
    tts_model: { placeholder: "sonic-3.6", presets: ["sonic-3.6", "sonic-3.5", "sonic-2"] },
    tts_voice: { label: m2t("voiceID"), placeholder: "db6b0ed5-d5d3-463d-ae85-518a07d3c2b4", wide: true },
  },
  openai: {
    tts_api_base_url: { placeholder: "https://api.openai.com/v1" },
    tts_model: { placeholder: "tts-1", presets: ["tts-1", "tts-1-hd", "gpt-4o-mini-tts"] },
    tts_voice: { presets: ["alloy", "nova", "shimmer", "coral", "sage"] },
  },
  elevenlabs: {
    tts_api_base_url: { placeholder: m2t("httpsApiElevenlabsIoLeaveBlank") },
    tts_model: { placeholder: "eleven_multilingual_v2", presets: ["eleven_multilingual_v2", "eleven_flash_v2_5"] },
    tts_voice: { label: m2t("voiceID") },
  },
  custom: {
    tts_api_base_url: { placeholder: "https://api.fish.audio/v1/tts" },
    tts_model: { placeholder: m2t("optional") },
    tts_voice: { label: m2t("soundReferenceID") },
  },
};

export function ttsFieldsFor(provider: TtsProvider): readonly SettingField[] {
  return ttsFields.map((field) => ({ ...field, ...ttsFieldOverrides[provider][field.key] }) as SettingField);
}

const qqGroupTriggerFields = [
  {
    key: "group_trigger_mode",
    label: m2t("groupMessageTriggerMethods"),
    kind: "select",
    options: [
      ["mention_or_keyword", m2t("triggeredOnlyByOrKeywordsContext")],
      ["all", m2t("allMessagesInTheGroupAre")],
    ],
  },
  {
    key: "group_trigger_keywords",
    label: m2t("groupTriggerKeywords"),
    kind: "text",
    placeholder: m2t("museAssistant"),
    when: { field: "group_trigger_mode", values: ["mention_or_keyword"] },
  },
  {
    key: "group_context_messages",
    label: m2t("numberOfMessagesInGroupChat"),
    kind: "number",
    min: 0,
    max: 50,
    integer: true,
  },
] as const;

export const settingsFields = {
  qq: [
    { key: "mode", label: m2t("connectionMethods"), kind: "select", options: [["reverse", m2t("reverseWebSocket")], ["forward", m2t("forwardWebSocket")]] },
    { key: "forward_ws_url", label: m2t("inboundWebSocketAddress"), kind: "text", when: "forward", placeholder: "ws://127.0.0.1:3001" },
    { key: "access_token", label: "Access Token", kind: "secret" },
    ...qqGroupTriggerFields,
  ],
  qq_bot: [
    { key: "mode", label: m2t("connectionMethods"), kind: "select", options: [["websocket", "WebSocket"], ["webhook", "Webhook"]] },
    { key: "app_id", label: "App ID", kind: "text" },
    { key: "client_secret", label: "Client Secret", kind: "secret" },
    { key: "sandbox", label: m2t("sandboxMode"), kind: "switch" },
    ...qqGroupTriggerFields,
  ],
  telegram: [
    { key: "bot_token", label: "Bot Token", kind: "secret", wide: true },
    { key: "parse_mode", label: m2t("messageFormat"), kind: "select", options: [["HTML", "HTML"], ["PLAIN", m2t("plainTextPLAIN")]] },
    { key: "sync_commands", label: m2t("automaticallySynchronizeTheCommandMenuAt"), kind: "switch" },
    { key: "reactions_enabled", label: m2t("enableMessageReplies"), kind: "switch" },
    {
      key: "reaction_approvals",
      label: m2t("processingApprovalsThroughMessageResponses"),
      kind: "switch",
      when: { field: "reactions_enabled", value: true },
    },
  ],
  feishu: [
    { key: "mode", label: m2t("connectionMethods"), kind: "select", options: [["long_connection", m2t("persistentConnectionsDomainNamesNotRequiring")], ["webhook", "Webhook"]] },
    { key: "domain", label: m2t("platformDomainName"), kind: "select", options: [["feishu", m2t("feishu")], ["lark", "Lark"]] },
    { key: "app_id", label: "App ID", kind: "text" },
    { key: "app_secret", label: "App Secret", kind: "secret" },
    { key: "verification_token", label: "Verification Token", kind: "secret", when: "webhook" },
    { key: "encrypt_key", label: "Encrypt Key", kind: "secret", when: "webhook" },
  ],
  dingtalk: [
    { key: "client_id", label: "Client ID", kind: "text" },
    { key: "client_secret", label: "Client Secret", kind: "secret" },
    { key: "robot_code", label: "Robot Code", kind: "text" },
  ],
  discord: [{ key: "bot_token", label: "Bot Token", kind: "secret", wide: true }],
  wecom: [
    { key: "corp_id", label: m2t("companyCorpID"), kind: "text" },
    { key: "agent_id", label: m2t("applicationAgentId"), kind: "text" },
    { key: "secret", label: m2t("appSecret"), kind: "secret" },
    { key: "token", label: m2t("callbackToken"), kind: "secret" },
    { key: "encoding_aes_key", label: "EncodingAESKey", kind: "secret", wide: true },
  ],
  slack: [
    { key: "bot_token", label: "Bot Token (xoxb-)", kind: "secret" },
    { key: "app_token", label: "App Token (xapp-)", kind: "secret" },
  ],
  matrix: [
    { key: "homeserver", label: m2t("homeserverAddress"), kind: "text", placeholder: "https://matrix.org", wide: true },
    { key: "user_id", label: m2t("robotUserID"), kind: "text", placeholder: "@musebot:matrix.org" },
    { key: "access_token", label: "Access Token", kind: "secret" },
    { key: "auto_join", label: m2t("automaticallyAddWhitelistedRoomInvitations"), kind: "switch" },
  ],
  whatsapp: [
    { key: "phone_number_id", label: "Phone Number ID", kind: "text" },
    { key: "api_version", label: m2t("graphAPIVersion"), kind: "text", placeholder: "v21.0" },
    { key: "access_token", label: "Access Token", kind: "secret" },
    { key: "verify_token", label: "Webhook Verify Token", kind: "secret" },
    { key: "app_secret", label: m2t("appSecretOptionalSignatureVerification"), kind: "secret", wide: true },
  ],
  line: [
    { key: "channel_access_token", label: "Channel Access Token", kind: "secret", wide: true },
    { key: "channel_secret", label: "Channel Secret", kind: "secret", wide: true },
  ],
  voice: [
    { key: "stt_api_base_url", label: m2t("sttAPIURL"), kind: "text", placeholder: "https://api.example.com/v1" },
    { key: "stt_api_key", label: "STT API Key", kind: "secret" },
    { key: "stt_model", label: m2t("recognitionModel"), kind: "text", placeholder: "whisper-1" },
    { key: "stt_language", label: m2t("languageDetection"), kind: "text", placeholder: "id" },
    ...ttsFields,
  ],
  muse: [
    { key: "interject_enabled", label: m2t("allowInterjectionsInReplies"), kind: "switch" },
    { key: "yolo_mode", label: m2t("initialAccountYOLOAutomaticApproval"), kind: "switch" },
    { key: "auto_approve_trusted_sites", label: m2t("autoApproveTrustedSites"), kind: "text", wide: true, placeholder: "github.com, threads.com" },
    { key: "auto_approve_trusted_actions", label: m2t("autoApproveTrustedActions"), kind: "text", wide: true, placeholder: "email, github" },
    { key: "auto_approve_trusted_chats", label: m2t("autoApproveTrustedChats"), kind: "text", wide: true, placeholder: m2t("autoApproveTrustedChatsPlaceholder") },
    { key: "watch_interval_sec", label: m2t("pollingIntervalSeconds"), kind: "number", min: 0.2, max: 60 },
    { key: "reply_timeout_sec", label: m2t("responseTimeoutSeconds"), kind: "number", min: 10, max: 900 },
    { key: "reply_quiet_sec", label: m2t("textSilenceWindowSeconds"), kind: "number", min: 0.2, max: 30 },
    { key: "media_quiet_sec", label: m2t("mediaSilenceWindowSeconds"), kind: "number", min: 1, max: 120 },
  ],
  browser: [
    {
      key: "login_mode",
      label: m2t("loginMethods"),
      kind: "select",
      options: [
        ["auto", m2t("automaticSelection")],
        ["cdp", m2t("builtInHeadlessBrowser")],
        ["embedded", m2t("remoteSeleniumAndVNC")],
        ["chrome", m2t("chromeOnThisDevice")],
        ["edge", m2t("thisDeviceEdge")],
        ["docker", m2t("standaloneContainerDesktop")],
        ["off", m2t("closeTheWebLoginPage")],
      ],
    },
    { key: "allow_remote_http", label: m2t("allowRemoteHTTPLoginsFromThe"), kind: "switch" },
    {
      key: "driver_url",
      label: m2t("remoteWebDriverAddress"),
      kind: "text",
      placeholder: "http://muse-browser:4444",
      when: { field: "login_mode", values: ["auto", "embedded", "docker"] },
    },
    {
      key: "vnc_address",
      label: m2t("vncAddress"),
      kind: "text",
      placeholder: "muse-browser:5900",
      when: { field: "login_mode", values: ["auto", "embedded"] },
    },
    {
      key: "vnc_password",
      label: m2t("vncPassword"),
      kind: "secret",
      when: { field: "login_mode", values: ["auto", "embedded"] },
    },
  ],
  acp: [
    { key: "enabled", label: m2t("enableTheACPProtocolService"), kind: "switch" },
    { key: "allow_outside_cwd", label: m2t("allowAccessToFilesOutsideThe"), kind: "switch" },
    { key: "project_instructions", label: m2t("readTheProjectInstructionsAGENTSMd"), kind: "switch" },
    { key: "persist_sessions", label: m2t("persistingACPSessions"), kind: "switch" },
    {
      key: "default_mode",
      label: m2t("defaultOperatingMode"),
      kind: "select",
      options: [
        ["local_coding", m2t("localCodingLocalCoding")],
        ["cloud_muse", m2t("cloudMuseCloudMuse")],
      ],
    },
    {
      key: "approval_mode",
      label: m2t("approvalPolicies"),
      kind: "select",
      options: [
        ["ask", m2t("stepByStepConfirmationAsk")],
        ["read_only", m2t("readOnlyReadOnly")],
        ["auto", m2t("automaticApprovalAuto")],
      ],
    },
    { key: "compact_threshold_chars", label: m2t("contextualCompressionThresholdCharacters"), kind: "number", min: 20000, max: 2000000, integer: true },
    { key: "warm_pool_size", label: m2t("numberOfWarmUpSessions"), kind: "number", min: 0, max: 10, integer: true },
    { key: "remote_url", label: m2t("remoteBridgeAddress"), kind: "text", placeholder: "https://muse.example.com", wide: true },
    { key: "remote_token", label: m2t("remoteBridgeToken"), kind: "secret", wide: true },
  ],
  media: [
    { key: "retention_hours", label: m2t("mediaCacheRetentionPeriodHours0"), kind: "number", min: 0, max: 8760, integer: true },
    { key: "upload_max_file_bytes", label: m2t("maximumFileSizeForASingle"), kind: "number", min: 1048576, max: 536870912, unit: "mb" },
    { key: "upload_max_files", label: m2t("maximumNumberOfFilesPerUpload"), kind: "number", min: 1, max: 50, integer: true },
  ],
  logging: [
    {
      key: "level",
      label: m2t("logLevel"),
      kind: "select",
      options: [
        ["DEBUG", m2t("debugDetailedTroubleshooting")],
        ["INFO", m2t("infoDefault")],
        ["WARNING", m2t("warningAlertsAndErrorsOnly")],
        ["ERROR", m2t("errorErrorsOnly")],
      ],
    },
    {
      key: "format",
      label: m2t("logOutputFormat"),
      kind: "select",
      options: [
        ["text", m2t("plainTextUTCTimestamp")],
        ["json", m2t("structuredJSON")],
      ],
    },
  ],
  update: [
    { key: "repo", label: m2t("updateAGitHubRepository"), kind: "text", placeholder: "h4rcakedv/muse2gate" },
    { key: "channel", label: m2t("updateChannel"), kind: "select", options: [["stable", m2t("officialVersion")], ["prerelease", m2t("previewVersion")]] },
    { key: "check_interval_hours", label: m2t("automaticCheckIntervalHours0Manual"), kind: "number", min: 0, max: 168, integer: true },
    { key: "backup_keep", label: m2t("numberOfBackupCopiesToRetain"), kind: "number", min: 1, max: 30, integer: true },
    { key: "github_token", label: m2t("githubTokenOptional"), kind: "secret", wide: true },
    {
      key: "webhook_mode",
      label: m2t("onlineUpdateMethods"),
      kind: "select",
      options: [
        ["watchtower", "Watchtower API"],
        ["custom_post", m2t("customWebhook")],
      ],
    },
    { key: "webhook_url", label: m2t("updateTheWebhookURL"), kind: "text", placeholder: "http://watchtower:8080/v1/update" },
    { key: "webhook_secret", label: m2t("webhookKey"), kind: "secret", wide: true },
  ],
  api: [
    apiSettingsFields.enabled,
    apiSettingsFields.keys,
    ...apiSettingsFields.basics,
    ...apiSettingsFields.files,
    ...apiSettingsFields.tools,
    ...apiSettingsFields.sessions,
  ],
} as const satisfies { [S in SettingsSection]: readonly SettingField<keyof SettingsSections[S] & string>[] };

const sectionLabels = {
  voice: m2t("speechAndMultimodalSystems"),
  muse: m2t("museBehavior"),
  browser: m2t("webLogin"),
  acp: m2t("acpAccess"),
  media: m2t("mediaAndStorage"),
  logging: m2t("operationalLog"),
  update: m2t("checkForUpdates"),
  api: m2t("apiCompatibility"),
};

export function isSettingsSection(section: string): section is SettingsSection {
  return isImChannel(section) || Object.hasOwn(sectionLabels, section);
}

export function settingsSectionLabel(section: string) {
  if (isImChannel(section)) return imPlatforms[section].label;
  return Object.hasOwn(sectionLabels, section) ? sectionLabels[section as keyof typeof sectionLabels] : section;
}

const sectionDefaults: Partial<Record<SettingsSection, SettingValues>> = {
  qq: {
    group_trigger_mode: "mention_or_keyword",
    group_trigger_keywords: "",
    group_context_messages: 12,
  },
  qq_bot: {
    group_trigger_mode: "mention_or_keyword",
    group_trigger_keywords: "",
    group_context_messages: 12,
  },
  browser: {
    login_mode: "auto",
    allow_remote_http: false,
    driver_url: "",
    vnc_address: "",
    vnc_password: "",
    has_vnc_password: false,
  },
  acp: {
    remote_url: "",
    remote_token: "",
    has_remote_token: false,
  },
  media: {
    retention_hours: 72,
    upload_max_file_bytes: 52428800,
    upload_max_files: 10,
  },
  logging: {
    level: "INFO",
    format: "text",
  },
  update: {
    repo: "",
    channel: "stable",
    github_token: "",
    check_interval_hours: 6,
    webhook_mode: "watchtower",
    webhook_url: "",
    webhook_secret: "",
    backup_keep: 5,
  },
  api: { tool_repeat_limit: 3, tool_nudge: true },
};

function withDefaults(values: Record<string, unknown>, defaults?: SettingValues): SettingValues {
  const merged: SettingValues = { ...defaults };
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null) merged[key] = value as SettingValues[string];
  }
  return merged;
}

export function readSection(view: SettingsView, section: SettingsSection): SettingValues {
  if (section === "voice" && view.voice.tts_provider === undefined) return { ...view.voice, tts_provider: "edge" };
  const saved = isImChannel(section) ? view.channels[section] : view[section];
  return withDefaults(saved ?? {}, sectionDefaults[section]);
}

export function formatNumberInput(field: Extract<SettingField, { kind: "number" }>, raw: unknown): string {
  if (raw === undefined || raw === null || raw === "") return "";
  const numeric = Number(raw);
  if (!Number.isFinite(numeric)) return String(raw);
  if (field.unit === "mb") {
    const mb = numeric / BYTES_PER_MB;
    return String(Number(mb.toFixed(2)));
  }
  return String(numeric);
}

export function numberFieldBounds(field: Extract<SettingField, { kind: "number" }>) {
  if (field.unit === "mb") {
    return {
      min: Number((field.min / BYTES_PER_MB).toFixed(2)),
      max: Number((field.max / BYTES_PER_MB).toFixed(2)),
      step: field.min >= BYTES_PER_MB ? 1 : 0.1,
    };
  }
  return {
    min: field.min,
    max: field.max,
    step: field.integer ? 1 : ("any" as const),
  };
}

export function isSettingFieldVisible(
  { when }: SettingField,
  saved: SettingValues,
  edits?: Record<string, SettingValue>,
) {
  if (when === undefined) return true;
  if (typeof when === "string") return (edits?.mode ?? saved.mode) === when;
  const value = edits?.[when.field] ?? saved[when.field];
  if ("value" in when) return value === when.value;
  return typeof value === "string" && when.values.includes(value);
}

export function ttsPreviewVoice(view: SettingsView, edits?: SettingsEdits["voice"]): SettingValues {
  const saved = readSection(view, "voice");
  const voice: SettingValues = {};
  for (const field of ttsFields) {
    if (!isSettingFieldVisible(field, saved, edits)) continue;
    // Omitting an untouched secret lets the server use its stored value.
    const value = edits?.[field.key] ?? (field.kind === "secret" ? undefined : saved[field.key]);
    if (value !== undefined) voice[field.key] = value;
  }
  return voice;
}

export interface SettingIssue {
  section: SettingsSection;
  key: string;
  message: string;
}

export interface SettingChange {
  section: SettingsSection;
  field: SettingField;
  before: string;
  after: string;
}

export function settingField(section: SettingsSection, key: string): SettingField | undefined {
  if (isImChannel(section)) {
    if (key === "enabled") return enabledField;
    const access = accessFields.find((field) => field.key === key);
    if (access) return access;
  }
  return settingsFields[section].find((field) => field.key === key);
}

function describeChange(
  section: SettingsSection,
  field: SettingField,
  saved: SettingValues,
  value: SettingValue,
): SettingChange {
  const previous = saved[field.key];
  if (field.kind === "secret") {
    const configured = saved[`has_${field.key}`] === true;
    return {
      section,
      field,
      before: configured ? m2t("configured") : m2t("notConfigured"),
      after: !value ? m2t("clear") : configured ? m2t("replace") : m2t("new"),
    };
  }
  // URLs, account lists and custom request templates can include private data.
  if (field.kind === "textarea" || (field.kind === "text" && (isImChannel(section) || /_(url|address)$/.test(field.key)))) {
    return {
      section,
      field,
      before: previous ? m2t("alreadyFilledOut") : m2t("notFilledIn"),
      after: !value ? m2t("clear2") : previous ? m2t("modified") : m2t("new"),
    };
  }
  if (field.kind === "number" && field.unit === "mb") {
    const beforeMb = formatNumberInput(field, previous);
    const afterMb = String(value).trim();
    return {
      section,
      field,
      before: beforeMb ? `${beforeMb} MB` : m2t("empty"),
      after: afterMb ? `${afterMb} MB` : m2t("empty"),
    };
  }
  function label(v: string | boolean | number) {
    if (field.kind === "switch") return v ? m2t("switchOn") : m2t("switchOff");
    if (field.kind === "select") return field.options.find(([key]) => key === v)?.[1] ?? String(v);
    return v === "" || v == null ? m2t("empty") : String(v);
  }
  return { section, field, before: label(previous), after: label(value) };
}

export function settingsPatch(view: SettingsView, edits: SettingsEdits) {
  const patch: Record<string, unknown> = {};
  const changes: SettingChange[] = [];
  let issue: SettingIssue | undefined;
  const channels: Partial<Record<ImChannel, object>> = {};
  for (const section of Object.keys(edits) as SettingsSection[]) {
    const saved = readSection(view, section);
    const delta: Record<string, string | boolean | number> = {};
    for (const [key, value] of Object.entries(edits[section] ?? {})) {
      const field = settingField(section, key);
      // Keep inactive drafts for switching back, but never submit hidden fields or secret clears.
      if (!field || !isSettingFieldVisible(field, saved, edits[section])) continue;
      if (field.kind === "number") {
        const rawNumber = value === "" ? NaN : Number(value);
        const converted = field.unit === "mb" ? Math.round(rawNumber * BYTES_PER_MB) : rawNumber;
        if (Number.isFinite(converted) && converted === saved[key]) continue;
        changes.push(describeChange(section, field, saved, value));
        if (
          !Number.isFinite(rawNumber) ||
          converted < field.min ||
          converted > field.max ||
          (field.integer && !Number.isInteger(converted))
        ) {
          if (field.unit === "mb") {
            const bounds = numberFieldBounds(field);
            issue ??= { section, key, message: m2t("pleaseEnterAValueBetweenAnd", { 0: bounds.min, 1: bounds.max }) };
          } else {
            issue ??= {
              section,
              key,
              message: m2t("pleaseEnterBetweenAnd", { 0: field.min, 1: field.max, 2: field.integer ? m2t("integer") : m2t("value") }),
            };
          }
          continue;
        }
        delta[key] = converted;
      } else {
        changes.push(describeChange(section, field, saved, value));
        if (section === "voice" && key === "tts_api_key" && value === "") {
          delta.clear_tts_api_key = true;
        } else if (section === "update" && key === "github_token" && value === "") {
          delta.clear_github_token = true;
        } else if (section === "update" && key === "webhook_secret" && value === "") {
          delta.clear_webhook_secret = true;
        } else if (section === "browser" && key === "vnc_password" && value === "") {
          delta.clear_vnc_password = true;
        } else {
          delta[key] = value;
        }
      }
    }
    if (!Object.keys(delta).length) continue;
    if (isImChannel(section)) channels[section] = delta;
    else patch[section] = delta;
  }
  if (Object.keys(channels).length) patch.channels = channels;
  return { patch, changes, issue };
}
