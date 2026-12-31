# Changelog

## [0.13.0] - 2026-12-31 - muse2gate

### Ditambahkan
- Dukungan aturan allowlist metode konektor di `trusted_actions` (contoh: `facebook_cli:comment.add`, `cloudflare_cli:*`).
- Batas minimum `MUSE_WATCH_INTERVAL_SEC` diturunkan dari `0.5s` ke `0.2s` untuk auto-approve lebih responsif.
- Endpoint API baru: `GET /api/approvals/recent-test`, `GET /api/stats/summary`, `GET/PUT /api/contents`, `POST /api/backup/export-encrypted`, dan `POST /api/backup/import-encrypted` (AES-256-GCM + Scrypt).
- Konsol web diperbarui dengan 5 tema hero dinamis sesuai jam (`Pagi`, `Siang`, `Sore`, `Senja`, `Malam`), warna aksen HEX bebas, banner hero Overview, radar status 5 keadaan & urut kuota di halaman Akun, Mode Pantau multi-akun, Statistik 7 hari, Tester Aturan Auto-Approve, Stok Konten berfolder, dan Backup & Restore terenkripsi.

### Diperbaiki
- Deteksi konektor auto-approve sekarang membaca format bersarang asli `pending_approvals` (`payload.connector_payload.host`, `display.display_name`, `display.permission_question.connector`, `scope.resume_kind`) sehingga kartu konektor Facebook/Cloudflare/GitHub/Instagram tidak lagi tertahan sebagai `untrusted`.
- Komentar dokumentasi `.env.example` diperbarui untuk batas polling `0.2s` dan format `connector:method`.

### Added
- Connector method allowlist support in `trusted_actions` (e.g. `facebook_cli:comment.add`, `cloudflare_cli:*`).
- Lowered minimum `MUSE_WATCH_INTERVAL_SEC` from `0.5s` to `0.2s` for faster auto-approval.
- New API endpoints: `GET /api/approvals/recent-test`, `GET /api/stats/summary`, `GET/PUT /api/contents`, `POST /api/backup/export-encrypted`, and `POST /api/backup/import-encrypted` (AES-256-GCM + Scrypt).
- Web console updates: 5 time-of-day hero themes, custom HEX accent color, Overview hero banner, 5-state account status radar with quota sort, multi-account monitor grid, 7-day approval statistics, approval rule tester, foldered prompt stock, and encrypted backup/restore.

### Fixed
- Auto-approve connector detection now reads the normalized `pending_approvals` envelope (`payload.connector_payload.host`, `display.display_name`, `display.permission_question.connector`, `scope.resume_kind`), preventing trusted connector cards from being held as `untrusted`.
- Updated `.env.example` comments for the `0.2s` polling minimum and `connector:method` syntax.

---

## [0.12.2] - 2026-12-22 - muse2gate

### Diperbaiki
- Parser tool call sekarang juga menerima penutup atem:function_calls, dan prosa di jalur compat yang sekadar menyebut penutup alternatif tidak lagi ditulis ulang.

### Fixed
- The tool-call parser now also accepts the atem:function_calls closer, and compat prose that merely mentions an alternate closer is no longer rewritten.

---

## [0.12.1] - 2026-12-22 - muse2gate

### Diperbaiki
- Parser tool call sekarang menerima penutup varian Anthropic-style selain penutup kanonisnya, jadi tool call tidak lagi dibuang dan tugas klien tidak selesai kosong.

### Fixed
- The tool-call parser now accepts Anthropic-style closing tags besides the canonical one, so calls are no longer dropped and client tasks no longer complete empty.

---

## [0.12.0] - 2026-12-19 - muse2gate

### Ditambahkan
- Persetujuan otomatis aturan tepercaya: kartu persetujuan Muse bisa disetujui dari server berdasarkan situs, aksi, atau chat yang diisi pemilik di konsol Pengaturan. Bawaan kosong jadi mati, dan checkout serta pembelian tidak pernah disetujui otomatis.
- Deteksi checkout persetujuan otomatis hanya membaca field dan ringkasan kartu, bukan isi file yang ikut di pratinjau kartu.
- Ringkasan kartu yang menyebut checkout tidak lagi menahan persetujuan otomatis tepercaya; yang menahan hanya field pembelian, judul kartu belanja, dan baris total bernilai uang.

### Diubah
- Fork MuseConnect diberi nama muse2gate dengan identitas visual Arsip dan susunan konsol baru.
- Bahasa default sistem dan konsol menjadi Bahasa Indonesia, dengan pilihan Bahasa Inggris melalui tombol `ID | EN`.
- README utama berbahasa Indonesia dan versi Inggris tersedia di `README.en.md`.
- Repo pembaruan dan image default diarahkan ke `h4rcakedv/muse2gate`, dengan kompatibilitas nama arsip web lama.
- Logo huruf M gradasi marun, kuningan, dan olive dipakai di konsol, favicon, dan README.

### Added
- Trusted-rule automatic approval: Muse approval cards can be approved from the server based on the sites, actions, or chats the owner lists in console Settings. It is empty and off by default, and checkout and purchases are never approved automatically.
- Automatic-approval checkout detection reads only the card fields and summary, not file contents included in the card preview.
- A card summary that merely mentions checkout no longer holds back trusted automatic approval; only purchase fields, shopping-card titles, and money-total rows do.

### Changed
- The MuseConnect fork is renamed muse2gate with the Arsip visual identity and a new console layout.
- Indonesian is the default system and console language, with English available through the `ID | EN` button.
- The main README is in Indonesian and the English version is available in `README.en.md`.
- Update repository and image defaults point to `h4rcakedv/muse2gate`, with compatibility for the legacy web archive name.
- The maroon, brass, and olive gradient M logo is used in the console, favicon, and README.

---

Catatan historis upstream MuseConnect di bawah ini dipertahankan untuk kredit dan penelusuran versi. Entri lama dapat tetap berbahasa Mandarin karena merupakan catatan rilis upstream asli.

## [0.11.5] - 2026-12-18

### 新增（Added）
- **官方 QQ Bot 语音条（Issue #8）**：私聊与群聊发送语音附件时自动转换为腾讯 SILK（24 kHz 单声道），通过富媒体上传接口 `file_type=3` 上传后以 `msg_type=7` 发送原生语音条；支持 Muse 生成的 MP3 / WAV 等音频附件与 Edge、OpenAI、Cartesia、ElevenLabs、自定义 HTTP 等所有既有 TTS 输出，优先使用内置 `miniaudio` + `silk-python` 解码转码，缺少可解码格式时回退 FFmpeg，无需安装 FFmpeg 即可发送常见 MP3 / WAV 语音。
- **控制台 TTS 声线与语速选择**：系统设置「语音与多模态」在 Edge TTS 下提供 14 个常用中文声线（含普通话、东北话、陕西话、粤语与台湾腔）下拉选择，语速改为 0.5 至 2 倍预设选择；非预设的环境变量取值仍会保留显示，其他 TTS 提供方保持原有自定义音色输入。

### 修复（Fixed）
- **QQ 语音发送失败降级**：语音转码、上传或发送失败时自动尝试以原音频文件（`file_type=4`）发送，文件降级仍失败时发送包含具体原因的文字提示（如「无法解码音频文件」「QQ 接口拒绝（HTTP 400，code 11253）」），不再只显示「附件未发送」。

## [0.11.4] - 2026-12-17

### 新增（Added）
- **系统设置补齐可配置项**：新增「媒体与存储」（媒体缓存保留时长、单文件上传上限、单次上传文件数上限）、「运行日志」（日志级别、纯文本 / 结构化 JSON 输出）与「ACP 接入 → 远程桥接」（远程桥接地址、远程桥接令牌）三组设置，保存后即时生效；「日志与更新」新增只读「启动环境」卡片，展示监听地址、数据目录、管理员令牌与模拟模式状态。
- **设置保存与恢复的即时反馈**：保存成功后提示本次热更新的设置区段，恢复默认按当前分类或平台逐段执行并同步提示；字段校验失败时自动定位到对应分类、平台与输入框。

