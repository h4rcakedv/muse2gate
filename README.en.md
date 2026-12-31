<p align="center"><img src="web/public/muse2gate-logo-tight.png" alt="muse2gate logo" width="140" /></p>

<h1 align="center">muse2gate</h1>

<p align="center">A self-hosted gateway connecting Muse to WhatsApp, Telegram, the web, and OpenAI- &amp; Anthropic-compatible APIs.</p>

<p align="center">
<a href="README.md">Bahasa Indonesia</a> | <a href="README.en.md">English</a>
</p>

<p align="center">
<img alt="Version 0.13.0" src="https://img.shields.io/badge/Version-0.13.0-7E172D.svg?style=flat-square" />
<img alt="MIT License" src="https://img.shields.io/badge/License-MIT-687A3A.svg?style=flat-square" />
<img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-7A1226.svg?style=flat-square" />
<img alt="Docker Compose" src="https://img.shields.io/badge/Docker-Compose-8F1D33.svg?style=flat-square" />
</p>

> [!WARNING]
> muse2gate is not an official Meta or Muse product and is not affiliated with Meta. This project accesses user account sessions through unofficial channels, may stop working if the protocol changes, and the use of accounts is entirely the responsibility of the account owner. Use it only for your own accounts and for personal use.

## What is muse2gate?

muse2gate runs a local service that connects a logged-in Muse account to several other interfaces:

<p align="center"><img src="assets/readme/flow.en.svg" alt="muse2gate flow: Muse account to muse2gate, then to WhatsApp, Telegram, web, API, and ACP" width="860" /></p>

In short, muse2gate is a bridge that makes Muse reachable from outside the Muse app. Muse from your own account still writes every reply; muse2gate only passes the messages along:

- **WhatsApp** through an official WhatsApp Cloud API business number, with messages arriving by webhook. To join groups or use your own number, run your own WhatsApp bot and let that bot call the muse2gate API. muse2gate itself never logs in to your personal WhatsApp number.
- **Telegram** through your own Telegram bot. People chat with the bot, Muse replies.
- **Discord, Slack, LINE, Feishu/Lark, DingTalk, WeCom, Matrix, and QQ** follow the same pattern, through each platform's official bot.
- **Web** with its own console and web chat.
- **API** for other apps that want to call Muse the way they call the OpenAI or Anthropic APIs, such as your own bot or an app that already speaks the OpenAI API.

## What it looks like

The console uses the Arsip palette, maroon and warm paper, with a dark mode too. These are mock-mode screenshots, not a real account. On desktop, the automatic approval settings with trusted rules per site, action, and chat. On the phone, the console home screen.

<p align="center">
<img src="assets/readme/konsol-desktop.png" alt="muse2gate console on desktop" width="640" />
<img src="assets/readme/konsol-hp.png" alt="muse2gate console on a phone" width="220" />
</p>

The web console is used to log in to your Muse account, configure account allocations, view activity and approvals, manage channels, access API, configure proxies, and update services. The default language for the console and the system is Indonesian. You can select English using the `ID | EN` button on the top bar and the login screen.

muse2gate is not an official Muse API, is not a multi-tenant public service, and is not a substitute for account security. Admin tokens, session cookies, databases, and session backups must be treated as login credentials.

## Features

- Multiple Muse accounts with routing by channel or API key.
- Web console in Indonesian and English, with light, dark, and system-follow themes.
- Web-based and multi-Muse group chats with `@` mentions, sequential relay, parallel mode, multiple rounds, and moderator summaries.
- 11 chat platforms: QQ OneBot v11, QQ Official bots, Telegram, Feishu/Lark, DingTalk, Discord, WeCom, Slack, Matrix, WhatsApp, and LINE.
- OpenAI-compatible Chat Completions and Responses APIs, an Anthropic-compatible Messages API, logical sessions, text file uploads, and client-executed tools.
- An ACP v1 bridge for supported IDEs, including local and remote Docker connections.
- Media, audio transcription, and text-to-speech from several providers.
- Approvals, activity, proactive push, information lookup, and redacted log exports.
- muse-auto-approve style automatic approval, straight from the server with no muse.ai tab open: YOLO mode approves every card, or trusted rules per site, action, and chat under Settings > Muse (empty = off). Checkout and purchase cards are never auto-approved.
- Outbound proxy per service and mode `PROXY_ONLY` to block external requests without a valid proxy.
- Online updates from the console when the updater overlay is enabled, with a backup created before the update.

