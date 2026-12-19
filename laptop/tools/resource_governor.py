"""Local Resource Governor: monitors CPU, RAM, Disk, and NVIDIA GPU."""
from __future__ import annotations

import shutil
import subprocess
from typing import Any, Dict, List

import psutil

from config import load_config


class ResourceGovernor:
    def __init__(self, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or load_config()
        self.limits = self.cfg.get("resource_governor", {})

    def _gpu_stats(self) -> Dict[str, Any]:
        if not shutil.which("nvidia-smi"):
            return {"available": False}
        try:
            out = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                timeout=4,
                stderr=subprocess.DEVNULL,
            ).strip()
            if not out:
                return {"available": False}
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            return {
                "available": True,
                "name": parts[0],
                "vram_used_mb": int(float(parts[1])),
                "vram_total_mb": int(float(parts[2])),
                "utilization_pct": int(float(parts[3])),
                "temp_c": int(float(parts[4])),
            }
        except Exception as exc:
            return {"available": False, "error": str(exc)}

    def snapshot(self) -> Dict[str, Any]:
        cpu_pct = psutil.cpu_percent(interval=0.2)
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(".")
        gpu = self._gpu_stats()

        warnings: List[str] = []
        status = "OK"

        cpu_warn = float(self.limits.get("cpu_warn_pct", 85.0))
        ram_warn = float(self.limits.get("ram_warn_pct", 85.0))
        ram_hard = float(self.limits.get("ram_hard_pct", 93.0))
        disk_min = float(self.limits.get("disk_min_free_gb", 10.0))

        free_disk_gb = round(disk.free / (1024 ** 3), 2)
        if cpu_pct >= cpu_warn:
            warnings.append(f"High CPU usage ({cpu_pct:.1f}%)")
            status = "WARN"
        if vm.percent >= ram_hard:
            warnings.append(f"Critical RAM usage ({vm.percent:.1f}%)")
            status = "CRITICAL"
        elif vm.percent >= ram_warn:
            warnings.append(f"High RAM usage ({vm.percent:.1f}%)")
            if status != "CRITICAL":
                status = "WARN"
        if free_disk_gb < disk_min:
            warnings.append(f"Low disk free space ({free_disk_gb} GB)")
            if status == "OK":
                status = "WARN"

        return {
            "status": status,
            "warnings": warnings,
            "cpu_pct": round(cpu_pct, 1),
            "cpu_cores": psutil.cpu_count(logical=True),
            "ram_used_gb": round((vm.total - vm.available) / (1024 ** 3), 2),
            "ram_free_gb": round(vm.available / (1024 ** 3), 2),
            "ram_total_gb": round(vm.total / (1024 ** 3), 2),
            "ram_pct": round(vm.percent, 1),
            "disk_free_gb": free_disk_gb,
            "gpu": gpu,
        }

    def can_run_heavy_task(self) -> tuple[bool, str]:
        snap = self.snapshot()
        if snap["status"] == "CRITICAL":
            return False, "; ".join(snap["warnings"])
        return True, "Resources within safe operating limits"
