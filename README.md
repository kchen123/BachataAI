# BachataAI

AI-powered Bachata dance video analysis platform. Upload dance videos, detect poses with GPU-accelerated YOLO models, search for similar moves across your library, and visualize skeletal data in 3D.

## Features

- **Video Library** -- Upload and organize dance videos in a hierarchical folder structure (grid/list view, drag-and-drop, search)
- **Pose Detection** -- GPU-based YOLO26x pose estimation extracts 17 COCO keypoints per person, per frame, with multi-person tracking
- **Move Pattern Matching** -- Select a time range in any video and find similar moves across your library using Dynamic Time Warping (DTW)
- **Body Focus Classification** -- Automatically label videos as upper-body, lower-body, or full-body based on movement patterns
- **3D Visualization** -- Render detected poses as a 3D mannequin (cylinders, head, torso) in the browser with Three.js
- **Admin Dashboard** -- Manage users, tiers, pose configs, and trigger analyses from a tabbed control panel

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI (Python 3.13), Uvicorn |
| GPU Service | FastAPI microservice running YOLO26x-Pose (PyTorch + CUDA) |
| Frontend | React 19 + TypeScript (Vite), react-router, React Query, Three.js for 3D — same structure and design system as the Leumeah app |
| Database | PostgreSQL (Google Cloud SQL) |
| Storage | Google Cloud Storage (videos, pose data, model weights) |
| Hosting | Google Cloud Run (serverless containers) |

## Project Structure

```
BachataAI/
├── backend/                     # FastAPI app (HTTP layer)
│   ├── main.py                  # App factory: middleware, routers, SPA
│   ├── deps.py                  # Login / admin dependencies, per-request DB, CSRF guard
│   ├── session.py               # Signed session cookie
│   ├── spa.py                   # Serves frontend/dist with client-side routing fallback
│   ├── helpers.py               # serialize(), error helpers, GPU service auth
│   └── routers/                 # auth, videos (library), analysis, admin, poc
├── frontend/                    # React app (Vite + TypeScript)
│   └── src/
│       ├── main.tsx             # Routes
│       ├── layout/              # App shell (sidebar, top bar), account dialog
│       ├── ui/                  # Shared UI kit (from Leumeah)
│       ├── styles/              # Design tokens + base styles
│       └── pages/               # Landing, Login, Studio, Control
├── core/                        # Business logic and data access
│   ├── adapters/                # Data layer (repository pattern, psycopg2)
│   ├── startup.py               # Migrations + admin seed on server start
│   ├── security.py              # Session secret / cookie flags
│   ├── pose_features.py         # 14-dim feature vectors (joint angles + limb directions)
│   ├── pose_matching.py         # DTW-based move search
│   ├── pose_3d.py               # Perspective-corrected 3D pose features
│   └── classification.py        # Upper/lower/full body classifier
├── pose-service/                # GPU microservice (FastAPI)
├── migrations/                  # PostgreSQL schema (auto-run on startup)
├── tests/                       # Pytest suite
├── Dockerfile                   # Two-stage: build React, then Python app
├── dev.bat                      # Local dev startup
└── deploy.bat                   # Cloud Run deployment (from a clean copy of HEAD)
```

## Data Flow

```
Browser ─→ Upload Video ─→ FastAPI ─→ Google Cloud Storage
        ─→ Trigger Analysis ─→ FastAPI ─→ GPU Service (FastAPI + YOLO)
                                              ├─ Process video frames
                                              └─ Write pose JSON to GCS
        ─→ Poll Progress ─→ FastAPI ─→ GCS progress file
        ─→ View 3D / Search Moves ─→ FastAPI ─→ Feature extraction ─→ DTW matching
```

## Getting Started

### Prerequisites

- Python 3.13+
- Node.js 24+
- PostgreSQL
- Google Cloud credentials (for GCS and Cloud SQL)
- NVIDIA GPU + CUDA (for the pose service)

### Local Development

```bash
# Create virtual environment & install deps
make venv
make install

# Configure database credentials in core/adapters/db.json

# Build the React app and start FastAPI (http://localhost:8000)
dev.bat

# Optional, for hot reload of the React app: then open http://localhost:5173
cd frontend && npm run dev
```

Tests: `make test` (pytest, no DB needed) and `make lint` (TypeScript + oxlint).

### Environment Variables

| Variable | Purpose |
|----------|---------|
| `POSE_SERVICE_URL` | URL of the GPU pose detection service |
| `CLOUD_SQL_CONNECTION_NAME` | Cloud SQL instance connection string |
| `DB_NAME`, `DB_USER`, `DB_PASS` | Database credentials |
| `SECRET_KEY` | Signs the login cookie (required in Cloud Run; Secret Manager `bachata-secret-key`) |
| `MODEL_BUCKET`, `MODEL_BLOB` | GCS location of the YOLO model weights |

### Deploy to Cloud Run

```bash
deploy.bat
```

## Configuration

App-wide settings live in `default_app_config.json` and can be edited from the **Config** tab in the admin dashboard. Key sections:

| Section | What it controls |
|---------|-----------------|
| `rendering` | Skeleton line width, dot radius, per-person colors (lead/follow) |
| `weight_arrow` | Weight-shift arrow overlay (thresholds, scaling, shadow) |
| `speed_graph` | Movement speed graph dimensions and smoothing |
| `analysis` | Frame sampling rate, resolution, timeouts, progress poll interval |
| `matching` | DTW candidate limit, top-K results, window ratio bounds |
| `classification` | Upper/lower/full body detection thresholds |
| `ui` | Page size, thumbnail dimensions |

Pose detection hyperparameters (model size, confidence, tracking) are configured separately in `pose-service/default_config.json`.
