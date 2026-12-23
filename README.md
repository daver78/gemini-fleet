# gemini-fleet

Multi-account, multi-resource Google AI Ultra coding & compute fleet orchestrator with a **Single-Tab Dark Telemetry Dashboard**, **100% zero-tab direct GraphQL / `batchexecute` control**, **simultaneous multi-lane LLM dispatch**, and a **strict zero-standby Google Colab High-Mem compute farm**.

---

## Overview

`gemini-fleet` turns one or more Google AI Ultra accounts into a coordinated, high-throughput autonomous coding and cloud-compute fleet — without browser tab sprawl, manual clicking, focus stealing, idle Colab billing, or cross-agent collisions.

```text
                       ┌───────────────────────────────────────────────┐
                       │      Single Attached Chrome Tab (u/0/app)     │
                       │  CSP Trusted-Types Fleet Control Panel (UI)   │
                       │  · Lane A Account Quotas + Pool Sizing (<=15) │
                       │  · Lane B1/B2 & Colab Telemetry + Setup Gaps  │
                       │  · LLM Workers  ───── divider ─────  Compute  │
                       └───────────────────────┬───────────────────────┘
                                               │ Same-origin GraphQL & batchexecute
              ┌────────────────────────────────┼────────────────────────────────┐
              ▼                                ▼                                ▼
┌───────────────────────────┐    ┌───────────────────────────┐    ┌───────────────────────────┐
│   LANE A (ALWAYS ON)      │    │ LANE B (PARALLEL w/ A)    │    │ COMPUTE OFFLOAD (NON-PMU) │
│   Gemini Web UI           │    │ Stage B1 (FIRST):         │    │ Google Colab Farm         │
│   gemini_backend.py       │    │  · pi Gemini API Keys     │    │ fleet_resources.py colab  │
│   <= 15 Tasks / Ultra     │    │    ($100/mo AI Studio)    │    │  · ~5x 8c/50GB hm VMs     │
│   4 Neon High (Extended)  │    │  · pi 3P Ultra OAuth      │    │    per Ultra account      │
│   Multi-project ownership │    │    ($100/mo x 12m)        │    │  · 0.26 CU/hr             │
│   Auto-approve & resume   │    │ Stage B2 (AFTER B1):      │    │  · ZERO standby billing   │
│   Mr. Boxington VM guard  │    │  · agy CLI (1/account)    │    │  · 15s auto-reaper timer  │
└───────────────────────────┘    └───────────────────────────┘    └───────────────────────────┘
```

---

## All Five Coordinated Resources & Credit Pool Delineations

Each Google AI Ultra account unlocks **four completely independent LLM credit pools** plus **monthly Colab compute units**. `gemini-fleet` never waits for browser slots to overflow before launching CLI/API workers — **Lane A and Lane B run simultaneously in parallel**:

| Lane | Resource | Independent Quota / Credit Pool | Per-Account Delineation & Hard Limits | Dispatch Policy |
| :--- | :--- | :--- | :--- | :--- |
| **Lane A (ALWAYS ON)** | **Gemini Web UI** (`gemini_backend.py`) | Web UI Ultra Task allowance (slow-burn; nearly impossible to exhaust) | **Hard limit: `15` concurrent running Tasks per Ultra account** (Google server ceiling; up to `120` across 8 accounts). Shared `~7.8 GiB` RAM / `0` swap & `20 GiB` (`/working_dir`, `~471k` inodes) per account microVM. | **Always keep all available browser-backed slots saturated.** Mix `<= 8–10` heavy Rust/C++ compiling workers with lighter pure-code/docs/verification tasks up to `15`. |
| **Lane B — Stage B1 (PARALLEL w/ Lane A)** | **`pi` via Google AI Ultra 3P OAuth** (`--provider google-ai-ultra`) | **$100/month free credit × 12 months** per Ultra account (completely separate from Web UI & `agy`; 7-day OAuth renewal) | Isolated `--agent-dir ~/.pi/profiles/<name>`; runs concurrently alongside Web UI and API-key sessions. | **Run AT THE SAME TIME as Lane A** across all ready accounts until Stage B1 pools deplete (`--model gemini-4-neon:xhigh`). |
| **Lane B — Stage B1 (PARALLEL w/ Lane A)** | **`pi` via Gemini API Keys** (`--provider google`) | **Another free $100/month AI Studio promo credit** per account (Cloud Billing + non-recurring `$5` + link billing to new API key + accept promo) | Packed in `~/.env` (`chmod 600`) as `GOOGLE_GEMINI_API_KEY_0` .. `GOOGLE_GEMINI_API_KEY_<n-1>` (indices are packed `0..n-1` and need not match Chrome `/u/<K>/`); isolated `--agent-dir ~/.pi/api-profiles/api<i>`. | **Run AT THE SAME TIME as Lane A and `pi` OAuth** until both Stage B1 pools are exhausted. |
| **Lane B — Stage B2 (PARALLEL w/ Lane A after B1)** | **Commandline `agy` CLI** (`~/.agy/profiles/<name>`) | Direct Antigravity CLI 5h + weekly quota (separate from Web UI & `pi`) | `1` isolated session per account (`HOME=~/.agy/profiles/<name>`, `--no-server`). | **Activates automatically once Stage B1 (`pi` API + `pi` OAuth) has zero remaining credit** (`fleet_resources.py run-agy` enforces this fail-closed unless `--force` is passed). Still runs in parallel with Lane A! |
| **Compute Offload (PARALLEL, NON-PMU ONLY)** | **Multi-Account Google Colab Farm** (`~/.colab/profiles/<name>`) | `~2,500–5,000` Compute Units/month per Ultra account (expires monthly; not an LLM pool) | Typical soft limit `~5` high-mem (`hm`: `8` cores, `50 GB` RAM, `226 GB` disk, `0.26 CU/hr`) VMs per Ultra account (unpublished dynamic total-VM caps). | Offload heavy builds, test suites, fuzzing, `llvm-cov`, and GPU/TPU work. **STRICT ZERO-STANDBY BILLING** (auto-stop on exit + 15s background reaper). **NEVER** run hardware-PMU scaling (`ZED_BENCH_REQUIRE_PMU=1`) on Colab! |

---

## Quickstart & First-Run Guided Onboarding

### 1. Prerequisites

```bash
# 1. Browser automation bridge (Lane A + Dashboard)
command -v agent-browser || npm install -g agent-browser

# 2. Colab CLI (Compute Offload — requires Python >= 3.12 and gcloud CLI)
command -v colab || uv tool install google-colab-cli   # or: pip install --user google-colab-cli

# 3. Optional coding CLI harnesses (Lane B1 / B2)
#    Install `pi` and `agy` on PATH (or ~/bin, ~/.local/bin)
```

### 2. Enable Safe Chrome Remote Debugging (Never Clone `Default`)

1. In your normal signed-in Chrome, open `chrome://inspect/#remote-debugging` and enable **"Allow remote debugging for this browser instance"**.
2. Sign all Google AI Ultra accounts into `https://gemini.google.com` (*profile avatar → Add another account*).
3. Open `chrome://settings/downloads` and turn **OFF** *"Show downloads when they're done"* so downloads never steal focus.
4. Attach **once** (click **Allow** in Chrome within 20s, and **never** re-run `--auto-connect` while the session is alive):
   ```bash
   agent-browser --session gemini-pool --auto-connect
   ```

### 3. Run Guided First-Time Onboarding

The first time you use `gemini-fleet`, run `onboard` — it inventories every installed binary, displays all five resource lanes, scans every existing account across all services, and walks step-by-step through every missing login:

```bash
# View full 5-resource overview, readiness matrix, and exact setup commands:
python3 fleet_resources.py onboard

# Or step through all missing OAuth/ADC logins interactively:
python3 fleet_resources.py onboard --interactive

# Once configured, launch the Single-Tab Fleet Control Panel & arm the 15s Colab auto-reaper:
python3 gemini_panel.py --session gemini-pool inject --seed --wait-secs 3
python3 fleet_resources.py colab reaper-start --idle-secs 60 --interval 15
python3 fleet_resources.py onboard --mark-complete
```

