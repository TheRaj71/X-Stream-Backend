<div align="center">

<img src="assets/banner.jpg" alt="X-Stream Backend Banner" width="100%" />

<br />
<br />

# X-Stream Backend

**Asynchronous Telegram-Powered Media Indexing Engine, Stremio Addon & Zero-Disk HTTP Byte-Range Streamer**

<p>
  <img src="https://img.shields.io/badge/Version-2.0.4-06B6D4?style=for-the-badge" alt="Version 2.0.4" />
  <img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/FastAPI-Uvicorn-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Telegram-Pyrofork%20MTProto-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Pyrofork" />
  <img src="https://img.shields.io/badge/MongoDB-Motor%20Async-47A248?style=for-the-badge&logo=mongodb&logoColor=white" alt="MongoDB" />
  <img src="https://img.shields.io/badge/Appwrite-Auth%20%26%20TablesDB-F02E65?style=for-the-badge&logo=appwrite&logoColor=white" alt="Appwrite" />
  <img src="https://img.shields.io/badge/Stremio-Addon%20v3-7B5BF5?style=for-the-badge&logo=stremio&logoColor=white" alt="Stremio Addon" />
  <img src="https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker Ready" />
</p>

<p>
  <a href="#-system-design--architecture">System Design</a> •
  <a href="#-core-features">Features</a> •
  <a href="#-project-structure">Project Structure</a> •
  <a href="#-api-reference">API Reference</a> •
  <a href="#-telegram-bot-commands">Bot Commands</a> •
  <a href="#-deployment--setup">Setup & Deploy</a>
</p>

</div>

---

## 📖 Overview

**X-Stream Backend** (`Project-Stream` / `org.xstream.backend`) turns Telegram channels into a structured, searchable, and streamable media library without storing video files on local disk.

When media files are posted to authorized Telegram channels (`AUTH_CHANNEL`), an asynchronous Pyrofork worker parses filenames, detects movies, episodes, and season/range packs, enriches metadata via **TMDB** (with **IMDb** fallback), and persists structured documents into **MongoDB** (`projectS`). Clients—including custom web frontends, the built-in HTML5 player, and **Stremio / Nuvio** apps—discover media over REST or Stremio Addon endpoints and stream directly from Telegram Data Centers using HTTP `206 Partial Content` byte-range streaming across a load-balanced multi-bot pool.

---

## ✨ Core Features

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>⚡ Zero-Disk Byte-Range Streaming</h3>
      <ul>
        <li>Streams media chunks directly from Telegram MTProto DCs via <code>ByteStreamer</code> (<code>upload.GetFile</code>).</li>
        <li>Full <code>Range</code> header support (<code>206 Partial Content</code> / <code>416 Range Not Satisfiable</code>) with 1 MiB chunk alignment for instant seeking.</li>
        <li>Cross-DC authorization export/import (<code>ExportAuthorization</code> / <code>ImportAuthorization</code>) and 30-minute <code>FileId</code> caching.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🤖 Multi-Client Bot Load Balancing</h3>
      <ul>
        <li>Supports a primary <code>StreamBot</code> plus any number of <code>MULTI_TOKEN*</code> worker bots.</li>
        <li>Routes every incoming stream request to the bot with the lowest active workload (<code>min(work_loads)</code>).</li>
        <li>Compact Base62 + <code>zlib</code> (level 9) stream identifiers with 6-char <code>unique_id</code> hash verification.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🧠 Smart Ingestion & Pack Detection</h3>
      <ul>
        <li>Watches <code>AUTH_CHANNEL</code> for video/document uploads and serializes writes via <code>asyncio.Queue</code> + <code>asyncio.Lock</code>.</li>
        <li>Parses filenames with <code>parse-torrent-title</code> (<code>PTN</code>) and detects <b>Movies</b>, <b>Single Episodes</b>, <b>Episode Ranges</b> (<code>S01E01-E05</code>), and <b>Complete Season Packs</b>.</li>
        <li>Enriches records with TMDB/IMDb ratings, cast, YouTube trailers, regional OTT watch providers (<code>IN</code>), and derived <code>content_tags</code> (<code>korean</code>, <code>kdrama</code>, <code>anime</code>).</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>📺 Stremio Addon & Appwrite Auth</h3>
      <ul>
        <li>Native Stremio addon (<code>/stremio</code>) exposing <code>catalog</code>, <code>meta</code>, and <code>stream</code> with <code>tmdb:</code> ID prefixes.</li>
        <li>Curated catalogs for Trending, Latest, Top Rated, Popular, Editors Choice, K-Drama, Anime, Featured Genres, Regional Languages, 4K Picks, and Season Packs.</li>
        <li>Optional gated access via HMAC-SHA256 signed addon tokens minted from Appwrite JWTs (<code>/stremio/addon-link</code>) plus Telegram owner admin commands.</li>
      </ul>
    </td>
  </tr>