The availability of each channel remains subject to credentials, platform permissions, and the status of the respective upstream services.

### Automatic approval

Approval cards from Muse normally need a manual click, which can stall long-running or scheduled tasks. In muse2gate, those cards can be approved straight from the server based on trusted rules you define yourself, with no muse.ai tab open.

Rules are set in the console under Settings > Muse, or through the `MUSE_AUTO_APPROVE_TRUSTED_SITES`, `MUSE_AUTO_APPROVE_TRUSTED_ACTIONS`, and `MUSE_AUTO_APPROVE_TRUSTED_CHATS` variables. Rules can be scoped per site, per action, or per chat. They are empty by default, so the feature stays off until you fill them in. Cards that match a rule are approved automatically and recorded in activity, while cards that do not match keep waiting for manual approval as usual.

One exception always applies: checkout and purchase cards are never auto-approved, including in YOLO mode. YOLO mode itself approves every other card, so only use it if you understand the risk.

## Requirements

Choose one of the following methods:

- Docker and Docker Compose v2, or
- Python 3.11+, Node.js 22+, `uv`, and Chrome or Edge for local browser login.

You'll also need your own Muse account. A domain and HTTPS are required if the console or webhook is exposed to the internet.

## Get started quickly with Docker

Clone the repository:

```bash
git clone https://github.com/h4rcakedv/muse2gate.git
cd muse2gate
cp .env.example .env
```

Replace `ADMIN_TOKEN` in `.env` with a strong random token. The language is already set to Indonesian by default:

```dotenv
MUSE2GATE_LANGUAGE=id
```

Build and run from the local source:

```bash
docker compose up -d --build
```

Open `http://127.0.0.1:8080/cookie`, log in with the admin token, then connect your Muse account. For FFmpeg audio/video transcoding, set `INSTALL_FFMPEG=true` before building, or use an `-ffmpeg` image tag once muse2gate images are published.

On Linux, a local installation script is also available after the repo is cloned:

```bash
bash install.sh --dir /opt/muse2gate --port 8080 --yes
```

Do not run an install script from a URL you have not inspected. Cloning it first and then running the local script is safer and easier to audit.

## Running from source

```bash
(cd web && npm ci && npm run build)
uv run --locked muse2gate run --host 127.0.0.1
```

The old command `muse-connect` remains available as a compatibility alias. For development without a genuine Muse account:

```bash
(cd web && npm ci && npm run build)
uv run --locked muse2gate run --mock --host 127.0.0.1 --port 8080
```

On Windows, `start-browser.cmd` builds the console and then runs the local service.

## Configuration

All example variables are in [`.env.example`](.env.example). The most important ones are:

| Variable | Function |
| --- | --- |
| `ADMIN_TOKEN` | Console and management API access token. Must be strong if the service is accessible from other networks. |
| `MUSE2GATE_LANGUAGE` | Default system language, `id` or `en`. |
| `API_KEYS` | Client keys for the `/v1` API, separated by commas, spaces, or new lines. |
| `MUSE_CONNECT_HOST` / `MUSE_CONNECT_PORT` | Backend listen address and port. The old name is retained for compatibility. |
| `MUSE_CONNECT_DATA_DIR` | Data, database, and session directory. Default `./data`. |
| `MUSE_BROWSER_LOGIN` | Browser login mode: `auto`, `cdp`, `embedded`, `chrome`, `edge`, `docker`, or `off`. |
| `PROXY_ENABLED` / `PROXY_ONLY` | Enables the outbound proxy and blocks external requests without a valid proxy. |
| `UPDATE_CHECK_REPO` | Release repository checked for updates; default `h4rcakedv/muse2gate`. |

Do not commit `.env`, cookies, tokens, session databases, or session backups. These files are equivalent to login credentials.

## Using the API

The OpenAI-compatible base URL is `http://127.0.0.1:8080/v1`. The Anthropic-compatible base URL is `http://127.0.0.1:8080` with the Messages endpoint under `/v1`. Available models include `muse-side`, `muse-main`, and `muse-ephemeral`.