### 修复（Fixed）
- 修复系统设置切换分类或 IM 平台后仍停留在上一页滚动位置、导致标题与卡片头部被裁切的问题。
- 修复窄屏下「反向 WebSocket 地址 / Webhook URL」的复制按钮被挤压成两行的问题。

### 变更（Changed）
- **系统设置重新布局**：由平铺长页改为左侧分类目录（接入与语音、核心与接口、运维与存储）加右侧分区卡片的两栏结构，IM 平台改用平台胶囊选择器并显示连接状态与未保存标记，独立配置页（主动推送、网络代理、账号管理）移到目录底部；窄屏下目录折叠为胶囊导航，输入区自动改为单列。
- **设置表单组织**：开关统一为整行可点区域，输入项按两列对齐网格排列并支持整行字段，API 兼容、ACP 远程桥接、更新 Webhook 等以子分组呈现；底部新增粘性保存栏，展示未保存项数量、逐项修改前后对比与单条 / 全部撤销。
- **全局动效收敛**：按钮按压、单选 / 复选、标签切换、浮层与提示不再弹跳、缩放或模糊，统一为 250ms 以内的 ease-out 过渡；菜单高亮改为静态底色，移除随指针滑动的 layout 动画与逐字级联延迟，减少移动端与低性能设备上的重排与掉帧。

## [0.11.3] - 2026-12-17

### 新增（Added）
- **官方 QQ Bot 与 OneBot v11 群聊上下文与触发控制（Issue #7）**：官方 QQ Bot 新增支持解析并派发 `GROUP_MESSAGE_CREATE` 全量群消息事件（兼容 `GROUP_AT_MESSAGE_CREATE`）；OneBot v11 新增 `[CQ:reply]` 引用消息解析（优先读取本地群历史，未命中时自动通过 `get_msg` 回查）。两大 QQ 渠道均支持在系统设置「IM 平台」或环境变量中配置触发模式（`QQ_BOT_GROUP_TRIGGER_MODE` / `QQ_GROUP_TRIGGER_MODE`）、触发关键词（`QQ_BOT_GROUP_TRIGGER_KEYWORDS` / `QQ_GROUP_TRIGGER_KEYWORDS`）与群聊上下文条数（`QQ_BOT_GROUP_CONTEXT_MESSAGES` / `QQ_GROUP_CONTEXT_MESSAGES`，0 到 50，默认 12）；默认仅 `@` 或命中关键词触发，其余日常群消息（含非命令 `/` 文本）写入有界上下文缓冲并在触发时自动注入。
- **官方 QQ Bot 与 OneBot v11 群消息撤回与移出群成员（Issue #7）**：官方 QQ Bot 对接 OpenAPI v2 撤回消息（`DELETE /v2/groups/{group_openid}/messages/{message_id}`）与批量移出群成员（`POST /v2/groups/{group_openid}/batch_remove_members`，按 20 人/批自动拆分）；OneBot v11 对接标准动作 `delete_msg` 与 `set_group_kick`（支持 `reject_add_request` 拒绝再次加群）。两大 QQ 渠道均支持管理员专属群管命令 `/recall <消息ID|last|recent>`（支持引用消息撤回与撤回机器人自身消息）、`/kick <成员ID|@成员>`（支持引用消息移出并禁止移出操作者与管理员），新增受管理员鉴权保护的 Web API（`/api/channels/qq-bot/groups/{group_openid}/{recall|remove-members}` 与 `/api/channels/qq/groups/{group_id}/{recall|remove-members}`）及 `kind="moderation"` 审计日志。

### 修复（Fixed）
- **官方 QQ Bot 群主动发言与双 QQ 渠道失败诊断（Issue #7）**：官方 QQ Bot 将异步审核返回码 `304023` / `304024` 识别为发送成功，跟踪 `GROUP_ADD_ROBOT`、`GROUP_MSG_RECEIVE` 与近期群消息的 60 分钟被动回复窗口并在纯主动群发被平台配额或权限拒绝时自动回退（禁言 `40054002` 与风控 `304022` 直接返回），结构化提取数字错误码（含 `11253`、`40103011`、`22009` 等中文提示与 `trace_id`，不回显上游敏感响应正文）；`/push test` 与网页群聊投递失败时明确透出官方 QQ Bot 与 OneBot v11 的具体错误原因。

## [0.11.2] - 2026-12-16

### 新增（Added）
- **远程与内置网页登录**：系统设置「网页登录」可配置登录方式、远程 WebDriver 地址、VNC 地址与 VNC 密码，保存后立即生效；新增 `MUSE_BROWSER_DRIVER_URL`、`MUSE_BROWSER_VNC_ADDR`、`MUSE_BROWSER_VNC_PASSWORD`。跨电脑访问或无图形桌面时自动改用内置无头浏览器画面，经 CDP 推送 1024×768 登录画面并转发鼠标、键盘、文本与前进后退操作，无需 VNC 与额外容器。

### 修复（Fixed）
- 修复新启动 Linux CI 虚拟机运行时间短于缓存 TTL 时 `test_router_weak_locks_and_bounded_session_cache` 误报失败的问题，以及无图形桌面 CI 环境下网页登录测试夹具依赖本机显示环境的问题。
- 升级 GitHub Actions 的 `astral-sh/setup-uv` 至 `v10.4.2`（原生 Node 24），消除 CI 弃用警告。

### 变更（Changed）
- **网页登录安全边界**：远程登录默认要求 HTTPS 或可信反向代理，内网 HTTP 需开启 `MUSE_BROWSER_ALLOW_REMOTE_HTTP`；VNC 密码仅在登录画面的单次票据响应中返回，系统设置始终掩码并可单独清除。

## [0.11.1] - 2026-12-16

### 新增（Added）
- **多账号配额感知故障转移**：在账号路由新增持久化 `FailoverPolicy`（支持 `priority` 优先级主备、`least_used` 最低已用额度与 `round_robin` 轮询三种策略、可配置账号池与周额度切换阈值）；主账号失效或周用量达到阈值时自动切流并记录系统活动日志，控制台「账号分配」支持完整配置与修订号保护。
- **完整备份、脱敏模式与控制台一键恢复**：热备份补齐 `acp_threads.json`、`acp_sessions/` 与 `compat_files/`；支持 `include_secrets=false` 脱敏备份；新增 `POST /api/system/backups/{id}/restore` 及「关于与更新」恢复入口，先完成严格 ZIP 路径/符号链接/体积与清单校验，再自动创建恢复前快照，通过 SQLite Online Backup API 写回数据库并保留脱敏恢复下的现有凭证。
- **Compat API 结构化输出与标准音频端点**：支持 OpenAI `response_format` 与 Responses `text.format`（`text`、`json_object`、`json_schema`），校验失败自动走修复预算重试；新增 `POST /v1/audio/transcriptions` 与 `POST /v1/audio/speech` 端点并接入已有 STT/TTS 能力。
- **可观测性与短效安全票据**：新增免鉴权 `/readyz` SQLite 探活、管理鉴权 Prometheus `/metrics` 指标导出与 `MUSE_LOG_FORMAT=json` 结构化日志；新增 60 秒有界 `StreamTicketStore` 与 `POST /api/auth/stream-ticket`，备份下载切换为一次性短效票据。
- **CI 门禁与前端单元测试**：新增 `.github/workflows/ci.yml`（后端、前端、安装脚本三路门禁），`release.yml` 接入发版前 `verify` 校验与 Buildx 缓存；前端新增 `typecheck`、18 项原生单元测试与全局 `ErrorBoundary`。

