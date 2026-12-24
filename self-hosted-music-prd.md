# Product Requirements Document: Self-Hosted Music Discovery & Playback

**Status:** Proposed · **Version:** 1.1 · **Date:** November 30, 2026

## 1. Objective
Replace dependence on Spotify Premium with a self-hosted, discovery-first music platform. Automatically obtain authorized tracks for auditioning, retain favorites indefinitely, rotate unwanted music out, subscribe to radio shows and provide Spotify-like playback with harmonic, beatmatched transitions. Prefer integrating existing open-source applications over building a new platform.

## 2. Goals and non-goals
- Personalized discovery across eclectic and niche genres, including electronic music, without requiring manual album requests.
- MP3-first storage: LAME V0 VBR or 320 kbps CBR; no FLAC collection or lossless upgrade policy.
- A unified, polished listening experience on Android and desktop, with remote access, offline playback and persistent taste history.
- Automated bounded storage for discovery tracks, with explicit permanent saves. Manage radio downloads on Android.
- Reuse existing media infrastructure where available. No mandatory subscription to a music streaming service; source purchases and optional infrastructure costs are acceptable.
- Non-goals: reproducing Spotify's entire catalog, building a new recommendation model from scratch, bypassing DRM or source access restrictions, or requiring complete artist discographies.

## 3. Proposed stack

