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
| Backend | Flask (Python 3.11), Gunicorn |
| GPU Service | FastAPI microservice running YOLO26x-Pose (PyTorch + CUDA) |
| Frontend | Jinja2 templates, vanilla JS, Three.js for 3D |
| Database | PostgreSQL (Google Cloud SQL) |
| Storage | Google Cloud Storage (videos, pose data, model weights) |
| Hosting | Google Cloud Run (serverless containers) |

## Project Structure

```
BachataAI/
├── core/                        # Main Flask application
│   ├── app.py                   # App factory, auth, DB migrations
│   ├── adapters/                # Data layer (repository pattern)
│   │   ├── repository.py        # DB connection pooling & generic ops
│   │   ├── users.py             # User CRUD & auth
│   │   ├── videos.py            # Video metadata
│   │   ├── folders.py           # Folder hierarchy
│   │   ├── analyses.py          # Pose analysis tracking
│   │   ├── tiers.py             # Subscription tiers
│   │   └── storage.py           # Google Cloud Storage helpers
│   ├── api/                     # Flask Blueprint routes
│   │   ├── auth.py              # Login / logout
│   │   ├── videos.py            # Video browser UI + REST API
│   │   ├── analysis.py          # Pose detection & matching API
│   │   ├── admin.py             # Admin dashboard
│   │   └── poc.py               # Proof-of-concept routes
│   ├── pose_features.py         # 14-dim feature vectors (joint angles + limb directions)
│   ├── pose_matching.py         # DTW-based move search
│   ├── pose_3d.py               # Perspective-corrected 3D pose features
│   ├── classification.py        # Upper/lower/full body classifier
│   ├── templates/               # Jinja2 HTML templates
│   └── static/                  # CSS & JS assets
├── pose-service/                # GPU microservice (FastAPI)
│   ├── server.py                # /detect and /analyze endpoints
│   └── default_config.json      # YOLO model hyperparameters
├── migrations/                  # PostgreSQL schema (auto-run on startup)
├── tests/                       # Pytest test suite
├── default_app_config.json      # App-wide config (rendering, matching, analysis)
├── requirements.txt             # Python dependencies
├── Dockerfile                   # Docker image (Python 3.11)
├── dev.bat                      # Local dev startup
└── deploy.bat                   # Cloud Run deployment
```

## Data Flow

```
Browser ─→ Upload Video ─→ Flask ─→ Google Cloud Storage
        ─→ Trigger Analysis ─→ Flask ─→ GPU Service (FastAPI + YOLO)
                                              ├─ Process video frames
                                              └─ Write pose JSON to GCS
        ─→ Poll Progress ─→ Flask ─→ GCS progress file
        ─→ View 3D / Search Moves ─→ Flask ─→ Feature extraction ─→ DTW matching
```

## Getting Started

### Prerequisites

- Python 3.11+
- PostgreSQL
- Google Cloud credentials (for GCS and Cloud SQL)
- NVIDIA GPU + CUDA (for the pose service)

### Local Development

```bash
# Create virtual environment & install deps
make venv
make install

# Configure database credentials in core/adapters/db.json

# Start the Flask app (runs on http://localhost:5002)
dev.bat
```

There are no default credentials. On a fresh local database, set `PASO_BOOTSTRAP_ADMIN_PASSWORD` for the first start, or create/reset a user with `python -m scripts.set_password <username> [--create-admin]` (prompts; nothing is printed). Set `SECRET_KEY` to keep sessions across restarts (required on Cloud Run).

### Environment Variables

| Variable | Purpose |
|----------|---------|
| `POSE_SERVICE_URL` | URL of the GPU pose detection service |
| `CLOUD_SQL_CONNECTION_NAME` | Cloud SQL instance connection string |
| `DB_NAME`, `DB_USER`, `DB_PASS` | Database credentials |
| `MODEL_BUCKET`, `MODEL_BLOB` | GCS location of the YOLO model weights |
| `SECRET_KEY` | Session signing key (required in production, from Secret Manager) |
| `SIGNING_SERVICE_ACCOUNT` | Optional: service account used to sign short-lived media URLs |
| `SIGNED_URL_TTL_SEC` | Optional: lifetime of signed media URLs (default 4 h) |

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