### 变更（Changed）
- **并发与持久化治理**：修复 `MuseWatcher` 启停竞态、先投递后标记重试与历史绑定分层轮询；SQLite 引入 `PRAGMA user_version` 迁移与索引、活动日志批量裁剪；推送与群聊输出改为并发投递，ACP 文件锁与 5 个新 IM 渠道磁盘读写移入线程池；SPA 静态路由补齐缓存与安全响应头。
- **11 渠道能力拉齐与媒体增强**：渠道适配器引入反应与打字心跳能力声明并接入路由；Matrix 持久化同步游标并支持安全 HTML Markdown 渲染；Slack 格式化输出 `mrkdwn`；`muse-connect doctor` 覆盖全部 11 个 IM 渠道；STT 支持自定义本地无 Key 地址，OpenAI TTS 在 `ogg` 请求直接输出 `opus`；MCP Hub 支持并发建连、代理管控与断线自动重连。
- **前端主包瘦身与体验提升**：开启严格未使用检查，移除未启用的音效系统与零引用动效组件（静态包无 `AudioContext`/`createConvolver`），拆分 `about.css`、仅保留 Manrope latin 子集，挂载中文 `LocaleProvider` 并为消息行加 `React.memo` 与稳定 Markdown 配置。
- **Docker 与安装脚本优化**：`Dockerfile` 固定前端构建平台、后端改用 `uv:0.12` + `uv.lock` 分层缓存与 `--no-editable`；`docker-compose.yml` 为 `muse-browser` 补充健康检查与内存上限；`install.sh` 合并保留已有 `.env` 配置，修复 `--build` 上下文、`--repo` 镜像覆盖与特殊字符幂等转义。

### 修复（Fixed）
- 修复 QQ Bot Webhook `op=13` Ed25519 签名预言机漏洞并为 `op=0` 增加 300 秒防重放校验；收口 WhatsApp 空密钥、飞书签名降级、OneBot 非本机免密、无 `ADMIN_TOKEN` 反代绕过、JSON CSRF、Webhook 2 MiB 请求体上限、`/api/auth/verify` 防爆破限流、浏览器登录反代头校验与自更新重定向 SSRF / 跨主机 `Authorization` 泄露。
- 修复 ACP 只读白名单放行 `env` 与 `pytest` 的安全风险并扩充密钥脱敏正则。
- 修复 Slack Socket Mode 调用 `resolve_proxy` 导致建连必崩及私有附件 302 下载问题；修复 5 个新 IM 渠道附件子目录引发的磁盘泄漏与群聊附件 404；修复企业微信群聊触发、AMR 语音转码与 `httpx.URL` 日志脱敏，以及 LINE 本地附件静默丢弃。
- 修复 Compat API 多轮 `tool_choice=required` 与新任务追问失效、历史重复熔断误伤、中英文 Token 估算偏差，以及 ACP 解析器误解析 Markdown 围栏代码块内 `<muse_tool>` 示例的问题。
- 修复多 Muse 群聊平行模式上下文游标推进导致漏读同期成员回复、跨会话去重键碰撞、SemVer 预发布版本比较失效、更新检查周期热生效、代理连通性测试错读旧 `proxy_only`，以及总览页 11 渠道拓扑裁切、群聊中文 IME 回车误发与运行态同步问题。

### 升级说明
已有实例可在控制台「关于与更新」页直接一键更新，或拉取 `ghcr.io/znc15/museconnect:v0.11.1`（精简版） / `v0.11.1-ffmpeg`（含 FFmpeg）；源码部署拉取 `v0.11.1` 标签后同步 Python 依赖并重建 `web/` 静态资源即可。

## [0.11.0] - 2026-12-14

### 新增（Added）
- **新增 5 个 IM 平台（累计支持 11 个 IM 平台）**：新增企业微信自建应用（AES-256-CBC 加密回调 `/webhooks/wecom` 与主动消息）、Slack（免公网域名 Socket Mode 与线程隔离）、Matrix（Client-Server API v3 `/sync` 长轮询与 `mxc://` 媒体）、WhatsApp Cloud API（`/webhooks/whatsapp` HMAC-SHA256 验签与 Graph API）和 LINE Messaging API（`/webhooks/line` HMAC-SHA256 验签与 Reply/Push API）；支持 Web 控制台热启停、推送路由与网页群聊绑定。
- **Linux 一键安装脚本（`install.sh`）**：支持交互式与非交互命令行参数一键部署 Docker Compose，自动检测 Docker、生成强随机 `ADMIN_TOKEN`、可选 FFmpeg 镜像、可选 `muse-browser` 远程登录容器与局域网 HTTP 放行，并初始化 `data/` 容器目录权限。
- **Docker 安装可选开启 FFmpeg**：`Dockerfile` 新增 `ARG INSTALL_FFMPEG=false`，`docker-compose.yml` 与 GitHub Actions 发布流同步构建发布精简镜像（`latest` / `v0.11.0`）与带 FFmpeg 转码镜像（`latest-ffmpeg` / `v0.11.0-ffmpeg`）。
- **API 旁支对话分页与实时日志服务端分页**：`GET /api/compat/status` 与 `/api-access` 支持 API 旁支对话分页；`GET /api/activities` 与 `/activity` 改为 SQLite `LIMIT / OFFSET` 按页读取（默认 30 条/页）并支持服务端筛选导出，取消一次性拉取 1,000 条日志。

### 变更（Changed）
- **优化跨电脑服务器网页登录支持**：`MUSE_BROWSER_LOGIN=embedded` 现支持识别反向代理 `X-Forwarded-Proto: https` 代理头，并新增可选 `MUSE_BROWSER_ALLOW_REMOTE_HTTP=true` 以支持受信任局域网 HTTP 直接登录。
- **精简重构 README 首页**：保留项目顶部原生 SVG 视觉图，调整为更紧凑清晰的项目首页结构。
- **合并关于页 IM 渠道状态**：将「关于与更新」运行环境中的「已启用」与「已连接」合并为单一「IM 渠道」行，消除状态展示冲突。

### 修复（Fixed）
- 修复复用 Muse 网关连接遇到上游瞬时 `HTTP 502 / 503 / 504` 时未关闭失效连接、导致网关显示正常而信息查询与会话查询持续失败的问题；现会在空闲连接遇到瞬时网关错误时自动重连（触发云端 VM 唤醒）并重试一次幂等读取请求。

### 升级说明
新服务器可直接执行 `curl -fsSL https://raw.githubusercontent.com/znc15/MuseConnect/main/install.sh | bash` 一键部署。已有实例可在控制台「关于与更新」页直接一键更新，或按需拉取 `ghcr.io/znc15/museconnect:v0.11.0`（精简版）或 `ghcr.io/znc15/museconnect:v0.11.0-ffmpeg`（含 FFmpeg 语音/视频转码）。

## [0.10.2] - 2026-12-14

### 新增（Added）
- **全部署形态直接点击更新**：在控制台「关于与更新」页实现零配置一键更新。Git 源码部署自动完成工作区预检、SQLite 热备、拉取版本标签与依赖同步、下载并经 `SHA256SUMS` 校验预构建静态资源原子替换（缺失时回退本机构建）及优雅重启；Python 包与新版 Docker 容器同步支持下载安装新版本与静态包并重启；已配置 Watchtower 或自定义 Webhook 时优先沿用回调链路。
- **非 root 容器内自更新支持**：`Dockerfile` 改用非 root 用户 `muse` 拥有的 `/app/.venv` 与静态资源目录，单容器运行无需挂载 `docker.sock` 亦可直接点击更新。

### 变更（Changed）
- **优化更新页交互与进度展示**：检测到新版本时将「备份并立即更新 / 立即更新」操作区置顶至更新卡片首屏；切换「正式版 / 预览版」自动查询对应通道；新增 4 步进度与实时等宽步骤日志。

### 修复（Fixed）
- 修复 `docker-compose.yml` 与 `docker-compose.updater.yml` 缺少 `image: ghcr.io/znc15/museconnect` 配置导致 Watchtower 无法拉取 GHCR 新镜像的问题。
- 修复更新页等待服务重启轮询在旧进程尚未退出时提前刷新页面，以及更新失败时重复弹出失败通知的问题。

