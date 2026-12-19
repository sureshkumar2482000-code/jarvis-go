"""Local Tamil + English Voice (STT / TTS / Wake Word) for JARVIS 10.0."""
from __future__ import annotations

import importlib.util
import shutil
from typing import Any, Dict

from config import load_config


class VoiceEngine:
    def __init__(self, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or load_config()
        self.vcfg = self.cfg.get("voice", {})

    def status(self) -> Dict[str, Any]:
        has_pyttsx3 = importlib.util.find_spec("pyttsx3") is not None
        has_whisper = importlib.util.find_spec("faster_whisper") is not None
        has_piper = importlib.util.find_spec("piper") is not None or shutil.which("piper") is not None
        has_wakeword = importlib.util.find_spec("openwakeword") is not None
        has_ffmpeg = shutil.which("ffmpeg") is not None

        voices_found = []
        tamil_tts_voice = False
        if has_pyttsx3:
            try:
                import pyttsx3  # type: ignore

                engine = pyttsx3.init()
                for v in engine.getProperty("voices") or []:
                    name = getattr(v, "name", str(v))
                    voices_found.append(name)
                    if "tamil" in name.lower() or "ta-in" in name.lower() or "valluvar" in name.lower():
                        tamil_tts_voice = True
                engine.stop()
            except Exception:
                pass

        return {
            "wake_word": self.vcfg.get("wake_word", "jarvis"),
            "languages": self.vcfg.get("languages", ["en", "ta"]),
            "tts_pyttsx3_ready": has_pyttsx3,
            "tts_piper_ready": has_piper,
            "tts_voices_count": len(voices_found),
            "tts_tamil_voice_detected": tamil_tts_voice,
            "stt_faster_whisper_ready": has_whisper,
            "wake_word_engine_ready": has_wakeword,
            "ffmpeg_on_path": has_ffmpeg,
            "next_steps": [
                "Install ffmpeg (winget install Gyan.FFmpeg) for local audio STT capture." if not has_ffmpeg else "ffmpeg ready.",
                "Install faster-whisper (best on Python 3.11/3.12 if 3.14 wheel unavailable) for offline Tamil+English STT." if not has_whisper else "faster-whisper ready.",
                "Optional: add Tamil Windows Speech pack or Piper Tamil ONNX voice for native Tamil TTS." if not tamil_tts_voice else "Tamil TTS voice detected.",
            ],
        }

    def speak(self, text: str, lang: str = "en") -> Dict[str, Any]:
        try:
            import pyttsx3  # type: ignore

            engine = pyttsx3.init()
            engine.setProperty("rate", int(self.vcfg.get("tts_rate", 175)))
            if lang == "ta":
                for v in engine.getProperty("voices") or []:
                    if "tamil" in getattr(v, "name", "").lower():
                        engine.setProperty("voice", v.id)
                        break
            engine.say(text)
            engine.runAndWait()
            return {"ok": True, "backend": "pyttsx3", "lang": lang}
        except Exception as exc:
            return {"ok": False, "backend": "none", "error": str(exc)}

    def transcribe_audio(self, audio_path: str, language: str | None = None) -> Dict[str, Any]:
        if importlib.util.find_spec("faster_whisper") is None:
            return {
                "ok": False,
                "error": "faster-whisper is not installed yet. Install faster-whisper + ffmpeg for local Tamil/English STT.",
            }
        try:
            from faster_whisper import WhisperModel  # type: ignore

            model_size = self.vcfg.get("stt_model", "base")
            model = WhisperModel(model_size, device="auto", compute_type="int8")
            segments, info = model.transcribe(audio_path, language=language)
            text = " ".join(seg.text.strip() for seg in segments).strip()
            return {
                "ok": True,
                "language": info.language,
                "probability": round(float(info.language_probability), 3),
                "text": text,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
