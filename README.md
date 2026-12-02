# ProcurePlan Solar

Run the local demo on your laptop. The app uses Docker Compose for PostgreSQL, the API, the web app, and its proxy. You do **not** need to install PostgreSQL separately. Demo data is simulated.

## 1. Install the tools

Install these before opening the project:

| Tool | Version to choose | Download |
| --- | --- | --- |
| Python | **3.13.14** (enable **Add Python to PATH** on Windows) | [Python installer](https://www.python.org/downloads/release/python-31314/) |
| Node.js and npm | **24.x** | [Node.js download](https://nodejs.org/en/download) |
| uv | Project validated with **0.11.26** | [uv installation](https://docs.astral.sh/uv/getting-started/installation/) |
| Docker Desktop, including Compose | Current supported version; start it in **Linux containers** mode | [Docker Desktop installation](https://docs.docker.com/get-docker/desktop/) |
| Git | Any current version, **only if cloning** instead of downloading a ZIP | [Git installation](https://git-scm.com/downloads/) |

On Windows, follow Docker Desktop's WSL 2 setup prompts and restart if requested. Open a **new PowerShell window** after installing the tools. Check that they work:

```powershell
python --version
node --version
npm --version
uv --version
docker compose version
```

## 2. Set up and start

Download or clone this repository. Open PowerShell in the folder containing this README, and **start Docker Desktop**. Then run:

```powershell
python scripts/dev.py bootstrap
python scripts/dev.py doctor
python scripts/dev.py up
python scripts/dev.py seed-demo
python scripts/dev.py smoke
```

The first run downloads dependencies and Docker images, so it can take several minutes. `bootstrap` installs the Python and web packages and creates a private `.env` file. `seed-demo` creates local simulated accounts and projects. Run it once on a fresh setup; it preserves existing demo data on later runs.

Open **http://localhost:3140/login**. The demo email addresses and generated password are in `.runtime/demo-credentials.json` on your laptop. Keep that file and `.env` private; neither belongs in Git.

## Next time

Start Docker Desktop, then run `python scripts/dev.py up`. To stop the app, run `python scripts/dev.py down`. Stopping it keeps your database and uploaded files. If a command fails, check that Docker Desktop is running and run `python scripts/dev.py doctor` again.

On macOS or Linux, use the same project commands with `python3` if `python` is unavailable. Install Docker Desktop or Docker Engine with Compose for your platform first.

For testing, backups, or advanced configuration, see the [operator guide](docs/OPERATOR_GUIDE.md). The [user guide](docs/USER_GUIDE.md) explains the roles and workflow.
