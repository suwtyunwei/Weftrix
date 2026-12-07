<img src="frontend/public/logo.png" width="72" alt="Weftrix" />

## Weftrix Agent Platform

<p align="center">
  <a href="README.zh-CN.md">简体中文</a> · <strong>English</strong>
</p>

A self-hosted general-purpose agent platform built on DeepSeek Harness (DSH).

[**🚀 Quick Start**](#quick-start) · [**🧩 Core Capabilities**](#core-capabilities) · [**📖 Feature Guide**](#feature-guide) · [**🏗 Architecture**](#architecture) · [**🧪 Testing**](#testing)

![Version](https://img.shields.io/badge/version-v0.1.1-blue)

If Weftrix helps you, please click **Star** in the upper-right corner to support the project.

Weftrix brings DSH Agents from development experiments into team production: on top of the official DSH Runtime, Skills, Tools and MCP ecosystem, it provides a deployable workspace, enterprise knowledge base, identity and access control, admin console, audit governance and file delivery.

> **In one sentence:** DSH runs the Agent; Weftrix turns the Agent into a deployable, manageable product.

This repository contains the self-hosted edition of Weftrix: a Vue 3 workspace, a FastAPI backend and a DSH runtime adapter layer.

## Quick Start

With Docker Desktop (or Docker Engine + Docker Compose v2) installed:

```bash
docker compose up --build
```

Then open:

```
http://localhost:8080/
```

The default administrator account is `admin / admin123`. After the first login, you can change the password and configure models in Settings.

SQLite is used by default (persisted in the `aiops-data` volume) and works out of the box. For concurrent writes or centralized database operations, switch to MySQL as described in [Switching to MySQL](#switching-to-mysql-optional).

For the real DSH SDK runtime, the Docker image ships **Node.js 24 + global dsh CLI (`0.2.2-rc.5`)** out of the box. A manual install requires Node.js 24+ (dsh needs `>=24.9.0`) followed by `npm i -g @deepseek-ai/dsh@0.2.2-rc.5` (see [Installation](#installation-manual--development)). If the SDK is missing, the platform automatically falls back to the built-in local runtime and all features remain usable.

## Why Weftrix

Running an Agent demo and operating an Agent platform for a team are two very different things. Weftrix fills in the product and infrastructure layer around DSH, so you do not have to assemble authentication, knowledge base, administration, governance and delivery systems yourself.

- **Stay DSH-native.** Use the official DSH Runtime, Skills, Tools, MCP integrations and sub-agent capabilities directly, instead of switching to a fragmented private runtime.
- **Deploy a complete product.** Workspace, admin console, API, document processing, retrieval and infrastructure can start together.
- **Own your models and data.** Connect your own model services; application data, knowledge bases and runtime data stay in your own deployment.
- **Serve both users and administrators.** Employees get a usable workspace, while administrators can manage accounts, models, knowledge, capabilities, quotas and audit records.
- **Scale from a single machine to a team without a rewrite.** The same codebase grows from local development to team deployment.

If all you need is a low-level Agent Runtime, DSH may already be enough. When you need to turn it into a deployable product for real users, choose Weftrix.

## Core Capabilities

| Capability | What it does |
| --- | --- |
| DSH-native Agent runtime | Planning, tool calls, Skills, sub-agents and controlled execution; supports both SDK and local runtimes. |
| Multi-agent collaboration | A lead decomposes tasks, members execute in parallel, with a visualized task chain and synthesis node, plus member session replay. |
| Agent studio | Generate a runnable agent from one sentence, auto-match capabilities, and publish versions to API or web embed. |
| Memory and question suggestions | Long-term memory extraction, retrieval and isolation; suggested questions above the chat input generated from knowledge bases. |
| Enterprise knowledge and retrieval | Document and Q&A knowledge bases; retrieval hits are injected into context, and answers cite sources in messages. |
| Documents and multimodal input | Images and attachments in chat, document preview and parsing, SSE streaming output. |
| Skills, tools and MCP | Bind skills to Agent presets, configure MCP clients, and expose the platform itself as an MCP Server. |
| Automation and governance | Scheduled tasks, run trace replay, audit logs and fine-grained RBAC permissions. |
| Enterprise identity and administration | Local accounts, LDAP / OIDC single sign-on, SMS verification login, role and permission management. |
| Model and preset management | Multi-model configuration and connection testing; Presets compose prompts, tools, skills and knowledge bases online. |
| Content and file delivery | Reports, spreadsheets, code and other files land in the workspace for preview, download and review. |

## Feature Guide

The sections below follow the user journey; the page or endpoint for each capability is noted in parentheses.

### Chat workspace

- **Two assistant modes**: `Chat` is pure conversation — the runtime exposes no tools at all, so it is read-only by construction; `Agent` plans and calls tools (files, shell, SSH, knowledge base, plugins, MCP). When a write task is detected the platform suggests switching modes instead of waiting.
- **Three permission presets**: `readonly` / `workspace` / `full`. The runtime blocks file writes and command execution accordingly; with the SDK runtime they map to native dsh sandboxes (read-only / workspace-write / danger-full-access).
- **Multimodal input**: text, images and attachments (Word / Excel / PPT / PDF / text / CSV / archives); attachments are parsed into the context. Mixed text-and-image replies and follow-up questions are supported.
- **Per-turn switches**: thinking mode (show/hide reasoning), web search (off means no retrieval), stop generation, and re-run after switching modes.
- **Streaming and process visibility**: SSE pushes answers, reasoning and tool calls/results in real time; tool cards expand to show arguments and output, and `ask_user` asks the user through an interactive card (e.g. how to name a new file).
- **Session workspace**: each session can bind its own directory; artifacts can be browsed, previewed, downloaded and deleted, and writes never leave the session workspace.
- **Session management**: search, rename, archive and delete; inactive sessions can be auto-archived by policy.
- **Multi-turn task continuity**: each turn injects a structured task context (goal, completed, pending and recent tool results), reuses tool results across turns to avoid duplicate calls, and re-queries time-sensitive information (weather, stock prices) by time window.
- **Question suggestions**: guided questions appear above the input and can be toggled in Settings; sources are either knowledge-base rules or model generation, with 3–8 questions per day and a “refresh” action.

### Agent runtime

- **Dual runtime**: the local runtime (built-in OpenAI function-calling loop, fast first token, token-by-token streaming) and the SDK runtime (drives the official dsh CLI with native sandbox, skills and AGENTS.md context). Switch in Settings; it applies to the next turn.
- **Built-in tools**: files (`fs__list_files` / `read_file` / `write_file` / `mkdir` / `delete_file`), Office (create/modify Word and Excel, create PPT, read docx/xlsx/pptx), shell (`shell__exec`), SSH (`ssh__exec`) and user prompts (`ask_user`).
- **Tool assembly**: built-in tool plugins, third-party plugin tools and MCP tools are exposed according to the active Preset. Under the SDK runtime a bridge registers platform tools into dsh so both runtimes behave the same.
- **Context continuity**: SDK child processes stay alive keyed by session × config fingerprint; after a rebuild the platform injects recent history so the model does not “forget”. Old history is skipped when the persona changed.
- **Graceful fallback**: if the SDK cold start times out or the channel breaks, the current turn falls back to the local runtime with a notice instead of failing.

### Agent studio

- **One-sentence generation**: describe the need (optionally uploading Word / PDF / text references) and the platform auto-detects required capabilities, matching models, MCP servers, plugins, skills and knowledge bases. A one-line confirmation precedes generation, generation can be cancelled at any time, and missing capabilities are surfaced without aborting.
- **Configuration workbench**: conversational editing with real-time prompt/tool conflict detection and a companion sandbox for trial runs before saving; the system prompt supports one-click fullscreen editing.
- **Publish and integrate**: create version snapshots, roll back or canary-release, and expose the agent through API calls (Python / JavaScript / Java / Go samples with a streaming switch) or web embed, with appearance settings, rate limiting, runtime guards and call statistics including a 7-day trend with token details.
- **Experience page**: a standalone immersive chat page with left/right message alignment, streaming reasoning display, and full recovery of conversation and reasoning after a refresh.
- **Run permissions**: read-only / workspace-write / full access plus an “allow web search” switch, so weather and other live queries work even in workspace mode.
- **Preset origin**: studio-generated presets carry an origin label, can be filtered on the Presets page, and are hidden from the chat preset dropdown by default.

### Multi-agent collaboration

- **Triggers**: a global switch, either command-based (messages starting with `/team` or `/agent-teams`) or always on.
- **Orchestration**: the lead decomposes the goal, generates tasks and dependencies, members run in parallel, then results are synthesized. Member count, parallelism, task count and timeouts are configurable.
- **Quality gate**: teams of three or more follow a five-phase flow — analysis → implementation → verification → review → integration; `fast` mode skips the planning model to cut latency.
- **Observability**: the board shows the task chain, dependency graph, member status and outputs, and each member session can be replayed.

### Knowledge and retrieval

- **Own knowledge bases**: document or Q&A type. Documents come from uploads or web pages, are parsed, chunked, vectorized (Weaviate) and stored; Q&A bases store question-answer pairs recalled by question semantics.
- **Parsing and chunking**: parser engines auto / built-in / deep (PyMuPDF), with per-file-type routing. Chunking supports recursive separators or fixed length, with size, overlap and separator priority. Optional multimodal mode uses a vision model to describe embedded images and index those descriptions.
- **Third-party knowledge bases**: keep multiple RAGFlow / Dify / WeKnora connections, each with its own URL, key, dataset, top-k, score threshold and timeout; a preset binds one dataset precisely.
- **Retrieval and citations**: agents call `kb_search`; with citations enabled answers must mark sources, which are stored and shown in messages. Retrieval is recorded in run traces.
- **Maintenance**: documents can be re-parsed (rebuilding chunks and the vector index) or deleted; per-KB defaults can be overridden on upload to compare retrieval quality.

### Model management

- **Many providers**: DeepSeek official and account routes plus any OpenAI-compatible endpoint (DashScope, Volcengine Ark, self-hosted vLLM, …), configuring `provider` / `model` / `base_url` / `api_key` / `reasoning_effort` / `max_tokens`.
- **Connection test and activation**: test connectivity before saving; the active model is the global default, while sessions and scheduled tasks may override it.
- **Auto routing**: image/video intent goes to multimodal models, complex reasoning to strong models, ordinary requests to fast models, and everything falls back to the active model — with the routing reason returned alongside the run.
- **Usage**: token usage by today, range and model; today's usage is shown in the chat sidebar.

### Agent presets

- **One preset = one behaviour set**: system prompt + scenario mode (standard / aiops / creator / plugin / coding) + allowed MCP servers, plugins and skills.
- **Knowledge and citations**: bind one KB dataset and decide whether answers must cite sources; without a binding, `kb_search` refuses to retrieve so the model cannot hallucinate sources.
- **Scope**: one preset is globally active by default; sessions, scheduled tasks and team members can override it.

### Skills and plugins

- **Skills**: carry only “how to do it” instructions (triggers, steps, output requirements). Create them manually or upload a zip package; a disabled skill is not injected even if still bound. Unlike plugins, skills apply in both Chat and Agent modes.
- **Plugins**: prompt plugins append instructions; tool plugins declare HTTP tools invoked as `plugin__<key>__<tool>`. Sources include built-in, self-developed, uploaded and marketplace installs.
- **Built-in plugins**: platform info, platform configuration, platform operations, multi-agent collaboration, knowledge base, web search and Chat/Agent mode detection.
- **UI extensions**: plugins can declare frontend routes and settings tabs that the platform aggregates into navigation; the dsh Web GUI can also be hosted by the platform to render dsh client extensions.

### MCP integration

- **MCP clients**: `stdio` (command / args / env / cwd) and `streamable-http` (url / headers) transports, with tool-call timeout and startup-failure policy. Saving regenerates dsh patches that hot-load on the next turn — no restart required.
- **Tool aggregation**: list tools from one server or all enabled servers in real time; one failing server does not block the others.
- **MCP server**: the platform itself exposes 30 read-only tools over streamable-http (see [MCP server](#mcp-server)), with optional token auth and tool lists filtered by token scope.

### Automation

- **Scheduled tasks**: daily at a fixed time, fixed interval or one-off, with an optional validity date. Tasks can bind a model, preset and skills; the latest status, result and session are kept, and tasks can be paused or resumed.
- **Background maintenance**: session archiving, memory extraction and audit writes run asynchronously and never block chat.

### Identity and permissions

- **Sign-in options**: local accounts, LDAP, OIDC single sign-on and SMS codes (Alibaba Cloud / Huawei Cloud / custom webhook / local debug).
- **RBAC**: roles + permission codes + route mapping across 8 modules and 35 permissions; every business endpoint must be granted explicitly, otherwise it is denied.
- **Personal access tokens**: users create their own tokens, scoped to a subset of their permissions, with expiry and revocation. Tokens serve both the Open Platform API and the MCP server; effective permissions = account permissions ∩ token scope.

#### Permission model

| Concept | Description |
| --- | --- |
| Permission code | `<module>.<action>`, where the action is `read` (view) or `manage` (create / update / delete / run) |
| Resource-scoped grant | `<module>.<action>:<resource id>` to grant access to a single Agent preset or knowledge base |
| Role | A set of permission codes; a user may hold several roles and gets the **union** of their permissions |
| Superuser | Built-in role holding the wildcard `*`; bypasses all checks and cannot be modified |
| Manage implies read | For presets, skills and knowledge bases, `manage` also grants viewing (including resource-scoped grants) |

Resource-level grants currently cover `presets.read/manage:<preset_id>` and `knowledge_base.read/manage:<kb_id>`: list endpoints return only granted resources, ID-based access validates ownership, and creating a resource still requires the module-level `manage` permission.

#### Enforcement rules

| Scenario | Rule |
| --- | --- |
| Read endpoints (GET / HEAD / OPTIONS) | Requires the module's `.read` |
| Write endpoints (POST / PUT / DELETE) | Requires the module's `.manage` |
| Unregistered `/api` endpoint | Denied by default (403) — least-privilege for newly added routes |
| Public endpoints | Login and SMS, health check, API docs, internal bridge protected by Bridge-Token |
| Personal access token | Effective permissions = account permissions ∩ token scope; a token can only declare permissions its owner already holds |
| Not signed in / invalid token | 401 |
| Signed in without permission | 403 with the missing permission code |

The permission catalog (`GET /api/rbac/permissions`) and grantable resources (`GET /api/rbac/resources`) are served by the backend; the role editor renders its checkboxes from them.

#### Permission catalog

| Module | Codes | Capabilities |
| --- | --- | --- |
| Sessions & chat | `sessions.read` / `sessions.manage` | Session list, history and archive previews; rename, archive and delete sessions |
| | `chat.run` / `chat.agent` | Create sessions, send messages, run tools, watch streams; use Agent mode |
| | `files.read` | Access uploaded images, PDFs and other attachments |
| Runs & usage | `traces.read` / `usage.read` | Run traces and tool call chains; token usage and cost |
| | `workspace.read` / `workspace.manage` | Browse and preview the workspace; switch workspaces, upload and delete files |
| Scheduled tasks | `schedules.read` / `schedules.manage` | View tasks and results; create, edit, pause, run and delete tasks |
| Models & presets | `models.read` / `models.manage` | View model configs; add, update, delete and activate models |
| | `presets.read` / `presets.manage` | View / manage Agent presets, optionally scoped to a preset |
| | `skills.read` / `skills.manage` | View / manage skills and bind them to presets |
| Memory | `memory.read` / `memory.manage` | View personal long-term memory; add, delete entries and change settings |
| | `memory.admin` / `memory.team` | Change platform-level memory policy and review/archive others' memories; read and write team-shared memory |
| Integrations | `mcp.read` / `mcp.manage` | View / manage MCP client and server configuration |
| | `plugins.read` / `plugins.manage` | View / install, enable, test and delete plugins, including runtime and dsh upgrades |
| | `agent_teams.read` / `agent_teams.manage` | View multi-Agent status; enable collaboration and configure team roles |
| | `knowledge_base.read` / `knowledge_base.manage` | Third-party and built-in knowledge bases, optionally scoped to a knowledge base |
| Security & access | `ldap.manage` / `oidc.manage` / `sms.manage` | LDAP directory, OIDC single sign-on and SMS channel settings |
| | `rbac.manage` | Roles, user grants and permission catalog |
| | `audit.read` | Platform-wide usage and access audit records |
| Platform | `openapi.read` | OpenAPI capability catalog |

#### Built-in roles

| Role | Default permissions | Notes |
| --- | --- | --- |
| Superuser | `*` | Every permission; cannot be deleted or modified |
| Operator | Sessions and chat, attachments, traces / usage / workspace, memory, model / preset / skill read, MCP / plugin read, API catalog, audit read | Day-to-day operations; editable but cannot be renamed or deleted |
| Read-only guest | Session read, attachments, traces / usage / workspace, memory, model / preset / skill read, MCP / plugin read | Read-only; editable but cannot be renamed or deleted |

On upgrade, the platform automatically backfills read-only baseline permissions for newly governed modules on built-in roles, so existing users are not unexpectedly denied; custom roles and resource-scoped grants are untouched.

### Observability and governance

- **Run traces**: model calls, tool calls, retrieval and collaboration events with type filters and timeline replay — so you can see why an answer was produced.
- **Audit logs**: an HTTP middleware records module, action, result, latency, IP and user agent asynchronously, with filtering by user and module.
- **Long-term memory and Memory Center**: per-user preferences, facts and instructions, auto-extracted or maintained manually and isolated by personal / agent-only / team-shared scope; the number injected per turn is configurable. Memory Center provides an overview, retrieval debugging, memory review and version history, and disabling it restores the behaviour of a memory-less platform.
- **Health check**: `/api/health` reports status, SDK availability and runtime mode, ready for monitoring probes.

### Platform administration

- **Runtime settings**: switch between local and SDK runtimes and inspect dsh versions, component availability and the capability matrix.
- **dsh upgrade**: view current dsh CLI / SDK / runtime versions and upgrade; version caches are invalidated afterwards.
- **Web search**: prefer dsh built-in search (server-side search or Search API by model route) and fall back to the platform's own search-engine configuration when unavailable.
- **Open platform**: API catalog, Swagger docs and OpenAPI spec (see [Open Platform API](#open-platform-api)); combine with personal access tokens for integration.
- **Data and backup**: SQLite or MySQL; knowledge files, attachments, workspaces and dsh data live in persistent directories or volumes, so backing up the volume is enough to migrate.

## Screenshots

All screenshots are taken from a real running instance.

### Login console

The positioning — “让智能成为基础设施 / Intelligence as infrastructure” — on the left, a live runtime topology (models, tools, sandbox, workspace) in the middle, and password, SMS-code and LDAP sign-in on the right.

![Login console](docs/images/screenshots/01-login.png)

### Chat workspace

Switch workspace, mode and model from the top; the left rail aggregates conversation history, run traces, scheduled tasks, multi-agent collaboration, audit logs and daily token usage; replies show the tool execution timeline and generated artifact cards inline.

![Chat workspace](docs/images/screenshots/02-chat-workspace.png)

### Image generation

Describe what you want in the chat — e.g. “帮我生成一张海边的图片 / generate a seaside photo” — and the image is generated and shown inline in the reply, with mixed text-and-image content and follow-up questions, no switching to another tool.

![Image generation](docs/images/screenshots/03-image-generation.png)

### Artifact preview

Word / Excel / PPT files generated in a conversation open in the built-in previewer — for example this monthly report with key findings and R&D progress details.

![Artifact preview](docs/images/screenshots/04-artifact-preview.png)

### Agent studio generation

Describe the need in one sentence and the platform matches models, MCP servers, plugins, skills and knowledge bases to generate a runnable agent, with reference-file upload, pre-generation confirmation and cancellation.

![Agent studio](docs/images/screenshots/08-agent-studio.png)

### Agent generation

Generation streams four stages — parse the need, match capabilities, generate configuration and validate it — and can be cancelled at any time; the platform completes capabilities and configuration automatically while keeping manual adjustments available.

![Agent generation](docs/images/screenshots/11-agent-generation.png)

### Agent created

When generation finishes, the page shows the agent name, origin and capability tags, with direct entry to the experience page, publishing and integration, or “My agents”.

![Agent created](docs/images/screenshots/12-agent-created.png)

### Agent publishing and integration

Generated agents can be versioned and canary-released, then exposed via API or web embed, with multi-language samples, key management, rate limiting, runtime guards and call statistics.

![Agent publishing](docs/images/screenshots/09-agent-publish.png)

### Question suggestions

Under Settings → Agent Settings → Question Suggestions, generate guided questions from a knowledge base or model, configure the daily count, and show them above the chat input.

![Question suggestions](docs/images/screenshots/10-question-suggestions.png)

### Open Platform API

Settings → Open Platform API groups every REST endpoint by module (currently **221 endpoints across 30 modules**, growing with each release), with path search, copy-as-cURL and links to the online API docs.

| Entry | URL | Notes |
| --- | --- | --- |
| Capability catalog | `GET /api/openapi/catalog` | Method, path, summary and auth requirement per module |
| Swagger UI | `http://<server-ip>:<port>/docs` | Try every endpoint online |
| OpenAPI spec | `http://<server-ip>:<port>/openapi.json` | Import into Postman or generate an SDK |

All endpoints except `/api/auth/login` and `/api/health` require `Authorization: Bearer <token>`. Create tokens under Profile → Access Tokens, optionally scoped and time-limited.

![Open Platform API](docs/images/screenshots/05-openapi.png)

### MCP server

The platform is also a standard MCP server (streamable-http) at `http://<server-ip>:<port>/platform/mcp` with **30 read-only tools**. Claude Desktop, Cursor and other clients just paste the JSON config; Settings → MCP Server lets you toggle token auth and run a one-click connection test.

| Group | Tools |
| --- | --- |
| Platform status | `platform_info`, `platform_health` |
| Sessions & traces | `list_sessions`, `get_session_messages`, `search_messages`, `list_traces` |
| Presets & models | `list_presets`, `list_model_configs` |
| Usage | `usage_summary` |
| Multi-agent teams | `agent_teams_status`, `agent_teams_list_teams`, `agent_teams_team_detail`, `agent_teams_plan` |
| Knowledge base | `kb_status`, `kb_search`, `kb_list_datasets`, `list_own_knowledge_bases`, `list_kb_documents` |
| MCP clients | `list_mcp_servers`, `list_mcp_tools` |
| Plugins & workspace | `list_plugins`, `list_workspace_files`, `read_workspace_file` |
| Audit & accounts | `list_audit_logs`, `list_users`, `list_roles`, `list_memories` |
| Search & routing | `web_search`, `web_search_status`, `chat_mode_guard` |

The multi-agent tools now expose the 0.1.1 capabilities: `agent_teams_status` returns the task-level routing strategy, model failover settings and per-member model/preset bindings; `agent_teams_plan` returns the expected model and `preset_id` for each member; team lists and details include the captain model, routing strategy, failover state and member-level failover traces.

Client config example (omit `headers` when auth is off):

```json
{
  "mcpServers": {
    "weftrix": {
      "type": "streamable-http",
      "url": "http://<server-ip>:<port>/platform/mcp",
      "headers": { "Authorization": "Bearer <access-token>" }
    }
  }
}
```

> Only read-only capabilities are exposed; writes still go through the UI with the proper permissions. With auth enabled, tokens can be passed via `Authorization: Bearer`, `X-MCP-Token` or `?token=`, and the tool list is filtered by the token's scopes.

![MCP server](docs/images/screenshots/06-mcp-server.png)

## Runtime Modes

Agent mode is driven by the platform runtime. Switch it in **Settings → Platform Configuration → Runtime**; it takes effect on the next turn.

| Mode | Characteristics | Best for |
| --- | --- | --- |
| Local runtime (default) | Built-in agent loop: faster first token and token-by-token streaming; no DSH skills or native sandbox. | Daily chat and quick validation |
| SDK runtime | Most complete: built-in sandbox, skill system and AGENTS.md context; each turn takes longer and returns as a whole. | Native DSH capabilities, skills and sandbox |

> The local runtime does not need dsh; the SDK runtime requires system Node.js 24+ (dsh needs `>=24.9.0`) and a global dsh CLI. The Docker image bundles both; for manual installs see [Installation](#installation-manual--development).

## Architecture

```mermaid
flowchart LR
    U[Web workspace] --> G[FastAPI backend]
    G --> R[DSH runtime facade]
    R --> S[SDK runtime dsh CLI]
    R --> L[Local runtime]
    S --> M[MCP bridge / built-in tools]
    L --> M
    G --> DB[(SQLite / MySQL)]
    G --> P[Platform MCP Server]
```

- **Frontend**: Vue 3 + TypeScript + Vite + Element Plus. It calls the backend only through REST + SSE and never connects to dsh directly.
- **Backend**: FastAPI + SQLAlchemy. It exclusively owns the DSH runtime, MCP management, traces and permission persistence.
- **Runtime facade**: exposes an interface aligned with the official SDK upward, and selects the SDK or local runtime downward based on settings.
- **MCP**: client configuration is automatically rendered as a dsh patch; `/platform/mcp` also exposes platform capabilities as an MCP Server.

## Deployment and Operations

### Requirements

| Component | Requirement | Notes |
| --- | --- | --- |
| Python | 3.11+ | Runs the backend |
| Model API | At least one | Any OpenAI-compatible endpoint |
| Node.js | 24+ | Required by the SDK runtime (dsh needs `>=24.9.0`) and frontend builds; bundled in the Docker image, install it yourself for manual deployments |
| Docker | Engine + Compose v2 | Required for one-click deployment (checked by the script) |

### dsh compatibility

The combinations below are the defaults this platform is compatible with and has been verified against (pip installs the SDK and the bundled CLI; the global dsh CLI is preinstalled in the Docker image — manual deployments must run `npm i -g` as shown in Installation):

| Component | Version | Notes |
| --- | --- | --- |
| dsh CLI | `0.2.2-rc.5` / `0.2.2-rc.2` | The Docker image installs the global npm `0.2.2-rc.5` (takes PATH priority) and keeps the pip-bundled `0.2.2-rc.2` as a fallback; manual deployments run `npm i -g @deepseek-ai/dsh@0.2.2-rc.5` |
| deepseek-harness SDK | `0.2.2rc2` | `requirements.txt` requires `>=0.2.1rc2`; `0.2.2rc2` is the verified default |
| deepseek-harness-runtime-bin | `0.2.2rc2` | Pulled in by the SDK dependency; keep it in lockstep with the SDK |

> dsh built-in web search requires CLI `>= 0.2.2-rc.5`. The Docker image bundles `0.2.2-rc.5`, so it works out of the box; manual deployments should upgrade the global dsh as shown in Installation.

> ⚠️ dsh and the dsh SDK are currently **pre-release (rc) versions in a testing phase**: APIs and behavior may still change, so avoid using them in critical production without validation. Test upgrades in a staging environment first and pin both the SDK and runtime-bin versions (see the pin command below). The local runtime is not affected by these versions.

### One-click Deployment (Docker Compose, recommended for servers)

`deploy/deploy.sh` handles everything: code sync → `.env` generation (random secret key and admin password) → port conflict fallback → image build → backend / frontend / Weaviate startup → health check → login and runtime self-check. The image ships **Node.js 24, dsh CLI and the SDK**, so the local and SDK runtimes share one image — switching is just a flag, with no npm / Node needed on the host.

```bash
# Default: local runtime, web port 8080 (falls back automatically if busy)
sudo bash deploy/deploy.sh

# SDK runtime (the image bundles Node.js + dsh CLI; nothing to install on the host)
sudo bash deploy/deploy.sh --runtime sdk

# Custom deployment directory and port
sudo bash deploy/deploy.sh --dir /data/local/weftrix --web-port 8082 --runtime sdk
```

| Flag | Description | Default |
| --- | --- | --- |
| `--runtime local\|sdk\|auto` | Runtime mode (persisted to the database, effective immediately) | `local` |
| `--dir PATH` | Deployment directory; sources are synced here | `/data/local/weftrix` |
| `--web-port PORT` | Public web port | `8080` |
| `--backend-port PORT` | Public backend port | `8000` |
| `--admin-user NAME` | Initial admin account | `admin` |
| `--admin-password PASS` | Initial admin password | random 16 chars |
| `--mysql` | Use MySQL instead of the built-in SQLite | off |
| `--no-build` | Skip the image build, just start | off |

When it finishes, the script prints the access URL, admin credentials and dsh component versions. Re-running is safe: secrets and passwords in `.env` are preserved and the `weftrix_aiops-data` volume is kept; if `--runtime` is omitted, the previous mode is reused.

Common operations (run inside the deployment directory):

```bash
docker compose ps                     # container status
docker compose logs -f backend        # backend logs
docker compose restart backend        # restart the backend
docker compose down                   # stop (data kept)
bash deploy/deploy.sh --runtime sdk   # switch runtime and redeploy
```

### Installation (manual / development)

The commands below are the install script. Pick one runtime mode; the only difference is whether dsh is installed.

#### Option 1: Local runtime (no dsh, fastest way to get running)

The local runtime is the platform's built-in agent loop (OpenAI function calling + platform tool registry). It does not need dsh, the SDK, or Node.

```bash
# 1. Backend dependencies
cd backend
python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Start the backend (http://127.0.0.1:8000)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Start the frontend in another terminal (http://localhost:5173)
cd frontend
npm install
npm run dev
```

Then sign in with `admin / admin123`, add a model under Settings → Models, and choose **Local runtime** under Settings → Platform → Runtime.

> `requirements.txt` also installs the dsh SDK, but the local runtime never loads it, so it does no harm.
> To skip it entirely, remove the `deepseek-harness-sdk` line before installing; without the SDK the backend automatically falls back to the local runtime and says so in the startup log.

#### Option 2: SDK runtime (requires Node.js + global dsh CLI)

The SDK runtime drives the official dsh CLI and therefore needs **Node.js 24+** (dsh `0.2.2-rc.5` requires `>=24.9.0`) plus a globally installed `@deepseek-ai/dsh`. The script below installs Node, dsh and the backend dependencies in order. The Docker image already bundles all of them, so this is only needed for manual deployments. The verified default combo is **dsh CLI `0.2.2-rc.5` (global npm) + SDK `0.2.2rc2`** (both pre-release, testing-phase versions; see “dsh compatibility” above):

| Component / pip package | Purpose |
| --- | --- |
| Node.js 24+ | Runtime for the dsh CLI; required by the SDK runtime (dsh needs `>=24.9.0`) |
| `@deepseek-ai/dsh` (global npm) | The dsh CLI itself, used by the SDK runtime, plugin market and online upgrades |
| `deepseek-harness-sdk` | Python SDK: sessions, event stream, patch injection |
| `deepseek-harness-runtime-bin` | Bundled CLI and node_modules, used as a fallback when the npm CLI is missing |

```bash
# 1. Install Node.js 24+ (skip if already installed)
# Ubuntu / Debian
curl -fsSL https://deb.nodesource.com/setup_24.x | sudo bash -
sudo apt-get install -y nodejs
# macOS: brew install node@24
# Windows: install Node.js 24 LTS (https://nodejs.org/)

# 2. Install the global dsh CLI (pinned to the verified version)
sudo npm i -g @deepseek-ai/dsh@0.2.2-rc.5

# 3. Backend dependencies (installs the SDK and bundled CLI)
cd backend
python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 4. Verify (node and dsh must both print a version; dsh should be 0.2.2-rc.5)
node --version && dsh --version
python -c "import importlib.metadata as m; print(m.version('deepseek-harness-sdk'), m.version('deepseek-harness-runtime-bin'))"

# 5. Start the backend and frontend as above
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> Settings → Platform capability shows `dsh CLI / Python SDK / Node.js`. If any of them is missing, the SDK runtime is unavailable; complete the steps above and restart the backend.

The local runtime is the default, so no extra step is needed; switch to **SDK runtime** under Settings → Platform → Runtime when you need native dsh capabilities. The first turn starts dsh, so cold start is slower than the local runtime — this is expected.

For production, pin the versions instead of relying on `>=`:

```bash
sudo npm i -g @deepseek-ai/dsh@0.2.2-rc.5
pip install "deepseek-harness-sdk==0.2.2rc2" "deepseek-harness-runtime-bin==0.2.2rc2"
```

Troubleshooting:

- Settings → Platform → Capabilities shows `dsh CLI / Python SDK / Node.js`. If you see “Node.js not installed” or the SDK runtime is unavailable, install Node.js 24+ and the global dsh as in Option 2 and restart the backend; for Docker deployments rebuild the image without `--no-build` (it bundles all components).

- Settings → Platform → Runtime shows `sdk_available` (installed?) and `sdk_usable` (healthy?). `sdk_usable=false` means the last start failed and the runtime is cooling down; switch to SDK once to retry.
- If the SDK fails to start, the platform falls back to the local runtime for that turn, so the conversation continues.
- `DSH_HOME` (profiles / patches) defaults to `data/dsh_home` and can be overridden with `AIOPS_DSH_HOME`.

### Common Entry Points

| Entry | Default URL | Purpose |
| --- | --- | --- |
| Workspace | http://localhost:5173/chat | Chat, attachments, multi-agent collaboration |
| Session history | http://localhost:5173/history | Session search and archiving |
| Run traces | http://localhost:5173/traces | Live traces and replay |
| Collaboration board | http://localhost:5173/agent-teams | Team runs and member sessions |
| Scheduled tasks | http://localhost:5173/scheduled-tasks | Recurring tasks and results |
| System audit | http://localhost:5173/audit | Operation audit records |

### Configuration

All backend settings can be overridden with `AIOPS_`-prefixed environment variables:

| Variable | Description | Default |
| --- | --- | --- |
| `AIOPS_DATA_DIR` | Data root directory | `data/` |
| `AIOPS_DATABASE_URL` | Database connection string (SQLite / MySQL) | `sqlite:///data/aiops.db` |
| `AIOPS_DSH_HOME` | dsh runtime home (patches / profiles) | `data/dsh_home` |
| `AIOPS_WORKSPACE` | Agent workspace root | Project root |
| `AIOPS_DSH_RUNTIME_MODE` | `sdk` / `local` / `auto` | `local` |
| `AIOPS_ADMIN_USER` | Initial administrator account | `admin` |
| `AIOPS_ADMIN_PASSWORD` | Initial administrator password | `admin123` |
| `AIOPS_SECRET_KEY` | JWT signing key; must be overridden in production | Development key |

### Switching to MySQL (Optional)

SQLite is the default and requires no configuration. Switch to MySQL 8.0+ when you need concurrent writes, centralized backups or unified database operations. Choose one of the two options below.

> The legacy `docker-compose` command works as well; replace `docker compose` with `docker-compose`.

#### Option 1: One command with Docker Compose

```bash
# First start: build images, create the mysql-data volume and the aiops database
docker compose -f docker-compose.yml -f docker-compose.mysql.yml up -d --build
```

Optional credentials (recommended in production, put them in a `.env` file next to the compose file):

```dotenv
MYSQL_PASSWORD=change-me
MYSQL_ROOT_PASSWORD=change-root-me
```

- The override file sets the backend DSN to `mysql+pymysql://aiops:<password>@mysql:3306/aiops?charset=utf8mb4`;
- Data is persisted in the `mysql-data` volume; `down -v` deletes the database as well;
- Without `-f docker-compose.mysql.yml`, the stack keeps using SQLite (the minimal setup).

#### Option 2: Use an existing MySQL (local or cloud)

1) Create the database and account (utf8mb4 is required):

```sql
CREATE DATABASE aiops CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'aiops'@'%' IDENTIFIED BY 'your-password';
GRANT ALL PRIVILEGES ON aiops.* TO 'aiops'@'%';
FLUSH PRIVILEGES;
```

2) Start the backend with an overridden connection string:

```bash
export AIOPS_DATABASE_URL='mysql+pymysql://aiops:your-password@127.0.0.1:3306/aiops?charset=utf8mb4'
cd backend && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Windows PowerShell:

```powershell
$env:AIOPS_DATABASE_URL='mysql+pymysql://aiops:your-password@127.0.0.1:3306/aiops?charset=utf8mb4'
cd backend; python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

#### What happens on startup

- Tables are created automatically (`create_all`) and existing databases get missing columns and indexes added idempotently;
- The administrator, roles and default Presets are seeded;
- The connection pool uses `pool_pre_ping` and `pool_recycle=3600` to survive MySQL idle timeouts.

#### Verify

```bash
curl http://127.0.0.1:8000/api/health   # {"status":"ok",...}
```

Open the workspace (http://localhost:8080/ for Docker, http://localhost:5173/ for local development), sign in with `admin / admin123` and create a session.

#### Notes

- MySQL 8.0+ only; URL-encode passwords containing `@ : / ?` and similar characters;
- `cryptography` is already listed in `backend/requirements.txt` for MySQL 8 `caching_sha2_password` authentication;
- Switching from SQLite does not migrate existing data automatically (the new database starts empty). To keep data, export it from the old instance (API / scripts) and import it into MySQL;
- To switch back to SQLite, restore the default `AIOPS_DATABASE_URL` and restart.

## Repository Layout

| Path | Component |
| --- | --- |
| `frontend/` | Vue 3 workspace (chat, settings, traces, collaboration board) |
| `backend/` | FastAPI API, DSH runtime adapter, MCP bridge and persistence |
| `backend/app/mcp_server/` | The platform's own MCP Server |
| `deploy/` | Kubernetes deployment manifests |
| `scripts/` | Smoke and operations scripts |
| `docs/` | Design and refactoring documents |
| `data/` | Runtime data (database, dsh home, workspace); not committed |

## Testing

```bash
# Backend
cd backend && python -m pytest -q

# Frontend
cd frontend && npm run typecheck && npx eslint src
cd frontend && npx vitest run
```

## Contributing and Support

Issues and improvement suggestions are welcome. When reporting, include reproducible steps, expected results and actual results. For runtime-related issues, state whether you use the SDK or local runtime and attach relevant logs.

- Usage questions about chat, knowledge bases or collaboration: include the session or trace ID
- Deployment and configuration questions: include environment variables, deployment method (Docker / local / K8s) and version
- Security issues: do not disclose sensitive information publicly; contact the maintainers privately

### Follow us on WeChat

Scan the QR code to follow our WeChat official account **DevOps运维民工** for project updates and usage discussions.

![DevOps运维民工 on WeChat](docs/images/screenshots/07-wechat-official-account.png)