</table>

---

## 🏗 System Design & Architecture

### 1. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Clients["🌐 Clients & Consumers"]
        WEB["Web Frontend / Mobile App"]
        STREMIO["Stremio / Nuvio Clients"]
        PLAYER["Built-in HTML5 Player (/watch/{tmdb_id})"]
        TG_ADMIN["Telegram Owner & End Users"]
    end

    subgraph Gateway["🚀 FastAPI + Uvicorn Server (Backend/fastapi)"]
        REST["REST Catalog & Search API (/api/*)"]
        ADDON["Stremio Addon Router (/stremio/*)"]
        STREAM_EP["HTTP Range Streamer (/dl/{id}/{name})"]
    end

    subgraph Engine["⚙️ Async Processing & Control Plane"]
        PYRO["Pyrofork Bot Pool (StreamBot + multi_clients)"]
        QUEUE["Ingestion Queue (file_queue + db_lock)"]
        META["Metadata Enricher (PTN + aioTMDb / IMDb)"]
        BYTE["ByteStreamer (MTProto DC Sessions + FileId Cache)"]
        AUTH["AppwriteAdmin (JWT Verify + HMAC-SHA256 Tokens)"]
        CODEC["Base62 + Zlib Codec (encode_string / decode_string)"]
    end

    subgraph Infra["🗄️ Persistence & External Services"]
        MONGO[("MongoDB Atlas / projectS\n(movie, tv, trending, auth_users)")]
        TG_CLOUD[("Telegram Cloud DCs\n& AUTH_CHANNEL")]
        TMDB_API["TMDB / IMDb APIs"]
        APPWRITE["Appwrite Cloud\n(Users & TablesDB)"]
    end

    WEB --> REST
    PLAYER --> REST
    PLAYER --> STREAM_EP
    STREMIO --> ADDON
    STREMIO --> STREAM_EP
    TG_ADMIN <--> PYRO

    REST --> MONGO
    ADDON --> AUTH
    ADDON --> MONGO
    STREAM_EP --> CODEC
    STREAM_EP --> PYRO
    STREAM_EP --> BYTE

    PYRO -->|"Channel Media Events"| QUEUE
    PYRO <-->|"Admin / Start Commands"| AUTH
    PYRO -->|"Trending & Delete Ops"| MONGO
    QUEUE --> META
    META --> TMDB_API
    QUEUE --> CODEC
    QUEUE --> MONGO

    BYTE <-->|"upload.GetFile (1 MiB Chunks)"| TG_CLOUD
    AUTH <--> APPWRITE
