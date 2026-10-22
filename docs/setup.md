# Setup guide

This walks through a first-time setup on Windows, macOS or Linux, then covers common problems.

## 1. Install the tools

| Tool | Check | Get it |
| --- | --- | --- |
| Python 3.11+ (3.12 recommended) | `python --version` (Windows: `py --version`) | <https://www.python.org/downloads/> — on Windows tick "Add python.exe to PATH" |
| Node.js 20+ | `node --version` | <https://nodejs.org> (LTS) |
| Git | `git --version` | <https://git-scm.com> |
| Ollama | `ollama --version` | <https://ollama.com/download> |

## 2. Install and test Ollama

1. Install Ollama. On Windows and macOS the installer starts it in the background (look for the llama icon in the
   system tray / menu bar). On Linux the install script sets it up as a service:
   `curl -fsSL https://ollama.com/install.sh | sh`.
2. Download a model. Pick by memory (see the table in the README). For most laptops:

   ```bash
   ollama pull llama3.2:3b
   ```

3. Check it answers:

   ```bash
   ollama list                          # the model should be listed
   ollama run llama3.2:3b "Say hello"   # prints a reply
   curl http://localhost:11434/api/version
   ```

If `ollama` reports it cannot connect, start the server with `ollama serve` (or open the Ollama app) and try again.

## 3. Backend

Open the project folder in VS Code, then open a terminal (**Terminal → New Terminal**).

**Windows (PowerShell)**

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

If PowerShell refuses to run `Activate.ps1`, run this once and try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

**macOS / Linux**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Edit `backend/.env` and set the model you pulled:

```
OLLAMA_MODEL=llama3.2:3b
```

Start the API:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

You should see `startup env=development ollama=http://localhost:11434 model=llama3.2:3b`. Visit
<http://127.0.0.1:8000/docs> to explore the API.

In VS Code, select the interpreter at `backend/.venv` (**Ctrl/Cmd+Shift+P → Python: Select Interpreter**) so the
editor and test explorer use it.

## 4. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. Vite forwards `/api` requests to the backend on port 8000. To point it elsewhere, set
`VITE_BACKEND_URL` before `npm run dev`.

## 5. Confirm everything works

Open **Pre-flight check** in the menu. All of Backend, Database, Ollama and Local model should show a green tick. Click
**Run test prompt**; the model's reply appears and the fifth tick turns green. The first prompt may take 10–60 seconds
while the model loads.

Then run the tests:

```bash
cd backend && pytest
cd ../frontend && npm test
```

## Updating to a new version

After replacing the project files with a newer version, install any new dependencies and restart:

```bash
cd backend
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
cd frontend
npm install
npm run dev
```

Database changes are applied automatically when the backend starts. If a new version adds settings to
`backend/.env.example` (for example the optional job-source keys in Phase 3), copy the lines you want into your
own `backend/.env`. Your `backend/.env` and `backend/data/` are
not part of the download, so keep them when you copy new files in.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| "CareerPilot can't reach its backend" banner | The API isn't running. Start it from `backend/` with the `uvicorn` command, with the virtual environment active, then click **Try again**. |
| "This address isn't allowed" (`invalid_host`) | Open CareerPilot at `http://127.0.0.1:5173` or `http://localhost:5173`. Other host names are refused on purpose (see `ALLOWED_HOSTS`). |
| "Changes can only be made from CareerPilot itself" (`forbidden_origin`) | The request came from another website or a local file. Use the CareerPilot page, or send the request without an `Origin` header (curl does this). |
| "Ollama is not reachable" | Open the Ollama app or run `ollama serve`. Check `OLLAMA_BASE_URL` in `backend/.env`. |
| "No local model is configured" | Set `OLLAMA_MODEL` in `backend/.env` and restart the backend. |
| "The model '…' is not installed" | Run `ollama pull <name>`, or set `OLLAMA_MODEL` to a name from `ollama list`. |
| Test prompt times out | The model is still loading or too large for your machine. Try again, use a smaller model, or raise `OLLAMA_TIMEOUT_SECONDS`. |
| `ModuleNotFoundError: app` | Run `uvicorn` and `pytest` from inside the `backend/` folder. |
| Port 8000 or 5173 already in use | Stop the other process, or start uvicorn with `--port 8001` and run the frontend with `VITE_BACKEND_URL=http://127.0.0.1:8001`. |
| "This PDF has no selectable text" | The PDF is a scanned image. Export your resume from Word or Google Docs as PDF or .docx instead. |
| Reading a resume times out | Use a smaller model, or raise `OLLAMA_EXTRACTION_TIMEOUT_SECONDS` in `backend/.env` and restart the backend. |
| Profile draft is thin or misses sections | Try a larger general-purpose model. Coding models are weaker at reading prose. |
| `pip install` fails building `lxml` or `PyMuPDF` | Your Python is newer than the published packages. Install Python 3.13, recreate `.venv` with `python3.13 -m venv .venv`, and install again. |
| A job source says "refused the request (HTTP 401)" | The key in `backend/.env` is wrong or not yet active. Copy it again from the provider's site and restart the backend. |
| "Greenhouse has no board called …" | Check the company name in **Settings → Job sources**: open the company's careers page and copy the part after `greenhouse.io/`. |
| A source shows "Showing results fetched at …" | It was asked recently, so CareerPilot reused the stored results to respect the source's limits. Remotive is asked at most every 6 hours. |
| No jobs appear after a search | Check the search summary: sources may need keys, or your roles may be too narrow. Try "All countries" in the filter, or add roles and company boards in Settings. |
| Start again with an empty database | Use **Settings → Your data → Delete everything**. Or stop the backend and delete `backend/data/careerpilot.db`; it is recreated on next start. |
| Check that everything works after a change | From the project folder: `bash scripts/check.sh`. |
