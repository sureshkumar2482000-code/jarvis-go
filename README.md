# jarvis-go

SURESH

This repository keeps the existing phone app (`index.html`, `go_shim.js`) and adds the laptop JARVIS system in `laptop/`.

## Laptop install

Do not use a zip. Windows Defender removed the previous zip package. Install from this source folder:

```powershell
python install_jarvis.py
```

That backs up an existing `%USERPROFILE%\JARVIS_10` folder, copies the laptop system, creates `.venv`, installs the free local packages, and runs the safety tests.

Start the command center:

```powershell
cd $env:USERPROFILE\JARVIS_10
.\.venv\Scripts\python.exe jarvis.py --api
```

Open `http://127.0.0.1:8765`. The API token is created in `JARVIS_10\data\api_token.txt`.

Live trading stays off. Paper trades are blocked when the market quote is offline.