```

### 2. Media Ingestion & Metadata Enrichment Pipeline

Every video or video-document posted in an `AUTH_CHANNEL` passes through an asynchronous ingestion pipeline before upserting into MongoDB:

```mermaid
flowchart LR
    A["Telegram AUTH_CHANNEL\n(Video / Document)"] --> B["file_receive_handler"]
    B --> C["clean_filename() &\nremove_urls()"]
    C --> D["PTN.parse() &\ndetect_episode_pack()"]

    D -->|"Movie"| E1["fetch_movie_metadata()"]
    D -->|"SxxExx"| E2["fetch_tv_metadata()"]
    D -->|"Range / Season Pack"| E3["fetch_tv_pack_metadata()"]

    E1 & E2 & E3 --> F["Enrich Metadata\n(TMDB/IMDb, Cast, Trailer,\nWatch Providers, content_tags)"]
    F --> G["file_queue.put()"]
    G --> H["process_file()\n(db_lock)"]
    H --> I["encode_string()\nJSON -> zlib -> Base62"]
    I --> J[("MongoDB projectS\n(movie / tv upsert)")]
```

### 3. Zero-Disk Byte-Range Streaming & Load Balancing

When a player or Stremio requests `/dl/{id}/{name}`, the backend selects the least-loaded Telegram client and streams byte-aligned chunks straight from the file's Telegram Data Center:

```mermaid
sequenceDiagram
    autonumber
    participant Client as Video Player / Stremio
    participant API as FastAPI (/dl/{id}/{name})
    participant Codec as encrypt.decode_string
    participant Pool as multi_clients & work_loads
    participant BS as ByteStreamer (DC Session)
    participant TG as Telegram MTProto DC

    Client->>API: GET /dl/{id}/{name} (Range: bytes=start-end)
    API->>Codec: Decode Base62 -> zlib decompress -> JSON
    Codec-->>API: {chat_id, msg_id, hash}

    API->>Pool: Select min(work_loads) client index
    Pool-->>API: faster_client[index]
    API->>BS: get_file_properties(chat_id, msg_id)
    BS->>TG: Fetch / Cache FileId (30m TTL)
    BS-->>API: Verify file_id.unique_id[:6] == hash

    API->>API: Align 1 MiB offset, first_part_cut, last_part_cut
    API->>BS: yield_file(file_id, index, offset, part_count)
    Note over BS,Pool: work_loads[index] += 1
    BS->>BS: generate_media_session(dc_id)\n(Export/ImportAuth if cross-DC)

    loop For each 1 MiB part (1..part_count)
        BS->>TG: raw.functions.upload.GetFile(location, offset, 1 MiB)
        TG-->>BS: Chunk bytes
        BS-->>Client: Stream sliced chunk (HTTP 206 Partial Content)
    end

    Note over BS,Pool: work_loads[index] -= 1