```bash
curl http://127.0.0.1:8080/v1/chat/completions \
  -H "Authorization: Bearer $MUSE_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Accept-Language: en-US" \
  -d '{"model":"muse-side","messages":[{"role":"user","content":"Hello"}]}'
```

The API error-message language follows `X-Muse2Gate-Language`, then `Accept-Language`, then the system language. The error code, error type, parameters, and model ID do not change based on the language. Full guides are available in [`docs/API.en.md`](docs/API.en.md) and [`docs/API.md`](docs/API.md).

## Language and appearance

- The default system and console language is Indonesian.
- The language icon button `ID | EN` is available before and after logging in. Browser preferences are saved in `localStorage` with the key `muse2gate_language`.
- Changing the language will reload the page to ensure consistency in navigation labels, settings, toast messages, validation, date formatting, and number formatting. Unsaved chat drafts and setting changes may be lost when the language is changed.
- The system language for bots, channels, CLI, and requests without headers can be set with `MUSE2GATE_LANGUAGE` or the runtime `general.language` setting.
- The visual identity uses the Arsip Maroon palette: logo maroon `#7E172D` (`#7A1226`–`#8F1D33`), paper `#FAF6EF`, olive `#687A3A`, brass `#B98A2F`, and dark mode `#1B0F12`. Typography is Plus Jakarta Sans for the UI and JetBrains Mono for technical text.

## Security

- Run it as a self-hosted private service. Do not expose the console to the internet without a strong `ADMIN_TOKEN` and HTTPS/WSS.
- A Muse session cookie is equivalent to login credentials. Do not share cookies, `data/` databases, browser profiles, or session backups.
- Restrict network access to the console, webhooks, remote ACP, and the Docker updater socket.
- Check the bot and channel permissions. Chat platform tokens are secrets too.
- Use a trusted outbound proxy when necessary. Enable `PROXY_ONLY=true` only after the proxy route has been tested.
- Rotate tokens that have been posted in chats, logs, issues, or public forums.

## Backups, Restores, and Updates

Back up the entire data directory while the service is stopped, including the SQLite database and the Muse CLI session folder within it. Store the encrypted backup in a private location. To restore, stop the service, restore the data directory to the same location, check the file permissions, then restart the service and verify the account in the console.

Update from the source:

```bash
git pull
docker compose up -d --build
```

The `docker-compose.updater.yml` overlay enables one-click updates from the console via Watchtower. This overlay grants the updater container access to the Docker socket, so enable it only if you understand the risks and `UPDATE_WEBHOOK_SECRET` is set to a strong random token. Save a backup of your data and previous images/tags so you can roll back by restoring the tag and then rerunning Compose.

## Troubleshooting

- **Browser login failed:** Check the `MUSE_BROWSER_LOGIN` mode, Chrome/Edge or `muse-browser` container availability, and whether remote access requires HTTPS.
- **Account disconnected:** Sign the affected account in again from the console. Do not delete the data directory before creating a backup.
- **API 401/403:** check `API_KEYS`, header `Authorization` or `x-api-key`, and the account assignment for that key.
- **Proxy failure:** Test the proxy URL, check `NO_PROXY`, and temporarily disable `PROXY_ONLY` only in the local environment to distinguish routing issues from upstream issues.
- **Port is already in use:** change `MUSE_CONNECT_HOST_PORT` for Docker or `--port` for the CLI.
- **Viewing logs:** Use `docker compose logs -f muse-connect`. Redact tokens, cookies, and keys before sharing logs.

## Development

Main structure:

```text
src/muse_connect/   Python backend, channels, API, ACP, i18n
web/                React, Vite, and TypeScript console
tests/              backend tests
docs/               API guide and design notes
```

The internal Python package is still named `muse_connect`, and the old data path is retained so that existing sessions and databases remain accessible. The display name, the main CLI, and the repo use muse2gate.

```bash
uv run --locked pytest
uv run --locked ruff check src tests
(cd web && npm test && npm run typecheck && npm run build)
```

Translations must maintain the parity of Indonesian and English keys and placeholders. Do not translate model IDs, protocol command names, platform permission names, or technical identifiers. Legacy command aliases may be retained solely for backward compatibility.

---

<sub>Based on [MuseConnect](https://github.com/znc15/MuseConnect) by znc15 and contributors; see [LICENSE](LICENSE) and [`web/THIRD_PARTY.md`](web/THIRD_PARTY.md).</sub>
