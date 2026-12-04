# ELYSIAN — AI Viva Examiner

A voice-based viva examination app with a FastAPI backend and a React frontend.

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer and npm
- Internet access for the initial dependency installation

The AI model key is optional for local setup. To enable Groq-powered questions and answers, add your own `GROQ_API_KEY` to `backend/.env`. Never commit API keys.

## Run locally on Windows

Clone the repository and open PowerShell in its folder:

```powershell
git clone https://github.com/Manisha-Verma22/AI-Viva-Examiner.git
cd AI-Viva-Examiner
```

### 1. Install and start the backend

From the repository root, create a clean Python environment and install the project dependencies:

```powershell
py -3.10 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install --upgrade pip
backend/.venv/Scripts/python.exe -m pip install -r requirements.txt
```

Create a local settings file from the safe example if you do not already have one:

```powershell
if (-not (Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
```

Seed the local demo database and start the API:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

The API and interactive documentation are at <http://localhost:8000> and <http://localhost:8000/docs>.

### 2. Install and start the frontend

Keep the backend running. Open a second PowerShell window at the repository root and run:

```powershell
cd frontend/AI-Viva-Examiner-Frontend
npm ci
npm run dev
```

Open the Vite URL shown in the terminal, usually <http://localhost:5173>. The frontend connects to the backend at `http://localhost:8000` by default. To change it, set `VITE_API_URL` in `frontend/AI-Viva-Examiner-Frontend/.env.local`.

## Demo accounts

After seeding, sign in with one of these accounts (institution ID 1):

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@nitsikkim.edu` | `Admin@12345` |
| Teacher | `teacher@nitsikkim.edu` | `Teacher@12345` |
| Student | `student@nitsikkim.edu` | `Student@12345` |

The seed command only fills an empty database. To reset and recreate the demo data, run `.\.venv\Scripts\python.exe -m app.seed --reset` from the `backend` folder.

## Notes

- Install Python dependencies using the repository-root `requirements.txt` or `backend/requirements.txt`; both resolve to the backend dependency list. Do not use a global Python environment.
- Install JavaScript dependencies in `frontend/AI-Viva-Examiner-Frontend`, the app's frontend directory. The separate `frontend/` folder is not the dashboard app.
- Groq and online speech services make external requests. They need internet access; Groq features also need a personal API key. Keep credentials in your ignored `.env` file.
- Browser speech recognition and microphone access vary by browser. Use a current Chrome or Edge browser and grant microphone permission when asked.

