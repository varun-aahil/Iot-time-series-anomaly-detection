# IoT Anomaly Monitor Dashboard

React-based real-time dashboard for the IoT Anomaly Monitor, built with TanStack Start, React, TypeScript, Tailwind CSS, and Plotly.

## Overview

The dashboard visualizes real-time telemetry, model reconstruction errors, dynamic/static threshold alerts, incident tracking, and root cause diagnosis across 28 IoT machines. It connects to the FastAPI backend running at http://localhost:8000 (configurable via VITE_API_BASE_URL).

## Development

Prerequisites: **Node.js 22+** and **npm 10+**.

`sh
cd frontend
npm install
npm test
npm run dev
`

The dev server will run on http://localhost:8080/ (or the next available port).

## Production Build

To build for production:

`sh
# For Node.js standalone server
NITRO_PRESET=node-server npm run build

# Or default Cloudflare preset
npm run build
`

To preview the built application:

`sh
npm run preview
`

## Configuration

Configuration is managed via .env (optional, defaults work out-of-the-box):

- VITE_API_BASE_URL: API backend base URL (default: http://localhost:8000)
- VITE_USE_MOCK: Set to 	rue to run on mock data without requiring a live backend (default: alse)

## Built with

- [TanStack Start](https://tanstack.com/start) & TanStack Router
- [React 19](https://react.dev)
- [TypeScript](https://www.typescriptlang.org)
- [Tailwind CSS](https://tailwindcss.com) & Radix UI
- [Plotly.js](https://plotly.com/javascript/)
- [Lovable](https://lovable.dev)
