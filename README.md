# jarvis-go

SURESH

This repository keeps the existing phone app (`index.html`, `go_shim.js`) and adds the laptop JARVIS system in `laptop/`.

## Laptop install

On the Windows laptop, from this folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\INSTALL.ps1
```

That copies the laptop system to `%USERPROFILE%\JARVIS_10`, creates `.venv`, installs the free local packages, and runs the smoke test.

Start the command center:

```powershell
cd $env:USERPROFILE\JARVIS_10
.\.venv\Scripts\python.exe jarvis.py --api
```

Open `http://127.0.0.1:8765`. The API token is created in `JARVIS_10\data\api_token.txt`.

Live trading stays off. Paper trades are blocked when the market quote is offline.