### 升级说明
备份 `.env` 与 `data/` 后按[升级指南](https://github.com/znc15/MuseConnect/blob/v0.10.2/README.md#升级已有实例)升级至 `v0.10.2`（或拉取 `ghcr.io/znc15/museconnect:v0.10.2` 镜像）。升级至 `v0.10.2` 后，后续版本可直接在控制台「关于与更新」页一键点击更新。

## [0.10.1] - 2026-12-14

### 变更（Changed）
- **同步升级 `muse-cli` 至 `0.3.33`**：同步上游 `0.3.26`–`0.3.33` 的 Noise 网关连接参数（`app_id=hatch-web`）与令牌响应校验，核心依赖保持精简。
- **美化更新页正式版/预览版通道切换**：将「关于与更新」页的原生下拉框改为 Radix 分段切换控件，遵循全站 Radix UI Colors 主题变量、0.5px 边框、同心圆圆角与 250ms ease-out 动效，正式版与预览版分别以主色卡片态和琥珀警示态呈现，并统一系统设置中的通道文案。

### 升级说明
备份 `.env` 与 `data/` 后按[升级指南](https://github.com/znc15/MuseConnect/blob/v0.10.1/README.md#升级已有实例)更新依赖并重启，或拉取 `ghcr.io/znc15/museconnect:v0.10.1` 镜像；已配置 Watchtower / Webhook 的实例可直接在「关于与更新」一键在线更新。

## [0.10.0] - 2026-12-14

### 新增（Added）
- **多 Muse 机器人网页群聊**：新增 `/groups` 群聊页面与 `/api/groups/*` 编排接口，支持将多个已登录 Muse 账号拉入同一网页群聊协作。每个成员懒创建专属 Muse 侧边会话，采用增量上下文注入；支持 `@` 提及定向与全员顺序接力（默认）、并行回复、多轮接力（上限 5 轮）和主持人汇总，支持随时停止、独立 SSE 思考态与账号移除保护。
- **群聊双向 IM 绑定**：网页群聊支持绑定 6 大 IM 平台（QQ OneBot、官方 QQ Bot、Telegram、飞书、钉钉、Discord）的群聊或个人（含 Telegram / 飞书话题）。正向支持逐条同步、仅发总结、手动推送与附件同步；反向支持按群聊提及或前缀、私聊直达回流触发群聊，内置回声防循环、斜杠命令透传与跨群双向路由唯一性保护。
- **Docker Compose 在线更新、热备份与自动化发布流**：升级「关于与更新」为更新中心，支持运行形态识别、稳定/预览通道、GitHub Token 与 ETag 304 缓存；支持 SQLite Online Backup API 热备 ZIP 创建、下载、删除与自动轮转；新增可选 `docker-compose.updater.yml`（独立 Watchtower HTTP API 隔离 `docker.sock`）与自定义 HMAC Webhook 在线触发更新及重启自动重连；新增 `.github/workflows/release.yml` 自动打包预构建前端、`SHA256SUMS` 与多架构 GHCR 镜像。
- **Radix UI Colors 6 套主题系统与明暗快捷切换**：内置青苔翠、靛蓝深空、极光紫鸢、暖砂琥珀、石墨极简、绯霞玫瑰 6 套亮/暗双模式主题；顶栏新增一键明暗切换与外观色板弹窗，`index.html` 加入首屏同步初始化脚本消除深色模式闪烁。

### 变更（Changed）
- **UI 精致化与紧凑侧边栏**：桌面侧边栏导航按钮高度收紧至 31px；全站统一 0.5px 边框、4 级字号（12/14/16/24px，消除 11px）、12px/8px 同心圆圆角与 250ms ease-out 动效，去除卡片左侧彩条与硬编码色值。
- **数据存储与上传治理**：SQLite 启用 WAL、normal 同步、5 秒锁等待超时与外键约束；新增 `handled_events` 定期裁剪、媒体目录过期清理与受限流式上传（默认 50MB 单文件、10 文件上限）。

### 修复（Fixed）
- 修复 `settings_manager.py` 中 `api_tool_repeat_limit` 缺少 `0..20` 运行时范围校验的问题，并在系统设置页补齐 `tool_repeat_limit`、`tool_nudge` 及完整更新配置项。

### 升级说明
备份 `.env` 与 `data/`（也可直接在新版「关于与更新」创建热备 ZIP）后按[升级指南](https://github.com/znc15/MuseConnect/blob/v0.10.0/README.md#升级已有实例)切换。Docker Compose 用户可执行 `docker compose up -d --build`，或拉取预构建 GHCR 镜像并按需叠加 `docker-compose.updater.yml` 启用控制台一键在线更新。

## [0.9.2] - 2026-12-14

### 修复（Fixed）
- **2API 工具调用不再静默降级（修复 #6）**：`tool_choice` 为 `required` 或指定工具时，上游只回计划或开场白、不产生调用的回复不再当作成功回合返回。服务先追加一次「直接调用工具」的追问（`API_TOOL_NUDGE`，默认开启），追问后仍无调用则返回 `502 tool_call_required`，不再让客户端误以为本轮已经执行完。`auto` 下明确的文本答案照常返回；但若回复只是计划式短句（「我先看看…」「Checking for note.txt…」），追问一次后仍无调用同样返回 `502 tool_call_required`，不再让客户端把「将要执行」当成「已经执行」。
- **重复工具调用熔断（修复 #6）**：工具结果里出现同一工具、同一参数的连续重复时，第 2 次起在结果文本末尾追加 `[熔断]` 提示，要求换参数或说明阻塞点；新请求进入时若历史中相同调用连续次数已达 `API_TOOL_REPEAT_LIMIT`（默认 3），本轮直接返回 `409 tool_loop_detected`，避免继续消耗整轮等待复现同一个失败命令。判定不再要求工具结果带 `is_error`，OpenAI 与 Responses 协议的错误输出同样计入。
- **本机操作不再被推回用户（修复 #6）**：`auto` 下若回复声称「读不到你的本机环境」，或让用户自己在终端运行命令再把输出贴回，服务先追问一次；追问后仍未产生工具调用则返回 `502 tool_call_required`，不再把看起来完成、实际一条命令都没执行的回复交给客户端。

### 变更（Changed）
- 参数修正提示的首句改为「上轮回复不符合客户端工具协议」，与新增的追问路径区分。
- 单个请求向上游发送的次数上界明确为 `1 + API_TOOL_REPAIR_RETRIES + 1`（默认 3 次）。
- 系统提示补充说明工具由客户端在用户本机执行并返回真实结果；计划式回复的判定范围扩充（`Fetching`、`Gathering`、`Reviewing`、「马上」「稍等」「正在读取…」等），引擎日志区分「只回计划」与「推卸执行」。

### 升级说明
源码替换即可，无需迁移数据。备份 `.env` 与 `data/` 后按[升级指南](https://github.com/znc15/MuseConnect/blob/v0.9.2/README.md#升级已有实例)切换；Docker 用户执行 `docker compose up -d --build`，健康检查应显示 `version` 为 `0.9.2`。新增的追问与熔断由 `API_TOOL_NUDGE`（默认开启）和 `API_TOOL_REPEAT_LIMIT`（默认 3）控制，不需要改配置。

## [0.9.1] - 2026-12-13

### 修复（Fixed）
- **默认网页登录**：修复普通启动后只能手动导入的问题。在「账号管理」点「登录 Muse」，桌面版自动打开独立的 Chrome 或 Edge 窗口，默认 Docker Compose 直接在控制台内显示 Muse 官网登录页。
- **自动识别账号**：完成官网验证后，控制台自动显示账号和 ID。确认绑定或更新后自动刷新额度。取消、超时或登录身份不符时保留原绑定。

### 变更（Changed）
- **页内登录窗口**：支持断线重连。窗口使用同源 WebSocket 和短时一次性授权，默认配置仅映射控制台端口。调试日志过滤登录窗口的数据帧。
- **兼容旧版**：保留手动导入和独立登录桌面。桌面浏览器驱动下载沿用 Muse 的 HTTP 或 HTTPS 代理。

### 升级说明
备份 `.env` 和完整数据目录。桌面版更新依赖并重建前端；Docker 用户使用 v0.9.1 的默认配置执行 `docker compose up -d --build`。首次部署请替换 `ADMIN_TOKEN` 示例值。详见[升级指南](https://github.com/znc15/MuseConnect/blob/v0.9.1/README.md#升级已有实例)。

## [0.9.0] - 2026-12-13

### 新增功能（Added）
- **浏览器登录**：服务账号和附加账号均可在独立的临时浏览器窗口中登录 Muse，核对身份后确认绑定或更新。支持取消、超时、重复账号和身份冲突检查，保留手动导入及原有账号数据。账号管理新增「进入对话」。
- **可选启动方式**：Windows 提供 `start-browser.cmd`，Docker 提供 `docker-compose.browser.yml` 私有登录桌面，默认单容器继续使用手动导入。
- **账号分配**：支持在线切换服务账号，为六种 IM 渠道和每个 API Key 固定账号。主动推送与审批通知跟随渠道，远程 ACP 已有线程保留原账号，API 会话和文件按账号隔离。
- **独立 YOLO**：每个账号分别控制自动审批。可从「账号管理」「审批管理」或所在 IM 渠道切换，服务重启后恢复。
- **账号状态和额度历史**：显示网关在线状态，登录失效可从通知直接更新原账号。每个账号保留最近 96 次成功同步的额度，读取失败保留上次结果。

### 变更（Changed）
- **分配保护**：右上角切换只影响当前标签页。调整 API Key 顺序保留原绑定；移除密钥解除绑定。多个窗口同时修改分配时提示重新加载，登录失效时保留原分配，防止请求发往其他账号。
- **控制台**：账号管理和审批页面使用 Radix Colors 浅色与深色主题。手机端支持紧凑排列的渠道与密钥选择器。

### 修复（Fixed）
- **设置保存**：修复 Python 3.11 下移除账号最后一项分配时，同时唤醒与停止监听器可能导致保存设置一直等待的问题。

### 升级说明
保留 `.env` 和完整数据目录，更新源码后重新构建。原服务账号作为初始账号，沿用原有 YOLO 设置。浏览器登录按需启用，原有手动导入方式继续可用。详见 [升级指南](https://github.com/znc15/MuseConnect/blob/v0.9.0/README.md#升级已有实例)。

## [0.8.0] - 2026-12-13

### 新增功能（Added）
- **实时日志与脱敏导出**：按账号保留最近 1,000 条事件，可暂停、搜索，并按时间、级别、类别和渠道筛选。下载 JSON 包含全部匹配事件及可用的运行状态，使用会话和审批代号，移除消息正文、附件名和凭证。
- **排障信息**：记录审批读取、自动处理、消息轮询、回复耗时、渠道投递、额度和控制台请求的故障及相关错误码。连续轮询故障合并记录，恢复时追加事件。

### 修复（Fixed）
- **YOLO 自动放行**：服务账号开启 YOLO 后，审批超时在后台重试，提交结果未知时重新核对待审批项，取消失败转人工卡片。区分批准、拒绝与过期。原「人工审批」入口更名为「审批管理」，开启 YOLO 时展示最近自动审批结果。
- **审批读取超时**：状态页复用监听结果，合并并发读取，YOLO 页面使用实时事件。审批读取超时单独退避，避免将其显示为聊天网关错误或拖慢后续消息轮询。

## [0.7.2] - 2026-12-12

### 新增功能（Added）
- **多账号管理**：原「Cookie 凭证」入口升级为「账号管理」，支持添加、备注、验证、更新登录与移除。标签页独立选择账号，按账号隔离会话、草稿、附件、事件和审批。IM、主动推送、ACP 与兼容 API 沿用服务账号。
- **额度预览**：在总览、顶部账号菜单和账号列表查看本周剩余比例；账号列表还展示已用比例、重置时间、额外词元和更新时间。支持按账号及批量刷新，读取失败时标记上次成功读数。

### 修复（Fixed）
- **[Telegram #4](https://github.com/znc15/MuseConnect/issues/4)**：恢复 Muse `external_link` 卡片中的 HTTP(S) 网址，保留路径、查询参数和片段。单独的卡片也能作为完整回复送达；可关联的延迟链接只补发到原聊天或话题。
- **[钉钉 #3](https://github.com/znc15/MuseConnect/issues/3)**：将可关联的延迟文本与文件直接回传原私聊或群，避免只收到第一条、首次轮询跳过结果或其他管理员收到同一份回复。临时断线恢复后补发，流式草稿由同一消息的完成版本替代；会话 Webhook 明确过期时切换为机器人 OpenAPI。发送回执未知时记录错误并继续投递后续消息。

## [0.7.0] - 2026-12-12

### 新增功能（Added）
- **对话与消息管理**：
  - 对话台左侧可按名称筛选；侧边对话右上角「…」支持重命名、置顶/取消置顶、归档与恢复。`GET /api/chats?include_archived=true` 返回已归档对话，`POST /api/chats/action` 经 Muse SDK 执行并回读结果；主对话及 IM、ACP、API 占用中的会话受保护，回复期间拒绝归档。
  - 消息支持复制、引用和带原附件「重新发送」。新增「重新生成」：确认后在同一会话追加改写请求，保留原回答与草稿。
- **历史搜索与消息翻页**：
  - 信息查询新增「历史搜索」：支持全部对话或指定侧边对话，分批显示最多 50 条；命中项可查看原文抽屉、前后消息、复制完整文本或进入对应会话，返回时恢复关键词、范围与显示条数。
  - 对话台默认加载 50 条，向上滚动可加载更早消息并保持阅读位置；新增「回到最新」。后端 `GET /api/chats/messages` 增加 `before_seq`。
- **设置修改核对**：
  - 系统设置新增「查看修改」：跨分类核对待保存变更，可逐项或全部撤销；密钥仅显示新增、替换或清除状态。切换页面、前进后退、刷新和退出登录均有未保存确认，隐藏字段不参与提交。

### 修复与优化（Fixed & Improved）
- **控制台界面统一**：圆角统一为 12px（`--radius-xl`），按钮、标签页、输入框、消息气泡与面板保持一致；系统设置、主动推送、ACP 接入与信息查询的下拉统一为 Radix Select。
- **IM 命令显示**：`/chats`、`/info`、`/push` 等返回的会话名、文件名与搜索标题进行 Markdown 转义，特殊字符不再破坏排版。
- **信息复制**：复制在纯 HTTP 局域网与弹窗内可用，失败时给出可重试提示。

## [0.6.1] - 2026-12-10

### 新增功能（Added）
- **YOLO 自动审批模式（修复 #3）**：
  - 新增热更新开关 `MUSE_YOLO_MODE` / `muse.yolo_mode`（默认 `false`），开启后自动批准 Muse 的文件上传与操作审批请求，无需人工逐次确认；自动批准失败时自动降级转人工审批（单次通知不刷屏），中途开启后会立即自动批准当前已卡住的待审批项。
  - 新增管理员 IM 命令 `/yolo [on|off|status]`，并在控制台 **系统设置 → Muse 行为** 与 **人工审批（`/approvals`）** 页顶栏提供一键开关与状态标识。
- **2API v2 能力全面增强**：
  - **文件上传通道**：新增 `/v1/files`（上传、列表、读取、删除，限 `.txt`/`.md`/`.json` UTF-8，流式检查单文件 2 MiB 与单 Key 20 MiB 配额，24 小时到期自动清理，按 API Key 隔离）；支持在三大对话协议中通过 `file_id` 内容块、`muse_files` 扩展字段或 `multipart/form-data`（支持 `store=true`）传入大段提示词、上下文与工具定义，日志与动态严格脱敏仅记 `file_id` 与摘要。
  - **工具调用校验与参数修正**：支持 `tool_choice`、`parallel_tool_calls`（含 Anthropic `disable_parallel_tool_use`）、基于 `jsonschema`（Draft 7 / 2020-12，仅本地 `$ref`）的参数校验与自动修正重试（默认 1 次）、工具禁用降级提示，以及按规范分片的流式工具调用重组。
  - **逻辑会话复用 `conversation_id`**：新增请求/响应 `conversation_id` 与 `/v1/conversations` 管理接口，持久化于 SQLite KV；同会话并发串行加锁限时（超时 `409 conversation_busy`）；上游旁支失效自动重建一次并透传 `X-Muse-Rebuilt: 1` / `X-Muse-Context-Lost: 1`。
  - **稳定性与控制台升级**：新增按 Key 滑动窗口限速（`API_RATE_LIMIT_PER_MIN`）、全局最大并发（`API_MAX_CONCURRENCY`）、发送前瞬时故障有界指数退避重试（`API_RETRY_MAX`）与 `muse_action`（`retry` / `new_session` / `manual`）错误分级；控制台「系统设置 → API 兼容」与「API 接入」页全面同步新配置项、统计与示例片段，并补充 `docs/2api-design.md`。

### 修复与文档（Fixed & Docs）
- **修复钉钉 / 飞书 / 官方 QQ Bot / Discord 默认收不到延迟后续消息（修复 #3）**：将 `PROACTIVE_PUSH_TARGETS` 与 `ProactivePushConfig.channels` 默认值扩展至全部 6 大 IM 平台（仅向已启用且在线的频道发送），确保 Muse 先回复状态说明、稍后产出文件或后续回复时能自动回传到原聊天。
- **更新 `README.md`**：全面补充 2API、多提供方自定义 TTS、全端文件上传、插话与 YOLO 自动审批等能力与命令说明。

---

## [0.6.0] - 2026-12-10

### 新增功能（Added）
- **OpenAI / Anthropic 兼容 API（2API）与旁支对话隔离**：
  - 新增标准 `/v1/*` 兼容接口，可直接将 MuseConnect 接入 **Claude Code**、Codex CLI、Cherry Studio 及 OpenAI / Anthropic 官方 SDK：
    - `GET /v1/models`、`GET /v1/models/{id}`
    - `POST /v1/chat/completions`（OpenAI Chat Completions，支持流式、图片与工具调用）
    - `POST /v1/messages`、`POST /v1/messages/count_tokens`（Anthropic Messages，支持流式、图片与工具调用）
    - `POST /v1/responses`（OpenAI Responses API，兼容 Codex CLI）
  - **旁支对话隔离与多模式切换**：内置 `muse`（默认模式）、`muse-side`（按会话复用独立旁支，不污染主对话）、`muse-main`（写入主对话，与 IM / 网页共享）、`muse-ephemeral`（单次临时旁支，回复后自动回收，断线也会清理）；支持通过请求头 `X-Muse-Mode` 覆盖模式、`X-Muse-Session` 固定到已有旁支；多轮对话自动增量转发，历史改写/回退自动新开旁支重放；Claude Code 后台小模型（名称含 `haiku`）自动走临时模式。
  - **工具调用模拟**：复用 ACP `<muse_tool>` 文本协议将客户端声明的工具转为原生 `tool_use` / `tool_calls` / `function_call`，供 Claude Code 等客户端执行本地工具。
  - **独立鉴权与控制台管理**：支持热更新独立 `API_KEYS`（兼容 `Authorization: Bearer` 与 `x-api-key`）及 `/api/compat/*` 管理接口；控制台新增 **「系统设置 → API 兼容」**（一键生成/复制/清除密钥、默认模式、工具开关、空闲旁支清理）与 **「API 接入」**（`/api-access`，含 Claude Code / OpenAI / curl 示例与 API 旁支管理），并附使用文档 `docs/API.md`。
- **全渠道与 Web 对话台「插话」（处理中直接发送下一句）**：
  - 新增 `MuseClient.interject()` 与在途轮次合并机制：Muse 回复期间收到同一聊天的后续消息（含语音转写、附件、引用）不再等待会话锁/发送锁，而是直接通过 `chat.stream` 立即送达 Muse 并并入当前轮次返回合并回复，同时防重复推送。
  - 新增热更新开关 `MUSE_INTERJECT_ENABLED`（默认 `true`，位于 **系统设置 → Muse 行为 → 允许插话**）；Web 对话台解锁回复期间的输入框与附件上传，支持连续发送与单条失败草稿恢复。

### 修复与优化（Fixed & Improved）
- **钉钉渠道全面修复（修复 #3）**：
  - **多条回复与网页一致**：新增 `ChannelAdapter.split_assistant_messages`（钉钉启用），单轮产生的多条已完成助手消息与说明气泡按顺序逐条发送（含各自附件、跳过流式草稿）。
  - **双向图片与文件收发**：出站实现媒体上传（`oapi.dingtalk.com/media/upload`）并通过 OpenAPI 发送 `sampleImageMsg` / `sampleFile` / `sampleAudio`（无封面视频降级为文件），失败给出明确中文原因；入站完善 `picture` / `file` / `audio` / `video` / `richText` 解析与魔数 MIME 嗅探，下载失败不再静默丢弃，会在消息中附带中文原因与权限提示。
  - **@引用（文字、图片、文件）**：解析钉钉引用回调变体，传递被引用正文并自动下载被引用图片/文件附件交给 Muse，配合 200 条 / 24 小时同会话隔离缓存兜底。
  - **思考占位不留双消息**：`send_progress` 通过 OpenAPI 发送占位并在回复前自动撤回（单聊 `otoMessages/batchRecall` / 群聊 `groupMessages/recall`），缺权限自动降级不发占位，支持限流重试。

---

## [0.5.4] - 2026-12-10

### 新增与优化（Added & Improved）
- **可扩展多提供方自定义 TTS 架构（关闭 #2）**：
  - 将原先写死的 `edge-tts` 重构为可扩展的 `TTSProvider` 注册表架构，保留 `edge`（免费微软 Edge TTS）为默认提供方并 100% 向后兼容，现内置 **5 大提供方**：
    - **Edge TTS (`edge`)**：免费内置，零配置开箱即用。
    - **Cartesia (`cartesia`)**：原生接入 Cartesia Sonic 官方接口（`POST /tts/bytes`，默认模型 `sonic-3.6`、`Cartesia-Version: 2026-08-14`、`Authorization: Bearer`，复用 `TTS_VOICE` 为 Voice ID，支持语言设置及 FFmpeg 转 OGG；未填写密钥时 IM 语音自动回退 Edge，控制台试听则明确提示配置；401/403 密钥无效时触发明确错误告警而绝不静默吞错）。
    - **OpenAI 及兼容接口 (`openai`)**：兼容 `/audio/speech`（OpenAI、Kokoro-FastAPI、CosyVoice、SiliconFlow、NewAPI 等），支持无密钥本地地址，并自动将 `TTS_RATE` 换算为数值 `speed`。
    - **ElevenLabs (`elevenlabs`)**：原生支持 `/v1/text-to-speech/{voice_id}`（`xi-api-key`，默认 `eleven_multilingual_v2`）。
    - **通用自定义 HTTP TTS (`custom`)**：适配 Fish Audio、MiniMax、GPT-SoVITS、ChatTTS、IndexTTS 等任意自托管或第三方接口；支持自定义 JSON 请求头 `TTS_CUSTOM_HEADERS`（`{{api_key}}`）与请求体模板 `TTS_CUSTOM_BODY`（`{{text}}`、`{{voice}}`、`{{model}}`、`{{language}}`、`{{rate}}`、`{{speed}}`、`{{api_key}}`），自动兼容原始音频流与 JSON Base64 响应并经 FFmpeg 转码。
  - 所有 TTS 提供方统一遵循 `tts` 代理作用域与 `PROXY_ONLY` 严格防泄漏策略，且不在日志或提示中暴露任何密钥。
- **运行期热更新、鉴权告警与在线试听**：
  - `RuntimeSettingsManager` 新增全套 TTS 热更新字段（`TTS_PROVIDER`、`TTS_API_BASE_URL`、`TTS_API_KEY`、`TTS_MODEL`、`TTS_LANGUAGE`、`TTS_CARTESIA_VERSION`、`TTS_CUSTOM_HEADERS`、`TTS_CUSTOM_BODY`），支持 URL/JSON 校验与 `TTS_API_KEY` 脱敏/清除。
  - 新增 `POST /api/settings/tts/test` 试听接口，支持未保存草稿直接试听并返回 MP3 音频与耗时、体积及鉴权诊断；IM 路由遇 `TTSAuthError` 时记录 `error` 级动态并向用户明确提示。
- **beUI 控制台 TTS 配置与总览升级**：
  - **系统设置 → 语音与多模态** 升级为「语音合成 · TTS」，随提供方动态展示字段、提示与常用模型/音色预设，内置 **「试听测试」** 播放器与鉴权错误高亮提示。
  - **总览 → 多模态** 展示当前 TTS 提供方与配置就绪状态。

---

## [0.5.3] - 2026-12-10

### 修复与新增（Fixed & Added）
- **原生入方向图片与文件传输给 Muse（修复 #1）**：
  - 实现 Muse 官方 `chat.stream` 多模态 item 与 `HatchGatewayFs` 分片上传协议：图片（≤ 10 MiB）自动基于魔数嗅探真实 MIME（兼容 QQ `.png` 实为 JPEG 的图片）以内联 `image` item 发送；中小文件（< 10 MiB）以内联 `file` item 发送；大文件（≥ 10 MiB，上限 100 MiB）或超单次预算的多图自动通过 512 KiB 分片 `fs.write`（多片 `.part` 暂存 + `fs.rename` 原子落盘）写入 `workspace/user/files/...` 并以 `file_ref` 发送。
  - 为 `muse-cli` 网关补齐出方向 **Noise 多片分帧**（`NoiseTransportFrame` 单片 ≤ 65489 B、上限 256 片 / 16 MiB），彻底解决大图/文件发送触发 Noise 64 KiB 单帧上限的问题。
  - 修复纯图片/纯文件（无配文）消息在 `MuseGateway.send_message` 与 `_wait_for_reply` 中的回执匹配。
- **全平台入方向文件与多媒体接收补全**：
  - **QQ OneBot v11**：新增支持私聊 `offline_file` / `friend_file` 通知事件与伴随 `[CQ:file]` 消息防重复去重；补齐跨容器文件下载回退链（`get_file` → `get_private_file_url` / `get_group_file_url`）；新增支持入方向 `video` 消息段。
  - **飞书 / 钉钉 / 官方 QQ Bot**：补齐飞书 `media` 视频、钉钉 `video` 与富文本内嵌文件/视频，以及官方 QQ Bot 音视频附件类型识别（6 大 IM 均已打通图片/文件/媒体上传）。
  - **ACP v1**：新增解析并透传 IDE `image` 与二进制 `resource.blob` 内容块（兼容本地模式与远程 HTTP 桥接，并在服务端剥离不可信 `local_path`），声明 `promptCapabilities.image = true`。
- **Muse 云端工作区直传与 beUI 控制台上传升级**：
  - 新增 `MuseClient.upload_file()` 与 `POST /api/info/files/upload`（`multipart/form-data`，支持多文件直传至 `workspace/user/files/...`）。
  - **信息查询 → 会话文件** 新增「上传文件」按钮与一键「复制路径」（`sandbox://workspace/user/files/...`）。
  - **对话台** 新增对话区拖拽上传（含高亮释放遮罩）、输入框 Ctrl+V 粘贴截图/文件与待发送附件体积显示。

---

## [0.5.2] - 2026-12-09

### 修复与优化（Fixed & Improved）
- **QQ OneBot / 官方 QQ Bot / 飞书纯文本排版优化**：针对不支持 Markdown 渲染的纯文本 IM 渠道，新增 `markdown_to_plain_text` 转换器，自动将 `**加粗**`、`*斜体*`、`~~删除线~~`、`` `行内代码` ``、`# 标题`（转为 `【标题】`）、无序/任务列表（转为 `•` / `☐` / `☑`）、引用（转为 `▎`）、分割线、链接、表格与代码块转为干净易读的纯文本，同时严格保护 `snake_case` 标识符、URL 下划线、算式与代码块内容不被误改。
- **IM 输出层兜底清理 `[[hatch_widget:...]]`**：在全渠道统一格式化入口 `format_for_channel` 增加 `strip_muse_placeholders` 兜底清理，并同步净化纯文本渠道的审批通知卡片，防止原始反引号或内部占位符泄露到聊天窗口。

---

## [0.5.1] - 2026-12-09

### 修复与增强（Fixed & Enhanced）
- **清理 Muse 内联 Widget 占位符**：自动剥离 `message.assistant` 正文与流式进度中的 `[[hatch_widget:...]]` 及附件占位符，不再向 Web 控制台或 IM 暴露原始标签。
- **全端支持 Muse 快捷选项组件（`kind: "option"`）**：
  - 网关自动从 `payload.widgets` 解析 `MuseChoiceGroup`（`widget_id`、`options`、`selected`）并随 `MuseMessage` / `MuseReply` 传递。
  - **beUI Web 对话台**：在回复下方渲染可点击的堆叠选项卡片，点击后自动勾选高亮并将选项内容发给 Muse。
  - **Telegram**：普通回复与主动推送均自动转为每行一个原生 Inline Keyboard 按钮（使用短 Token 避开 64 字节 `callback_data` 限制），点击后清空按钮并标记 `✓ 已选择`。
  - **QQ / 官方 QQ Bot / 飞书 / 钉钉 / Discord**：自动渲染清晰编号选项列表，支持直接回复选项文字或发送 `/pick <序号>` 快捷选择。

---

## [0.5.0] - 2026-12-08

**多平台 IM 全量扩展、运行期热更新设置中心与关于/检查更新版本**：MuseConnect 现已一站支持 6 大 IM 平台，并支持在 Web 控制台内免重启热启停渠道与一键检查 GitHub 新版本。

### 新增功能（Added）

#### 4 大新增 IM 平台（全链路兼容 `ProxyManager` 与 `PROXY_ONLY`）
- **官方 QQ Bot（`qq_bot`）**：基于 QQ 开放平台 OpenAPI v2，支持 OAuth2 AccessToken 自动刷新、WebSocket 网关与 Webhook Ed25519 验签（含 `op=13` 回调挑战）双模式，支持 C2C 私聊、群 `@机器人`、附件下载/图片上传、递增 `msg_seq` 被动回复与主动推送（回调路径 `/webhooks/qq-bot`）。
- **飞书 / Lark（`feishu`）**：内置零重依赖纯 Python Protobuf 编解码器实现官方 **长连接 WebSocket（免公网域名）**，同时支持 Webhook 回调（`/webhooks/feishu`，含 URL 校验与 AES-256-CBC 解密）、国内飞书与国际 Lark 域名切换、私聊/群 `@`、图文双向与群话题路由。
- **钉钉（`dingtalk`）**：接入钉钉官方 **Stream 长连接（免公网域名）**，支持心跳、回调 ACK 与去重、`sessionWebhook` 被动回复及 OpenAPI `oToMessages/batchSend` / `groupMessages/send` 主动推送。
- **Discord（`discord`）**：原生实现 Gateway v10 + REST v10，支持心跳与 Resume、DM/频道 `@`、引用回复上下文、Multipart 附件上传、`typing` / 表情反馈 / 进度编辑及自动创建 DM 频道主动推送；新增 `python-socks[asyncio]` 支持 SOCKS5/SOCKS5h WebSocket 代理。

#### 运行期热更新设置中心与动态渠道生命周期
- **热更新配置管理器（`RuntimeSettingsManager`）**：新增 `GET /api/settings`、`PUT /api/settings` 与 `POST /api/settings/reset`，将 6 大 IM 平台、语音 STT/TTS、Muse 轮询超时、ACP 参数与更新仓库持久化至 SQLite；所有密钥统一掩码（`••••••••`），留空保留、支持显式清除与按区段恢复 `.env` 默认值。
- **零重启热启停（`ChannelLifecycleManager`）**：保存设置后立即重建或启停对应 IM 适配器、自动同步代理变更监听并刷新 Muse 监听间隔，OneBot 反向 WS 路由自动指向最新生效适配器。

#### 关于页、一键检查更新与 beUI 控制台全面升级
- **关于与检查更新**：新增 `GET /api/system/about` 与 `GET /api/system/update-check`（遵循 `ProxyManager` / `PROXY_ONLY` 查询 GitHub Latest Release，10 分钟缓存并支持强制刷新），在控制台新增 **「关于与更新」**（`/about`）页面，提供版本对比、Markdown 更新日志渲染、一键复制 Docker 升级命令，以及顶栏新版本提醒。
- **6 平台控制台升级**：侧栏按「控制台 / 平台与自动化 / 系统」分组重构；新增 **「系统设置」**（`/settings`）热更新中心；总览页与「主动推送」页全面适配全部 6 大 IM 平台，并支持飞书与 Telegram 群话题订阅路由。

### 依赖变更（Dependencies）
- 显式声明 `cryptography>=42.0.0`（QQ Bot Ed25519 与飞书 AES-256-CBC）与 `python-socks[asyncio]>=2.7.0`（WebSocket SOCKS5 代理）。

---

## [0.4.0] - 2026-12-08

**MuseConnect 首个正式里程碑版本**：基于 `muse-cli`（Noise-XX WebSocket）单容器免无头浏览器直连 Meta `muse.ai`，一站打通 **QQ（OneBot v11）**、**Telegram 原生**、**beUI 控制台** 与 **ACP v1 IDE**，并内置主动推送转发、信息查询中心与严格仅走代理防泄漏能力。

### 新增功能（Added）

#### 核心桥接与多模态
- **单容器直连架构**：底层复用 `muse-cli` Noise-XX WSS，Docker 多阶段构建（Node 22 编译前端 + `python:3.11-slim` + `ffmpeg`），数据持久化至 `./data`。
- **多通道与会话隔离**：支持 QQ（OneBot v11 正/反向 WebSocket，适配 NapCatQQ / Lagrange）与 Telegram Bot API 长轮询；管理员私聊直通 Muse 主对话，其余白名单用户与群聊自动隔离至独立侧边对话。
- **全能多模态**：支持双向图片与文件传输、OpenAI 兼容语音转写（STT）、内置免费 `edge-tts` 人声合成（`auto` 模式下“发语音才回语音”，Telegram 自动转码为 Ogg/Opus 原生语音条）。
- **内置 beUI Web 控制台**：提供浅色 / 深色 / 跟随系统主题、Token 鉴权、SSE 实时日志、Cookie 在线校验热更新、在线 Web 对话台、人工审批中心及完整的 `--mock` 模拟调试模式。

#### 主动推送转发与主动发送
- **防漏发上游监听**：新增 `poll_session_events()`，引入流式草稿安全游标保护（绝不越过未写完草稿），默认采用 `all_unhandled` 模式转发主对话与已绑定子对话中的所有未处理 Muse 助手消息（含主动提醒、定时任务、延迟回复及网页/App 端回复），并对经 MuseConnect 交付的正常回复自动去重。
- **零阻力目标解析与热配置**：SQLite 持久化推送策略，支持自由开关 QQ / Telegram、订阅任意私聊 / 群聊 / Telegram 论坛话题、无管理员时自动回退白名单或近期活跃聊天；Cookie 更新后即时唤醒监听。
- **IM `/push` 命令与 `/push` 控制台页**：支持 `/push here` 在任意私聊、群聊或话题内一键订阅，支持 `/push on|off|mode|test` 与 `GET/PUT /api/push/config`、`POST /api/push/send`（主动下发通知并回报逐目标结果）、`POST /api/push/poll-now`。

#### ACP v1 IDE 接入（对齐 `museai-acp`）
- **本地编码沙箱与 MCP 桥接**：完整实现 `local_coding` 模式下的 10 个本地沙箱工具（`list_files` / `read_file` / `search_files` / `glob_files` / `write_file` 写前必读 / `edit_file` 原子多编辑与 Unified Diff 预览 / `run_shell` / `shell_output` / `kill_shell` / `web_fetch` SSRF 防护并兼容 `198.18.0.0/15` TUN）、3 级审批策略（全局包安装强制确认）、流式 `<muse_tool>` 状态机解析、后台 Shell 进程树终止，以及 `mcp`（stdio / Streamable HTTP / SSE）客户端桥接。
- **记忆、压缩与双通道传输**：支持 `AGENTS.md`/`CLAUDE.md`/`MUSE.md` 与 `@file` 上下文、240k 字符自动压缩交接、原子 JSON 会话持久化与预热池；同时支持本机直连（`muse-connect acp`）与远程 Docker 桥接（`--remote` + `/api/acp/*`），附 `print-zed-config` / `print-codeg-config` / `acp-cleanup` CLI 与控制台「ACP 接入」（`/acp`）页。

#### 完整 Telegram 原生能力
- **分作用域命令同步**：启动自动（及 `/sync` / 控制台按钮）同步默认用户、群聊与管理员私聊的差异化命令菜单并开启原生菜单按钮。
- **表情反馈与表情审批**：自动以 `👀` → `👍` / `😢` 标记处理状态；支持接收 `message_reaction` 更新，管理员在审批卡片上点 `👍` / `👎` 或点击内联按钮即可完成审批并自动刷新卡片防重复点击。
- **排版、富媒体与话题**：支持 Markdown → Telegram HTML 安全转换（实体解析异常自动降级纯文本）、贴纸/GIF/视频入站、引用回复上下文注入、Forum Topics 话题独立会话绑定、持续 4 秒 `typing` 心跳，以及 `/chats` / `/info` / `/voice` 交互按钮。

#### 信息查询中心（`/info`）与严格代理管控
- **多维信息查询**：新增 `/info` 系列命令（`session`、`files`、`muse`、`tasks`、`goals`、`mail`、`connectors`、`activity`、`search`）与严格 RBAC 权限分级，配套 `/api/info/*` 接口与控制台「信息查询」（`/info`）页。
- **统一 ProxyManager 与仅走代理模式**：强制 `trust_env=False`，支持分服务独立代理、`NO_PROXY` 本地豁免、先测后存连通性探测与密码脱敏；开启 `PROXY_ONLY` 后外网请求缺代理即拦截，绝不回退直连暴露本机 IP。

### 修复（Fixed）
- 修复纯文本流式回复偶发卡顿等待 15 秒才落地的延迟问题（引入 1.5s 纯文本静默收口与 0.8s 尾随防抖刷新，仅在包含媒体事件时等待媒体静默窗口）。
- 修复部分账号未开通 Sentinel 审批服务返回 401/403 时，审批页误报「Muse Cookie 已失效或未配置」的问题。
- 修复主动消息监听在流式草稿尚未完成时游标提前越过导致消息丢失的问题。

### 文档与开源许可（Docs & License）
- 新增 MIT 开源许可（[LICENSE](./LICENSE)），精简重构 [README.md](./README.md) 并配备项目原生 SVG 视觉图与实机控制台截图。

[0.11.0]: https://github.com/znc15/MuseConnect/releases/tag/v0.11.0
[0.10.2]: https://github.com/znc15/MuseConnect/releases/tag/v0.10.2
[0.10.1]: https://github.com/znc15/MuseConnect/releases/tag/v0.10.1
[0.10.0]: https://github.com/znc15/MuseConnect/releases/tag/v0.10.0
[0.9.2]: https://github.com/znc15/MuseConnect/releases/tag/v0.9.2
[0.9.1]: https://github.com/znc15/MuseConnect/releases/tag/v0.9.1
[0.9.0]: https://github.com/znc15/MuseConnect/releases/tag/v0.9.0
[0.5.1]: https://github.com/znc15/MuseConnect/releases/tag/v0.5.1
[0.5.0]: https://github.com/znc15/MuseConnect/releases/tag/v0.5.0
[0.4.0]: https://github.com/znc15/MuseConnect/releases/tag/v0.4.0
