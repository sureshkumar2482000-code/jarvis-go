# JARVIS 10.0 — Android Companion Plan

`api_server.py` already exposes the local REST API needed for an Android phone companion:

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Liveness check |
| `/status` | GET | CPU/RAM/GPU, Ollama status, emergency stop state, paper portfolio |
| `/chat` | POST | Bilingual English + Tamil Master Agent chat (`{"message": "..."}`) |
| `/trade/analyze` | POST | Run 9-agent paper trading consensus (`{"symbol": "AAPL"}`) |
| `/emergency-stop` | POST | Remotely trigger/clear `STOP.flag` (`{"stopped": true, "reason": "Phone stop"}`) |

## Recommended Next Steps to Connect Your Android Phone
1. **Private LAN / Tailscale Tunnel (Free):** Install Tailscale on both Windows and Android (or bind `config.json -> api.host` to `0.0.0.0` on your home Wi-Fi with a bearer token middleware). Never expose port 8765 directly to the public internet.
2. **Fastest No-Build Client:** Use a lightweight PWA/HTML page served by FastAPI or an Android shortcuts/HTTP widget app pointing to `http://<laptop-tailscale-ip>:8765/chat` and `/emergency-stop`.
3. **Full Android App (Phase 3):** Build a minimal Kotlin / Flutter / Termux client with Android SpeechRecognizer (Tamil `ta-IN` + English `en-IN`) posting transcriptions to `/chat` and speaking replies via Android TTS.