```

### 4. Stremio Addon & Appwrite Subscription Auth Flow

When `STREMIO_AUTH_REQUIRED=True`, users authenticate with their Appwrite session JWT to mint a stateless HMAC-SHA256 Stremio manifest URL, while `AppwriteAdmin` verifies active user status against Appwrite Cloud:

```mermaid
sequenceDiagram
    autonumber
    participant App as Client Portal / App
    participant API as FastAPI (/stremio/*)
    participant Admin as AppwriteAdmin
    participant AW as Appwrite Cloud
    participant DB as MongoDB (projectS)

    App->>API: GET /stremio/addon-link (Bearer Appwrite JWT)
    API->>Admin: get_user_from_jwt(jwt)
    Admin->>AW: Account(client).get()
    AW-->>Admin: User {$id, email}
    Admin->>Admin: create_stremio_token() -> base64url(payload).HMAC_SHA256
    API-->>App: {addonUrl: "https://.../stremio/{token}/manifest.json"}

    Note over App,API: User installs addonUrl in Stremio / Nuvio
    App->>API: GET /stremio/{token}/catalog/{type}/{id}.json
    API->>Admin: verify_stremio_token(token)
    Admin->>AW: Verify HMAC & active user status
    AW-->>Admin: Valid user
    API->>DB: Query catalog (Trending / Latest / K-Drama / Anime / 4K / Packs)
    DB-->>API: Media documents
    API-->>App: Stremio metas[] (id: "tmdb:{id}")

    App->>API: GET /stremio/{token}/stream/{type}/{tmdb_id}.json
    API->>DB: get_media_details(tmdb_id, season, episode)
    DB-->>API: QualityDetail items
    API-->>App: streams[] pointing to /dl/{encoded_id}/{filename}
```

### 5. MongoDB Data Model (`projectS`)

```mermaid
erDiagram
    MOVIE {
        ObjectId _id
        int tmdb_id
        string title
        array genres
        float rating
        int vote_count
        float popularity
        int release_year
        int runtime
        string poster
        string backdrop
        string trailer_url
        array cast
        array watch_providers
        string original_language
        array origin_country
        array content_tags
        array languages
        string rip
        datetime updated_on
    }

    QUALITY_DETAIL {
        string quality
        string id
        string name
        string size
    }

    TV_SHOW {
        ObjectId _id
        int tmdb_id
        string title
        array genres
        float rating
        int vote_count
        float popularity
        int release_year
        int total_seasons
        int total_episodes
        string status
        array content_tags
        datetime updated_on
    }

    SEASON {
        int season_number
    }

    EPISODE {
        int episode_number
        string title
        string episode_backdrop
    }

    EPISODE_PACK {
        string pack_id
        string kind
        string title
        int episode_start
        int episode_end
        array episode_numbers
        string backdrop
    }

    TRENDING {
        ObjectId _id
        int slot
        string media_type
        int tmdb_id
        datetime pinned_on
    }

    MOVIE ||--o{ QUALITY_DETAIL : "telegram[]"
    TV_SHOW ||--o{ SEASON : "seasons[]"
    SEASON ||--o{ EPISODE : "episodes[]"
    SEASON ||--o{ EPISODE_PACK : "packs[]"
    EPISODE ||--o{ QUALITY_DETAIL : "telegram[]"
    EPISODE_PACK ||--o{ QUALITY_DETAIL : "telegram[]"
    TRENDING }o--|| MOVIE : "tmdb_id (1-10 slots)"
    TRENDING }o--|| TV_SHOW : "tmdb_id (1-10 slots)"
```

---

## 📂 Project Structure

```text
X-Stream-Backend/
├── assets/
│   └── banner.jpg                      # Project README hero banner
├── Backend/
│   ├── __init__.py                     # Version (2.0.4), IST timezone, shared Database instance
│   ├── __main__.py                     # Entrypoint: DB connect, bot pool init, Uvicorn server, keep-awake
│   ├── config.py                       # Environment configuration loader (Telegram, DB, Appwrite, Stremio)
│   ├── logger.py                       # IST-formatted console & log.txt logging setup
│   ├── addons/
│   │   └── stremio.py                  # Stremio Addon router (manifest, catalogs, meta, stream, addon-link)
│   ├── fastapi/
│   │   ├── __init__.py                 # Uvicorn server configuration (0.0.0.0:PORT)
│   │   ├── main.py                     # FastAPI app, CORS, REST endpoints & /dl byte-range streamer
│   │   └── templates/
│   │       └── index.html              # Built-in HTML5 video player template (/watch/{tmdb_id})
│   ├── helper/
│   │   ├── appwrite_admin.py           # Appwrite Users/TablesDB admin, JWT verification & HMAC Stremio tokens
│   │   ├── custom_dl.py                # ByteStreamer MTProto chunk reader & cross-DC media sessions
│   │   ├── custom_filter.py            # Pyrogram owner-only message filter
│   │   ├── database.py                 # Motor async MongoDB operations, aggregations & trending slots
│   │   ├── encrypt.py                  # Async JSON -> zlib -> Base62 encoder/decoder for stream IDs
│   │   ├── exceptions.py               # InvalidHash & FIleNotFound custom exceptions
│   │   ├── imdb.py                     # Async httpx IMDb fallback client
│   │   ├── mediainfo.py                # Stream-chunk hachoir-metadata resolution detector
│   │   ├── metadata.py                 # PTN filename parser, pack detector & TMDB/IMDb enricher
│   │   ├── modal.py                    # Pydantic schemas (MovieSchema, TVShowSchema, Season, EpisodePack)
│   │   └── pyro.py                     # Telegram FileId extraction, filename cleaning & restart alerts
│   ├── pyrofork/
│   │   ├── __init__.py                 # Primary StreamBot client & multi_clients/work_loads registries
│   │   ├── clients.py                  # MULTI_TOKEN* parallel client initializer
│   │   └── plugins/
│   │       └── start.py                # Bot commands (/start, /premium, /pin, /restart, channel handler)
│   └── scripts/
│       └── backfill_content_tags.py    # CLI script to backfill content_tags & country metadata from TMDB
├── Dockerfile                          # python:3.10-slim container running start.sh
├── heroku.yml                          # Docker build manifest for Heroku
├── heroku_deploy.ipynb                 # Google Colab deployment notebook
├── requirements.txt                    # Python dependencies
├── sample_config.env                   # Template environment configuration
├── start.sh                            # Container entrypoint: update.py && python3 -m Backend
└── update.py                           # Optional upstream Git auto-updater on boot
```

---

## 🔌 API Reference

### Core & Streaming Endpoints

| Method | Endpoint | Description | Query / Path Parameters |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Server health, uptime, bot handle, connected bots, and per-bot workloads | — |
| `GET` | `/is_member` | Check if a Telegram user belongs to a channel | `user_id`, `channel` |
| `GET` | `/watch/{tmdb_id}` | Render built-in HTML5 player for movie or episode | `season_number`, `episode_number` |
| `GET` | `/dl/{id}/{name}` | Stream Telegram file with HTTP `206` byte-range support | Base62-encoded `id`, `name` |

### Discovery & Catalog REST API

| Method | Endpoint | Description | Query / Path Parameters |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/movies` | Paginated, sorted, and genre-filtered movies | `sort_by`, `page`, `page_size`, `genres`, `genre_mode` (`any`\|`all`) |
| `GET` | `/api/tvshows` | Paginated, sorted, and genre-filtered TV shows | `sort_by`, `page`, `page_size`, `genres`, `genre_mode` (`any`\|`all`) |
| `GET` | `/api/editors-choice` | Curated score-ranked catalog combining rating, file count, votes & popularity | `media_type` (`all`\|`movie`\|`tv`\|`tvshow`), `page`, `page_size`, `min_rating`, `min_files` |
| `GET` | `/api/trending` | Owner-pinned trending media ordered by slots `1–10` | — |
| `GET` | `/api/collections/{collection_type}` | Mixed movie & series shelves (`kdrama` or `anime`) | `collection_type`, `page`, `page_size` |
| `GET` | `/api/id/{tmdb_id}` | Full details for a movie, show, specific season, or episode | `season_number`, `episode_number` |
| `GET` | `/api/similar/` | Genre-intersection similarity search sorted by match count & rating | `tmdb_id`, `media_type` (`movie`\|`tvshow`), `page`, `page_size` |
| `GET` | `/api/search/` | Case-insensitive search across titles, filenames, and pack titles | `query`, `page`, `page_size` |

### Stremio Addon Endpoints (`/stremio`)

> **Authentication:** When `STREMIO_AUTH_REQUIRED=True`, use the `/{access_token}/...` routes returned by `/stremio/addon-link` or `/premium`. When `False`, both public and tokenized routes are active.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/stremio/addon-link` | Exchanges an Appwrite `Authorization: Bearer <jwt>` header for a personal `addonUrl` |
| `GET` | `/stremio/manifest.json` | Public Stremio addon manifest (`org.xstream.backend`) |
| `GET` | `/stremio/{access_token}/manifest.json` | Token-authenticated Stremio addon manifest |
| `GET` | `/stremio/catalog/{content_type}/{catalog_id}.json` | Catalog feed (`extra` supports `search`, `genre`, `skip`; page size `50`) |
| `GET` | `/stremio/meta/{content_type}/{stremio_id}.json` | Full metadata + series episodes/packs for `tmdb:{id}` |
| `GET` | `/stremio/stream/{content_type}/{stremio_id}.json` | Playable `/dl/...` stream list for `tmdb:{id}` or `tmdb:{id}:{season}:{episode}` |

<details>
<summary><b>📋 Available Stremio Catalogs (Movie & Series)</b></summary>

- **Curated:** `xstream-trending-*`, `xstream-movies` / `xstream-series` (Latest), `xstream-top-*` (Top Rated), `xstream-popular-*` (Popular), `xstream-editors-*` (Editors Choice)
- **Themed Collections:** `xstream-kdrama-movies`, `xstream-kdrama-series`, `xstream-anime-movies`, `xstream-anime-series`
- **Featured Genres:** Action, Romance (movies), Comedy, Thriller, Horror, Drama, Science Fiction, Crime, Fantasy
- **Languages:** Hindi (`xstream-hindi-*`), English (`xstream-english-*`), Tamil (`xstream-tamil-*`), Telugu (`xstream-telugu-*`)
- **Quality & Packs:** 4K Picks (`xstream-4k-*`), Season Packs (`xstream-season-packs`)

</details>

---

## 🤖 Telegram Bot Commands

### Public Commands

| Command | Usage | Behavior |
| :--- | :--- | :--- |
| `/start` | `/start` | Greets user |
| Deep-link file delivery | `/start file_<tmdb_id>_<quality>`<br>`/start file_<tmdb_id>_<season>_<quality>`<br>`/start file_<tmdb_id>_<season>_<episode>_<quality>` | Sends matching cached media files and auto-deletes messages after 5 minutes |

### Owner-Only Commands (`OWNER_ID`)

| Category | Command | Description |
| :--- | :--- | :--- |
| **Help** | `/help` | Displays all owner commands and duration examples |
| **Appwrite Membership** | `/premium <email> <duration\|date>` | Creates/reactivates Appwrite user, sets active subscription (`30m`, `12h`, `7d`, `2026-12-31`), and outputs Stremio/Nuvio URL |
| | `/pinfo <email>` | Inspects Appwrite user, subscription rows, remaining duration (IST/UTC), watchlist count, and Stremio link |
| | `/pdelete <email>` | Deletes Appwrite auth user, subscription rows, and watchlist rows |
| **Trending Slots** | `/pin [slot] <url \| mov\|ser <id>>` | Pins a movie/series into trending slot `1–10` (auto-assigns or rotates oldest if full) |
| | `/unpin <slot>` | Removes media from a trending slot |
| | `/move <from> <to>` | Swaps/moves items between trending slots |
| | `/trending` | Lists all currently pinned trending slots |
| **Library & Metadata** | `/delete <url>` | Deletes movie/TV document (`https://domain/mov/<id>` or `/ser/<id>`) and cleans trending pins |
| | `/caption` | Toggles caption vs filename parsing (`USE_CAPTION`) |
| | `/tmdb` | Toggles TMDB vs IMDb metadata lookup (`USE_TMDB`) |
| | `/set [<url>]` | Sets or clears `USE_DEFAULT_ID` override URL |
| **Operations** | `/restart` | Runs `update.py` and restarts the `Backend` process (`os.execl`) |
| | `/log` | Sends `log.txt` to the owner |
| | `/user <username> <expiry_days>` | Creates a legacy local MongoDB user in `auth_users` |

---

## ⚙️ Environment Configuration

Copy `sample_config.env` to `config.env` and configure the required variables:

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `API_ID` | ✅ | — | Telegram API ID from [my.telegram.org](https://my.telegram.org) |
| `API_HASH` | ✅ | — | Telegram API Hash |
| `BOT_TOKEN` | ✅ | — | Primary Telegram bot token from `@BotFather` |
| `AUTH_CHANNEL` | ✅ | — | Comma-separated Telegram channel IDs (e.g., `-1001234567890`) for indexing |
| `DATABASE` | ✅ | — | MongoDB connection URI (`projectS` database) |
| `TMDB_API` | ✅ | — | TMDB v3 API key |
| `IMDB_API` | ➖ | `""` | Custom IMDb API base URL (used when `USE_TMDB=False`) |
| `OWNER_ID` | ✅ | `5422223708` | Telegram numeric user ID authorized for owner commands |
| `PUBLIC_BASE_URL` | ➖ | — | Public HTTPS domain (falls back to `RENDER_EXTERNAL_URL` or `BASE_URL`) |
| `PORT` | ➖ | `8000` | Uvicorn HTTP listening port |
| `MULTI_TOKEN1`, `MULTI_TOKEN2`, ... | ➖ | — | Optional additional Telegram bot tokens for multi-client stream load balancing |
| `USE_CAPTION` | ➖ | `False` | Prefer message caption over filename during indexing |
| `USE_TMDB` | ➖ | `False` | Use TMDB as primary metadata source (recommended: `True`) |
| `UPSTREAM_REPO` / `UPSTREAM_BRANCH` | ➖ | `""` / `main` | Git repository and branch pulled by `update.py` on startup/restart |
| `APPWRITE_ENDPOINT` | ➖ | `https://fra.cloud.appwrite.io/v1` | Appwrite API endpoint |
| `APPWRITE_PROJECT_ID` | ➖ | — | Appwrite project ID (required for `/premium`, `/pinfo`, `/pdelete`, `/stremio/addon-link`) |
| `APPWRITE_API_KEY` | ➖ | — | Appwrite server API key |
| `APPWRITE_DATABASE_ID` | ➖ | `clientportal` | Appwrite TablesDB database ID |
| `APPWRITE_SUBSCRIPTIONS_TABLE_ID` | ➖ | `subscriptions` | Appwrite subscriptions table ID |
| `APPWRITE_WATCHLIST_TABLE_ID` | ➖ | `watchlist` | Appwrite watchlist table ID |
| `STREMIO_AUTH_REQUIRED` | ➖ | `False` | Require valid HMAC-SHA256 `access_token` on `/stremio/*` routes |
| `STREMIO_AUTH_SECRET` | ➖ | `APPWRITE_API_KEY` | Secret key used to sign and verify Stremio addon tokens |

---

## 🚀 Deployment & Setup

### Local Development

```bash
# 1. Clone the repository
git clone https://github.com/TheRaj71/X-Stream-Backend.git
cd X-Stream-Backend

# 2. Create and activate a virtual environment (Python 3.10+)
python -m venv .venv
source .venv/bin/activate        # On Windows PowerShell: .venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment variables
cp sample_config.env config.env
# Edit config.env with your Telegram, MongoDB, TMDB, and Appwrite credentials

# 5. Start the backend
python -m Backend
```

### Docker

```bash
docker build -t x-stream-backend .
docker run -d \
  --name x-stream-backend \
  --env-file config.env \
  -p 8000:8000 \
  x-stream-backend
```

> **Note:** The container runs `start.sh` (`python3 update.py && python3 -m Backend`), which automatically syncs `UPSTREAM_REPO` if configured before launching FastAPI and Pyrofork.

### Backfill Content Tags (K-Drama / Anime)

For existing MongoDB records indexed prior to `content_tags` support, run the TMDB backfill script:

```bash
python -m Backend.scripts.backfill_content_tags --limit 500
```

### Cloud Deployment (Heroku / Render / Colab)

- **Render / Heroku:** Uses [`Dockerfile`](Dockerfile) and [`heroku.yml`](heroku.yml). On Render, `RENDER_EXTERNAL_URL` is automatically detected for generating HTTPS Stremio addon and stream URLs.
- **Google Colab:** Deploy using [`heroku_deploy.ipynb`](heroku_deploy.ipynb) or open directly:

  [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/drive/1s86kjrlOsdTos0M0BStvKmUiOovHoVjK)
