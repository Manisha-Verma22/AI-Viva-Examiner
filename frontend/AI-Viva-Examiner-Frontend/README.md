# AI Viva Examiner frontend

This is the React + TypeScript dashboard for the ELYSIAN API.

## Requirements

- Node.js 18 or newer
- npm
- The FastAPI backend running at `http://localhost:8000`

## Install and run

From this directory:

```bash
npm ci
npm run dev
```

Open the local URL printed by Vite, usually <http://localhost:5173>. The app expects the backend at `http://localhost:8000` by default. To use a different API address, create `.env.local` with:

```dotenv
VITE_API_URL=http://localhost:8000
```

Microphone and speech features depend on browser support and permissions. AI responses and online voice providers may require internet access and provider credentials configured on the backend.