> **Note on Colab ADC login (`fleet_resources.py login colab <profile>`):** Ignore `gcloud`'s harmless `WARNING: Cannot find a quota project to add to ADC` and do **NOT** run `gcloud auth application-default set-quota-project` — Colab authenticates using the consumer `colaboratory` OAuth scope directly.

### 4. Register as an Agent Skill (Optional)

```bash
ln -s /path/to/gemini-fleet ~/.gemini/skills/gemini-fleet
# And/or for other Agent Skill harnesses:
ln -s /path/to/gemini-fleet ~/.claude/skills/gemini-fleet
```

When an AI agent invokes the `gemini-fleet` skill for the first time (no `~/.cache/gemini-web-fleet/onboarding_complete.json`), `SKILL.md` instructs it to lay out all five resources and step the user through every missing login before launching work.

---

## Gemini Web UI Shared-VM Limits & Multi-Project Cooperation

### Hard Server & Sandbox Hardware Limits (Per Ultra Account)

| Constraint | Measured Limit | Protection Built Into `gemini-fleet` |
| :--- | :--- | :--- |
| **Concurrent running Tasks** | **15** per account (hard server ceiling) | Enforced in `gemini_backend.py new-worker`, `claim`, and the Fleet Control Panel (`+ worker` cap = 15). Always abort `ZOMBIE` turns (`candState=[1]`) via `NkpXw` before launching new tasks. |
| **Shared RAM** | **`~7.8 GiB`**, `0 B` swap across all 15 workers on one account | [`sandbox_mbx_env.sh`](sandbox_mbx_env.sh) runs Mr. Boxington (`mbx` v2.2.0) with a machine-wide Unix-socket CPU/RAM/Linux-PSI scheduler (`3.5 GiB`, `2` CPUs), shared content-addressed hardlink cache, and debuginfo stripping (`~10x` smaller test binaries). |
| **Shared Disk & Inodes** | **`4.0 GiB`** `/` & `/tmp` overlay + **`20.0 GiB`** XFS `/working_dir` with only **`~470,976` inodes** | `sandbox_mbx_env.sh` moves `CARGO_HOME` & `TMPDIR` onto `/working_dir`, runs `mbx_disk_guard` + a 90s background `vm-disk-watchdog.sh`, cleans `build/cargo/doc` (~50k inodes!) and `build/cov` (~5 GiB), and `mbx_cleanup_after_zip` deletes one-off checkouts right after `.zip` creation. |
| **Container PID Limit** | Shared `pids.max` (`[Errno 11] Resource temporarily unavailable`) | `watch` automatically holds the affected account silent so the container recycles cleanly, then dispatches one allowlist-guarded janitor (protecting ALL projects' live `c_<convId>` dirs across `load_sessions_raw()`). |
| **Thinking Effort in Task Mode** | Web UI hides effort in Task mode (defaulting to Low) and silently clamps `DEEP_THINK` to Low on `4 Neon` | `gemini_backend.py` injects wire-format Protobuf `x-goog-ext-525001261-bin` (`MODE_CATEGORY_PRO=3`, `THINKING_LEVEL_EXTENDED=2` → server-verified `Neon High`) and verifies via `SavedConversationPageQuery`. |
| **New-Session Launch Rate** | Launching many new Web UI sessions rapidly on the same account can overload the service or trigger rate/anti-bot gates | `gemini_backend.py` enforces a per-account cross-process **`>= 3 min` (`[180s, 210s]`) timer** (`webui_launch_pacer.json`) between new Web UI session launches *within each Ultra account* (`new-worker`, `claim`, `prompt`/`prompt-batch` on `FREE` slots). **Different Ultra accounts (`u/0`, `u/2`, …) launch in parallel with zero cross-account delay.** The non-blocking timer queue (`queue-launch` / `queue-status`) drains up to 1 ready session per account in parallel on each `watch` cycle. |
| **Prompt File Attachments (Scotty)** | Sending prebuilt binaries/archives directly to cloud workers without worker-side compilation; Gemini Web rejects `FILE_TYPE_UNKNOWN` extensions | `gemini_backend.py upload <acct> <file>` and `--attach <file>` on `prompt` / `new-worker` (and `"attachments": [...]` in `prompt-batch` / `claim` / `queue-launch` specs) stream files in 2 MiB chunks via Scotty resumable upload (`https://push.clients6.google.com/upload/?authuser=<K>`), cache `(acct, sha256, name) -> blobId`, and attach natively via `query.attachments`. Wrap binary payloads (e.g. `zedc.xz`) in a store-mode `.zip` (`zip -0 zedc.xz.zip zedc.xz`) so Gemini accepts them as `FILE_TYPE_ZIP` (`application/zip`). |

### Multi-Agent Project Ownership (`# Project: <projName>`)

Multiple independent agent sessions can share one Chrome session and worker pool without ever colliding:
1. Every newly started/claimed worker prompt begins with `# Project: <projName>` on line 1 (automatically enforced by `--project <projName>`).
2. Watchers only monitor, approve, resume, abort, download, and release workers owned by their own `--project` (claiming **only** unnamed `FREE` slots).
3. **Mandatory VM Wipe & Chat Deletion on Unclaim:** Anytime you are NOT about to immediately schedule additional work on an account VM that needs its existing git checkout, build tree, or worktree to speed up the next round, you MUST unclaim it cleanly with `gemini_backend.py --project <proj> release --wipe-if-empty <worker...>` (or `wipe-vm <acct...>` on already-FREE accounts). This deletes the finished fleet chats remotely via `useDeleteConversationMutation`, verifies zero active workers from any project remain on that account (fail-closed `ACCOUNT_HAS_ACTIVE_WORKERS`), wipes `/working_dir` and user-owned `/tmp` (`du -sh /working_dir == 0`), and `watch --daemon` automatically deletes the ephemeral wipe chat once it completes (`DONE_EMPTY`) — never touching personal non-fleet conversations.
4. All shared state files use exclusive POSIX `flock` (`gemini_fleet_state.lock`) and atomic writes; all CDP calls use `gemini_pool.lock`.

---

## Google Colab Compute Offload: Measured Shapes, Limits & Hard-Won Learnings

All empirical measurements and container engineering rules from `colab-offload` are merged directly into `gemini-fleet`.

### Strict Zero-Standby Billing Policy

Colab bills continuously per **live VM** whether busy or idle, and Google does not reclaim idle VMs for ~45 minutes. `gemini-fleet` enforces **zero standby VMs** (`POOL_KEEP=""`):
1. `fleet_resources.py colab exec` **automatically runs `colab stop -s <session>`** the instant a job finishes or times out (use `--keep` only when chaining another command within `< 60s`).
2. `fleet_resources.py colab reaper-start --idle-secs 60 --interval 15` runs a singleton background reaper every **15s** across **all** `~/.colab/profiles/*` and default `~/.config/colab-cli/sessions.json`, trusting **only** live OS `colab exec` PIDs (never stale `sessions.json` `running: true`) and stopping any idle VM of any shape after `60s`. `colab provision` and `colab exec --keep` arm it automatically.
3. `gemini_backend.py watch --daemon` runs an additional 30s backstop reap (`--reap-idle-colab-secs 60`).

> **Note:** `colab usage` balance lags by many minutes — never estimate single-job cost from balance deltas; multiply `CU/hr × VM_lifetime` instead.

### Measured VM Shapes, Costs & Per-Account Limits

| Shape (`colab new` flags) | vCPUs | RAM | Disk | Cost (CU/hr) | CU / core-hr | Typical Limit / Ultra Acct | Guidance |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| Standard CPU *(none)* | 2 | 12 GB | 226 GB | `0.08` | `0.040` | ~5 | **Avoid for cold builds:** ~4.6× slower cold Rust build (`62–65 min` vs `14.2 min` on `hm`) → costs **~40% MORE CUs** than `hm`! |
| **High-Mem CPU (`--high-mem`)** | **8** | **50 GB** | **226 GB** | **`0.26`** | **`0.033`** | **2 (live cap; L4/TPU stack on top)** | **Default workhorse** (AMD EPYC 7B12; boots in 3–5s; best value per core & GB). |
| T4 (`--gpu T4`) / T4-hm | 2 / 8 | 12 / 50 GB | 226 GB | `1.15` / `1.57` | `0.58` / `0.20` | ~3 / ~3 | CUDA GPU workloads only. |
| L4 (`--gpu L4`) | 12 | 52 GB | 226 GB | `1.94` | `0.16` | ~3 | Best GPU-host CPU cores/CU when `hm` is full and monthly CUs would expire unspent. |
| TPU v5e-1 (`--tpu V5E1`) | 24 | 47 GB | 226 GB | `3.09` | `0.13` | ~2 | High-core host CPU overflow (exact flag `V5E1`, **not** `v5e1`). |
| TPU v6e-1 (`--tpu V6E1`) | 44 | 172 GB | 226 GB | `5.09` | `0.12` | — | AMD EPYC 9B14; ~6 min provision time — keep out of quick pools. |
| A100 / A100-hm (`--gpu A100`) | 12 | 83 / 167 GB | 226 GB | `6.73` / `8.88` | `0.56` / `0.74` | — | **TRAP:** misspelled `--gpu` silently allocates an A100 — always verify with `colab sessions`! |
| G4, H100 | — | — | — | — | — | — | Returns `Service Unavailable`. |

- **Dynamic capacity caps:** Limits are unpublished and vary (e.g. 8 mixed VMs have triggered `Allocation refused (precondition failed)` even below 5 `hm`). Treat as full: reap idle VMs, retry every 15s, or spill to another Ultra account.
- **Monthly CU expiration:** Ultra deposits monthly CUs (~2,500–5,000 CU/mo per account) that expire on the billing date. Plan burn rate as `target_rate = units_left / hours_left`.

### Colab Container Environment & Gotchas (Essential Reference)

- **Environment:** Ubuntu 24.04 root Docker container (`SYS_PTRACE` + `SYS_ADMIN`, no `NET_ADMIN`, no user systemd bus, no `ping`, read-only `/sys/fs/cgroup` and `/proc/sys`), open internet, 226 GB `/` & `/content`, Python 3.13, `gcc`, `git`, `curl`, `apt-get`.
- **Missing tools:** No Rust (`curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal`, ~17s), no `/usr/bin/time`, no `ld.lld` (some TPU VMs lack `ld` too → install `gcc binutils lld time gawk`), and **`awk` is `mawk`** (silently fails on GNU awk `match()` 3rd arg / `gensub` / `PROCINFO` → install `gawk`).
- **Ubuntu LLD `.comment`:** Embeds `Linker: Ubuntu LLD 18.1.3` (allow one vendor prefix word before `LLD`).
- **Kernel quirks:**
  - `open(dir, O_TMPFILE | O_RDWR)` fails with `EOPNOTSUPP` on overlayfs `/tmp` → fall back to `memfd_create`.
  - `vm.overcommit_memory = 1`: kernel grants impossible allocations and OOM-kills silently around ~52 GB → guard against `MemTotal + SwapTotal`.
  - **No hardware PMU:** `ZED_BENCH_REQUIRE_PMU=1` is refused fail-closed by `fleet_resources.py colab exec`. For Linux `perf`, invoke `/usr/lib/linux-tools/*/perf` directly (never `command -v perf`), and never compare VM software instruction counts with local hardware PMU counts.
- **Long jobs & streaming:** `colab exec --timeout S` counts seconds *without output* (default 30s) and `%%bash` buffers until exit. `fleet_resources.py colab exec` streams line-by-line via Python `subprocess.Popen` inside the kernel; for multi-hour jobs, launch detached with `setsid nohup`, confirm with split-string `"LAUNCH""ED"`, poll with a per-job token and CPU-time-aware stall checks (`ps -s "$p" -o times=`), abort on vanished-VM errors, kill by session (`pkill -s "$p"` with `p > 1`), and sync incremental checkouts via `rsync -rlpc --delete` (checksum, **no `-t`**).
- **Privacy:** `scrub_colab_output()` strips lines containing `@` (emails) and redacts runtime-proxy URLs. Never commit or upload `sessions.json` or credentials.

---

## Single-Tab Fleet Control Panel

Replaces Gemini Web's heavy Angular UI inside one `https://gemini.google.com/u/0/app` tab with a pure-DOM, **CSP Trusted-Types-compliant** (`0` `innerHTML`/`outerHTML`/`eval`) dark dashboard:
- **Lane A Account Strip:** Auto-discovers `/u/0/`..`/u/K/` quotas (stopping automatically at the `/u/0/` out-of-range alias), displays 5h & weekly bars (reset countdowns shown when `> 90%`), and provides graceful `- worker` / `+ worker` pool sizing up to `15/account`.
- **Multi-Resource Strip:** Live cards for `pi · Gemini API Keys`, `pi · 3P Ultra OAuth`, `agy CLI`, and `Colab · High-Mem Compute`, plus a clickable **Setup Gaps** modal with 1-click copy login commands.
- **Split Worker Views:** **`LLM workers`** (Web UI + `pi·API` + `pi·OAuth` + `agy·CLI`) separated by a clean divider above **`Computational workers`** (Colab VMs, listed last, showing `(off)` at `0.00 CU/hr` when torn down).
- **Zero-flicker & zero-scroll-jump:** Preserves scroll position on every update, protects against transient `WORKING -> UNKNOWN` wipes, syncs instantaneously over `BroadcastChannel`, and halts fail-closed on any CAPTCHA / `/sorry` redirect for human resolution.
- **Persistent Multi-Turn Inspect History & Action Audit Trail:** Never loses prior turn steps or outputs after a resume/continue/approval/zombie recovery — archives every turn in `STATE_FILE` + `localStorage`, auto-backfills up to 20 past turns via `hNvQHb` on Inspect, and interleaves every automated and manual intervention (`auto_resume`, `manual_resume`, `auto_approve`, `auto_deny_drive`, `auto_decline_handoff`, `zombie_abort`, `zombie_resume`, `janitor`, `downloaded`, `acked`, plus `gemini_backend.py log-action <worker> ...` and inline `+ Manual Resume` / `+ Log Action` buttons).

Rebuild and verify the panel bundle after editing `panel/panel.css` or `panel/src/*.js`:

```bash
python3 panel/build.py --verify
```

---

## Repository Structure

```text
gemini-fleet/
├── SKILL.md                     # Full Agent Skill (guided first-run onboarding + complete Colab merge)
├── README.md                    # This documentation
├── LICENSE                      # MIT License
├── .gitignore                   # Blocks caches, runtime state, keys, sessions.json & secrets
├── gemini_backend.py            # CLI: zero-tab Gemini Web UI controller & cooperative watch daemon
├── fleet_resources.py           # CLI: onboard, survey, login, run-pi, run-agy, dispatch & colab farm
├── gemini_panel.py              # CLI: Single-Tab Fleet Control Panel injector & resource pusher
├── gemini_fleet_panel.js        # Built single-file CSP-safe panel bundle (via panel/build.py)
├── sandbox_mbx_env.sh           # Multi-project shared-VM Mr. Boxington (`mbx` v2.2.0) environment
├── gemini_fleet/                # Modular Python package
│   ├── config.py                # Paths, constants, atomic JSON I/O, flock locks, project headers
│   ├── browser.py               # Single-session agent-browser CDP bridge, /sorry gate, BroadcastChannel
│   ├── js_snippets.py           # Same-origin GraphQL & batchexecute browser transport snippets
│   ├── backend/                 # state.py, rpc.py, dispatch.py, watcher.py, cli.py
│   ├── resources/               # profiles.py, probes.py, onboard.py, runners.py, colab.py, cli.py
│   └── panel/                   # controller.py
├── panel/                       # Modular Fleet Control Panel sources
│   ├── panel.css                # Extracted dark telemetry stylesheet
│   ├── build.py                 # Deterministic zero-dep bundler + Trusted-Types & node --check audit
│   └── src/                     # 00_header.js .. 70_bootstrap.js
└── tests/                       # Automated unit, static-audit & panel bundle verification suite
```

---

## Common CLI Commands

```bash
# Guided onboarding & live multi-resource survey
python3 fleet_resources.py onboard
python3 fleet_resources.py survey --push-panel

# Isolated per-account logins
python3 fleet_resources.py login pi-oauth gemini0
python3 fleet_resources.py login agy gemini0
python3 fleet_resources.py login colab gemini0

# Mount / sync Single-Tab Fleet Control Panel
python3 gemini_panel.py --session gemini-pool inject --seed --wait-secs 3
python3 gemini_panel.py --session gemini-pool sync-resources --refresh

# Gemini Web UI direct-to-server operations (zero tabs, 4 Neon High)
python3 gemini_backend.py quota
python3 gemini_backend.py --project myproj list-free
python3 gemini_backend.py --project myproj claim /tmp/jobs.json --model "4 Neon" --effort xhigh
python3 gemini_backend.py --project myproj watch --daemon --interval 12 --auto-approve --auto-resume --auto-abort-zombies
python3 gemini_backend.py --project myproj release --wipe-if-empty u0_5 u2_8
python3 gemini_backend.py --project myproj wipe-vm 0 2

# Parallel multi-lane batch dispatch (Lane A Web UI + Lane B1 pi -> Lane B2 agy)
python3 fleet_resources.py dispatch --jobs /tmp/jobs.json --project myproj --dry-run

# Zero-standby multi-account Colab compute offload (Non-PMU only)
python3 fleet_resources.py colab reaper-start --idle-secs 60 --interval 15
python3 fleet_resources.py colab status
python3 fleet_resources.py colab provision --count 2 --max-hm-per-acct 5
python3 fleet_resources.py colab exec --profile gemini0 --session hm_gemini0_1 --cmd "nproc; free -g"
python3 fleet_resources.py colab reap --push-panel
```

---

## Environment Variables & Runtime State

All state lives outside the repository (default `~/.cache/gemini-web-fleet`, mode `0700`):

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `GEMINI_FLEET_STATE_DIR` | `~/.cache/gemini-web-fleet` | Atomic flock-protected sessions, state, cooldowns, reaper PID/log & dispatch queues |
| `FLEET_ENV_FILE` | `~/.env` | Packed `GOOGLE_GEMINI_API_KEY_0..N-1` (`chmod 600`; never printed or committed) |
| `AGY_PROFILES_DIR` | `~/.agy/profiles` | Isolated per-account `agy` CLI `HOME` directories |
| `PI_PROFILES_DIR` / `PI_API_PROFILES_DIR` | `~/.pi/profiles` / `~/.pi/api-profiles` | Isolated `pi` OAuth & API-key `--agent-dir` directories |
| `COLAB_PROFILES_DIR` | `~/.colab/profiles` | Isolated per-account `gcloud/`, `adc.json` & `sessions.json` |
| `GEMINI_BROWSER_SESSION` | `gemini-pool` | Attached `agent-browser --session` name |
| `GEMINI_PROJECT` | *(unset)* | Default `--project` namespace for multi-agent ownership |
| `GEMINI_DEFAULT_MODEL` / `GEMINI_DEFAULT_EFFORT` | `4 Neon` / `high` | Default model & thinking level (`THINKING_LEVEL_EXTENDED`) |

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
python3 panel/build.py --check
```

## Security & Integrity Principles

- **Never** log, commit, or transmit cookies, `SNlM0e` XSRF tokens, OAuth refresh tokens, `sessions.json`, or `GOOGLE_GEMINI_API_KEY_*` values.
- **Never** bypass CAPTCHAs, `/sorry` challenges, or anti-bot checks — every RPC uses `redirect: "manual"` and halts fail-closed on the first redirect or HTTP `429` for human resolution.
- **Never** approve Google Apps / Drive / Gmail / Calendar / Keep / Tasks / YouTube connector prompts — always **auto-deny** them programmatically while auto-approving normal tool confirmations (with no manual checkbox required), and always decline personal-assistant `"Hand off tasks to Gemini"` dialogs with `"No thank you"`.

## License

MIT License — see [LICENSE](LICENSE).
