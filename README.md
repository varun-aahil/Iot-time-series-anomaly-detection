# IoT Anomaly Monitor

LSTM autoencoder anomaly detection on the Server Machine Dataset (SMD), served by a FastAPI backend with a React real-time dashboard.

\backend/    FastAPI backend, model inference, scoring, thresholds, evaluation tools, and trained model artifacts
frontend/   React dashboard (built with TanStack Start, Tailwind CSS, and Plotly)
\
## Prerequisites

- **Python 3.10+**
- **Node.js 22+** and **npm 10+**

## Quick Start

### 1. Backend Setup

\\ash
cd backend
python -m venv .venv

# Activate virtual environment:
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# Linux / macOS:        source .venv/bin/activate

pip install -r requirements.txt

# Create .env from template (or set SECRET_KEY, ADMIN_USERNAME, ADMIN_PASSWORD)
cp .env.example .env

# Start the API server (single worker keeps streaming state in memory):
uvicorn app.main:app --host 127.0.0.1 --port 8000
\
The API docs are available at \http://127.0.0.1:8000/docs\.

### 2. Frontend Setup

In a second terminal:

\\ash
cd frontend
npm install
npm run dev
\
Open \http://localhost:8080/\ (or the printed port) and sign in with your admin credentials.

## Model Files

\ackend/artifacts/machine-*.pt\ (28 files) are pre-trained weights, scalers, and tuned thresholds for all 28 SMD machines. They are served directly by the API.

To retrain or benchmark:
- See \ackend/notebook/tune_train_improve.ipynb\ (requires dependencies in \ackend/requirements-train.txt\).

## Running Tests

\\ash
# Backend unit & integration tests
cd backend
pip install -r requirements-dev.txt
pytest

# Frontend tests
cd frontend
npm test
\
## Configuration

- **Backend**: Set environment variables or configure \ackend/.env\ (see \ackend/.env.example\). Key options include \SECRET_KEY\, \ADMIN_USERNAME\, \ADMIN_PASSWORD\, \THRESHOLD_MODE\, and \CORS_ORIGINS\.
- **Frontend**: Optional configuration in \rontend/.env\ (see \rontend/.env.example\). Default API target is \http://localhost:8000\.

For further details, refer to \ackend/README.md\ and \rontend/README.md\.