| Component | Priority | Responsibility |
|---|---|---|
| [Aurral](https://aurral.org/) | P0 | Discovery flows, requests, acquisition orchestration, temporary track lifecycle, initial web UI |
| [Navidrome](https://github.com/navidrome/navidrome) | Optional | Read-only music indexing and playback if required by client compatibility or AudioMuse-AI |
| [slskd](https://github.com/slskd/slskd) | P1 | Optional authorized peer-to-peer acquisition, particularly individual tracks |
| [ListenBrainz](https://listenbrainz.org/) | P0 | Listening history and portable taste profile |
| [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI) | P1 | Local audio analysis, similarity, key/BPM and compatible mixing workflows |
| [AntennaPod](https://antennapod.org/) | P1 | Direct publisher feeds for radio shows, with Android downloads and playback progress |
| [Lidarr](https://github.com/Lidarr/Lidarr) | Optional | Permanent artist/album monitoring and collection management |
| [SABnzbd](https://sabnzbd.org/) | Optional | Authorized Usenet downloads |
| [qBittorrent](https://www.qbittorrent.org/) | Optional | Authorized torrent downloads |
| [Prowlarr](https://github.com/Prowlarr/Prowlarr) | Optional | Indexer management for compatible acquisition clients |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Optional | Publisher-authorized downloadable audio, where permitted |
| [Feishin](https://github.com/jeffvli/feishin), [Symfonium](https://symfonium.app/) | P1 | Desktop/web and Android playback candidates |
| [BKMasterPlayer](https://github.com/thieggs/bkmasterplayer), [Velvet](https://github.com/aroundmyroom/Velvet/) | Experimental | Evaluate DJ-style playback and mixing |

P0 = foundational; P1 = next integration milestone. Component capabilities and current compatibility must be verified against pinned releases before deployment. The prior discussion identified Aurral's Flows as promising; this PRD does not assume every acquisition client, cleanup rule or mixing interface works together natively.

## 4. Architecture and ownership

```mermaid
flowchart TD
  H[ListenBrainz / Spotify history] --> A[Aurral discovery and requests]
  R[Radio tracklists] --> A
  A --> Q[Acquisition routing]
  Q --> S[Authorized source adapters / slskd]
  Q --> P[Optional Lidarr + Prowlarr]
  P --> D[SABnzbd / qBittorrent]
  S --> I[Validated import]
  D --> I
  I --> M[Permanent and discovery music]
  M --> B[Aurral Subsonic and web playback]
  M -. optional .-> N[Navidrome]
  B --> C
  M --> U[AudioMuse-AI]
  N --> C[Playback clients]
  U --> C
  C --> H
  F[Publisher radio feeds] --> E[AntennaPod on Android]
```

Aurral owns discovery intent and temporary-track lifecycle. Lidarr, if installed, owns only explicitly monitored permanent albums; it must not independently delete or upgrade discovery files. Aurral serves music playback first. Navidrome is an optional read-only playback server. AntennaPod owns radio subscriptions, phone downloads and progress. ListenBrainz is the durable listening-history service. AudioMuse-AI owns derived audio analysis; its playback integration is a separate compatibility requirement.

Deploy using Docker Compose on the existing homelab, with stable image tags managed by Watchtower, persistent configuration volumes, service health checks and explicit filesystem permissions. Record image digests for compatibility testing and rollback. Reuse existing SABnzbd, qBittorrent and Prowlarr instances if available. Do not expose download clients or administrative APIs publicly. Use authenticated private remote access (e.g., VPN) or an appropriately secured reverse proxy.

## 5. Functional requirements

### FR-1 — Discovery and migration
- Import Spotify liked songs, playlists and extended listening history where available; preserve unmatched entries as wishlist records.
- Generate scheduled personalized mixes using listening history, artist/genre affinity, release monitoring and local sonic similarity where supported.
- Suggested initial flows: Discover Weekly (50), Deep Cuts (30), Release Radar (30), Trance Discovery (50), Genre Exploration (30); refresh weekly. Familiar Favorites (50) may refresh daily without duplicating files.
- Allow artist/genre seeds, exclusions, explicit-content preferences, and configurable novelty. Avoid recommending the same rejected track repeatedly.
- Auto-queue eligible discoveries for acquisition without individual approval, subject to source permissions, spending limits and storage quotas. Unavailable tracks remain visible as unresolved recommendations; failure must not block the whole flow.
- Feed publisher-provided radio tracklists into discovery where metadata is available. Treat live mixes as curated seeds rather than splitting audio into tracks.

### FR-2 — Acquisition
- Prefer individual-track requests for discovery; use album-level acquisition only when explicitly requested or when a permitted source makes it appropriate.
- Support authorized purchases/imports (e.g., Bandcamp, Qobuz, artist stores, OTOTOY), licensed free downloads and optionally permitted peer-to-peer/Usenet/torrent sources. Do not assume every commercial recording is authorized for download.
- Evaluate Aurral's native adapters first. Add optional Lidarr with Prowlarr, SABnzbd and/or qBittorrent only for unsupported collection workflows. A standalone queue adapter may be necessary if the native integration is incomplete.
- Default to zero automatic paid purchases; paid requests require explicit approval unless a user-configured budget and permission are established.
- Deduplicate using recording/release identifiers, normalized metadata and fingerprints where available. Distinguish remixes, edits, live versions and extended mixes.
- Track queue status, source provenance, errors, retry counts and import results. Use bounded retries and manual retry controls.
- Validate file type, duration and metadata; stage imports atomically; prevent partial files from entering the music catalog.
- Prefer existing V0 or 320 kbps CBR MP3. Accept other reasonable lossy quality only under a configurable fallback. If permitted lossless input is acquired, transcode once to MP3 and discard staging input after validation. Never upscale a lower-bitrate lossy file and label it high quality.

### FR-3 — Lifecycle and retention
- Two server-side music tiers: permanent music and temporary discovery music.
- Default discovery retention: 30 days, with earlier rotation cleanup allowed only if the track is not protected. Refresh and retention are independently configurable.
- A like, explicit save or addition to a permanent playlist must protect/promote the track. Optionally promote after three qualifying plays (disabled by default until tested).
- Track last play, acquisition date, playlist references, saved status and retention deadline. Do not reset expiry merely because a track was recommended again unless configured.
- Never remove permanent tracks, active playback, pending imports or tracks referenced by protected playlists. Handle shared recordings using reference tracking.
- Cleanup runs daily, with dry-run reporting and a seven-day quarantine where space permits. Record deletion decisions. If the native flow mechanism is more aggressive, disable it or implement a guard before enabling automation.
- Default cache budget: 20 GB discovery (configurable). Evict oldest eligible items first. Permanent storage has no automatic deletion policy.
- A saved track remains playable after rotation and library rescans; retain identifiers and playlist references where supported.

### FR-4 — Radio shows
- Subscribe directly in AntennaPod to publisher RSS feeds carrying playable radio sets. Initial examples: A State of Trance, Group Therapy, Future Sound of Egypt and Pure Trance Radio, subject to source availability.
- Enable auto-download per show as desired and use AntennaPod's device cleanup and favorites. The initial radio workflow requires only the Android app and publisher feeds.
- Verify resume and offline playback in AntennaPod. Use its download cleanup settings to manage played episodes and favorites.
- For streaming-only shows, provide external playback links or permitted streams; do not assume a full downloadable RSS feed exists.
- Where official tracklists are available, expose track names, artists, timestamps and discovery actions. Preserve continuous sets without AutoMix transitions between their internal tracks.

| Radio show | First-pass source |
|---|---|
| Pure Trance Radio | [Solarstone's direct RSS feed](https://feed.podbean.com/richve/feed.xml). Add this URL in AntennaPod. The publisher calls the RSS listing a podcast, but it carries the numbered radio sets. |
| A State of Trance | [Official radio channel](https://www.youtube.com/@astateoftrance). A publisher RSS feed for the full radio sets still needs verification. The official interview podcast is a different program. |
| Group Therapy | [Above & Beyond's official Mixcloud](https://www.mixcloud.com/aboveandbeyond/). A current publisher audio RSS feed still needs verification. |
| Future Sound of Egypt | [Publisher's radio page](https://futuresoundofegypt.com/blogs/blog/future-sound-of-egypt-947-with-aly-fila) and [official radio channel](https://www.youtube.com/channel/UCxorqWY2sO5Ht6znRCm8Kaw). A current publisher audio RSS feed still needs verification. |

### FR-5 — Playback UI
- Evaluate Aurral first for integrated discovery and requests; Feishin for desktop/web, Symfonium for Android, and DJ-focused candidates for mixing.
- Desired home screen: Made for You, new releases, genre mixes, recently played and favorites.
- Provide fast search, queue management, playlist editing, like/save/skip controls, artwork, now playing, shuffle, repeat, gapless playback and offline caching on Android.
- Clearly distinguish permanent and temporary music. Display acquisition status, cache expiry and save-to-keep action without exposing backend complexity.
- Android Auto and background playback are desired. Test remote streaming and network recovery on mobile.
- If no existing client satisfies the requirements, build a thin responsive frontend over existing APIs rather than a new music server. Native/mobile audio engine work may be necessary for reliable background beatmatched playback.

### FR-6 — Harmonic AutoMix
- Analyze tracks for BPM, musical key, Camelot key, beat grid, energy, and transition suitability where supported.
- Generate queues that favor compatible musical keys, reasonable tempo changes and smooth energy progression. Allow genre constraints and manual overrides.
- Target actual beat-aligned transitions, pitch-preserving tempo adjustment, configurable crossfade and optional EQ/vocal-aware blending, not simply crossfade or key sorting.
- Fall back to gapless playback or ordinary crossfade when analysis is missing, confidence is low, or the client cannot perform a transition.
- Do not alter original stored MP3 files; transitions occur in playback or disposable render caches.
- Verify AudioMuse-AI and candidate clients against actual interfaces. A server-side analysis service does not automatically confer mixing features on Subsonic clients.

### FR-7 — History and privacy
- Scrobble qualifying listens to ListenBrainz once per play; buffer and retry during outages. Deduplicate across clients where feasible.
- Preserve local likes, skips and play counts even when temporary audio expires. Define a local fallback if a chosen client cannot report skips.
- Keep API keys outside version control, minimize public exposure, and allow opt-out of external history sharing. Export user history, favorites and playlist metadata.

## 6. Storage and operational requirements

```text
/data/
  music/
    permanent/
    discovery/       # logical; use Aurral-managed path if required
  downloads/         # staging; isolated from indexed library
  quarantine/
  appdata/           # configs, databases, analysis metadata
```

At 320 kbps, a four-minute track occupies approximately 9.6 MB and a two-hour show approximately 288 MB, before overhead. A 20 GB discovery cache can hold roughly 2,000 four-minute tracks at this bitrate. V0 sizes vary. These budgets are initial defaults rather than user-confirmed limits.

- Mount staging and music paths consistently across containers; configure downloader completion paths and import permissions. Use hardlinks only when compatible with retention semantics and filesystem layout.
- Back up permanent music, configurations, history, playlists, radio subscriptions and analysis metadata as appropriate. Temporary audio is replaceable and may be excluded from backups.
- Monitor disk usage, queue failures, stale discovery flows, missing scrobbles, RSS errors and analysis backlog. Avoid leaking source credentials in logs.
- Cap audio-analysis CPU/GPU concurrency to avoid disrupting other homelab workloads. Use GPU acceleration only if supported by the installed backend and hardware.
- Prefer idempotent scheduled jobs, health checks, rollback instructions, and restore testing. Services must recover from restarts without duplicate imports or premature deletion.

## 7. Deployment milestones

| Milestone | Deliverable | Exit condition |
|---|---|---|
| M0 — Compatibility spike | Pinned version matrix, adapter tests, sample MP3s and clients | Confirm actual Aurral flow lifecycle, authorized acquisition routes, APIs and mixing support |
| M1 — Core | Aurral, ListenBrainz, one authorized source/import path | Imported history, automatic discovery, playback and permanent save work end-to-end |
| M2 — Lifecycle | Cleanup rules, quotas, quarantine, observability | Unwanted tracks expire; saved tracks and protected playlists survive cleanup |
| M3 — Acquisition expansion | Optional slskd and reused arr infrastructure | Multiple authorized routes work; no duplicate ownership or imports |
| M4 — Radio | Direct publisher feeds in AntennaPod and official tracklists | Resume and offline playback tested for one direct feed; publisher links recorded for streaming-only shows |
| M5 — Mixing | AudioMuse-AI and candidate player evaluation | Demonstrated harmonic ordering and actual beatmatched transitions, or documented gap |
| M6 — Consolidation | UI selection or thin custom frontend | Daily Android/desktop use, reliable remote access, migration readiness |

## 8. Acceptance tests

| ID | Scenario | Pass condition |
|---|---|---|
| AT-01 | Import Spotify history and playlists | Counts reconciled; unmatched records reported; no duplicate listening events on rerun |
| AT-02 | Scheduled discovery | At least one scheduled flow produces playable authorized tracks without per-track intervention; misses reported |
| AT-03 | Quality | Imported tracks meet configured MP3 policy; lower-quality files accurately labeled; no lossless upgrade jobs |
| AT-04 | Like and cleanup | Liked track survives expiration and remains in playlists; unprotected expired track is quarantined or removed |
| AT-05 | Storage pressure | Quotas enforced without deleting permanent, pinned or actively playing content |
| AT-06 | Repeated import/restart | No duplicate files or lost queue records after retry and restart |
| AT-07 | Radio playback | A publisher feed loads directly in AntennaPod, a full radio set downloads and resumes offline, and a publisher link is recorded for each streaming-only show |
| AT-08 | Mobile playback | Remote and offline playback, background controls and save action demonstrated on Android |
| AT-09 | AutoMix | On a curated set of compatible electronic tracks, demonstrate beat alignment and pitch-preserving transition behavior; incompatible tracks fall back safely |
| AT-10 | History | A qualifying play reaches history once, including after reconnect; expired tracks retain history |
| AT-11 | Restore | Restore configs and permanent library; reindex and play saved tracks without needing discovery cache backup |

## 9. Evaluation and success metrics

Run a four-week parallel trial before canceling Spotify Premium. Proposed targets (not measured results): at least 80% of a representative authorized-source wishlist obtainable or otherwise playable through permitted alternatives; 20 or more new liked tracks during the trial; no unintended permanent deletion; discovery refresh without routine manual intervention; satisfactory AutoMix on a curated trance playlist. Track discovery acceptance rate, repeated unwanted recommendations, acquisition success by genre/source, daily playback failures, cache size and radio availability. Compare qualitative recommendation relevance and transition quality against Spotify rather than assuming feature parity.

## 10. Risks and open decisions

- Current release compatibility and exact Aurral acquisition adapters, flow cleanup protections, and quality settings require verification. Do not deploy destructive cleanup until tested.
- Aurral and Lidarr may have overlapping responsibilities; omit Lidarr unless a real album-monitoring or acquisition gap warrants it. SABnzbd, qBittorrent and Prowlarr are not mandatory for the core system.
- Niche catalog availability and lawful downloadable access vary significantly. Full weekly ASOT downloads or RSS availability are not confirmed; external listening may remain necessary.
- No unified Android client has been verified to provide all of discovery, radio retention, likes/promotion, offline playback and true AutoMix. Multiple clients may be required initially.
- ListenBrainz recommendations and local sonic analysis differ from Spotify's catalog-wide discovery; local analysis cannot analyze recordings that are not available to it.
- Radio and music UIs may remain separate unless an integration is implemented. External APIs may change or impose rate limits.
- Default quotas, retention periods, promotion threshold and pilot success targets are proposed engineering choices, not fixed user decisions. Make them configurable.

## 11. Implementation handoff

The implementing agent should first produce a versioned compatibility matrix with upstream documentation links, then a reproducible Compose configuration, environment template, volume/permissions guide, backup and restore instructions, smoke tests and a short operating runbook. Prefer upstream features over bespoke automation. Any custom retention service must have dry-run mode and tests for protected files before destructive behavior is enabled. Report unsupported integrations explicitly instead of silently substituting a different acquisition channel or claiming AutoMix support based only on crossfade.

### Aerith pilot

| Component | Pilot status |
|---|---|
| [Aurral](https://github.com/lklynet/aurral/releases) | Compose follows the stable image channel through Aerith's Watchtower. The initial smoke test used 3.2.0. Android and desktop Subsonic playback, saves and rescans still need testing. |
| [Aurral Flows](https://github.com/lklynet/aurral/blob/v3.2.0/docs/src/content/docs/using/flows.mdx) | A favorite or Add to library is the documented promotion path. Disabling a flow removes its tracks. Use a disposable test library to verify protection before relying on scheduled rotation. |
| [ListenBrainz](https://docs.aurral.org/integrations/listenbrainz/) | Use the hosted service through one Aurral account. Check offline submission and retries for duplicate plays. |
| [Navidrome 0.65.0](https://github.com/navidrome/navidrome/releases/tag/v0.65.0) and [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI/blob/main/docs/DEPLOYMENT.md) | Analysis trial runs on Aerith. Navidrome completed a read-only scan of Titan Music, AudioMuse-AI can reach Navidrome, and the worker is listening for jobs. Authenticated analysis and AutoMix with a player still need testing. |

- Connect with `ssh -N -L 13001:127.0.0.1:3001 aerith` and open `http://localhost:13001`. Create the initial admin account before adding a private Traefik route for mobile playback.
- The live Compose project is `aurral` under `/home/danny/docker/aurral`. The NixOS module uses the same project name and paths so a later full host switch can manage the existing instance.
- The private Traefik route is `https://aurral.local.solivan.dev`. Pi-hole should resolve that name to Rinoa at `192.168.1.110`. Traefik forwards requests to Aerith at `192.168.1.118:3001`.
- Aurral runs as UID 1000 and GID 100. Its local config is under `/home/danny/docker/aurral/config`. The dedicated Titan directory `/mnt/titan/aurral` is mounted as `/data` and keeps the pilot isolated from other media. Set the Aurral library to `/data/music`.
- Import a small set of authorized MP3s and verify playback first. Add the ListenBrainz token through Aurral, keep automatic upgrades off, and select one authorized acquisition route before scheduling the first flow.
- The existing Titan Music share (`Z:\Music` on Windows) is mounted at `/library`. Add that path in Aurral under Settings → Library → Read-only folders to index it alongside the managed library.
- Both Aurral and Navidrome see empty, read-only mounts over `_inbox` and `Airman Show`. The inbox backlog and OMOA set archives stay on Titan. Run a full scan after changing these mounts to clear entries indexed earlier.
- After retagging files on Titan, open Library and choose Refresh → Full scan to reread the tags. Quick scan checks new and changed files.
- For a backup or restore, stop the service so its database and audio snapshot agree. Back up the config directory and permanent audio, restore to the same paths with the same ownership, start the service, and verify a saved track and its playlist. Record the image digest with the backup.

### Analysis and mixing trial

- The `music-analysis` Compose project on Aerith runs Navidrome, AudioMuse-AI, a CPU-limited analysis worker and PostgreSQL. Stable image tags are enabled for Watchtower. PostgreSQL stays on the private Compose network.
- Forward the setup ports with `ssh -N -L 14533:127.0.0.1:4533 -L 18000:127.0.0.1:8000 aerith`. Open Navidrome on `http://localhost:14533` and create the initial account. It indexes the existing Titan music share read-only.
- Open AudioMuse-AI on `http://localhost:18000`, finish the setup wizard and select Navidrome at `http://navidrome:4533`. Give AudioMuse-AI a dedicated Navidrome user with library access. Try a small selection of tracks before analyzing the whole library.
- AudioMuse-AI uses Terra's llama-swap OpenAI-compatible endpoint for playlist naming and LLM requests, with the same default model as Hermes. The CPU-limited worker on Aerith handles audio analysis.
- Keep ListenBrainz scrobbling on the Aurral account for the initial trial. Add the token directly under Settings → Listening → ListenBrainz. Test playback and actual beat-aligned transitions before enabling a regular analysis schedule.
