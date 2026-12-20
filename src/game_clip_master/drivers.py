import json
import os
import re
import subprocess
import sys

from .processes import run_tool


def intel_npu_driver():
    if sys.platform != "win32":
        return None
    shell = os.path.join(
        os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
    )
    query = (
        "Get-CimInstance Win32_PnPSignedDriver | Where-Object {"
        "$_.DeviceName -match 'Intel.*(AI Boost|NPU|Neural Processing)' } | "
        "Select-Object -First 1 DeviceName,DriverVersion | ConvertTo-Json -Compress"
    )
    try:
        data = run_tool(
            [shell, "-NoProfile", "-NonInteractive", "-Command", query],
            capture_output=True,
            text=True,
            timeout=12,
            check=True,
        )
        return json.loads(data.stdout) if data.stdout.strip() else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def driver_support():
    """Read the driver's advertised CUDA API level, not the installed toolkit version."""
    try:
        raw = run_tool(
            ["nvidia-smi"], timeout=10, capture_output=True, text=True, errors="replace", check=True
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {"supports_13_2": False, "error": "nvidia-smi unavailable"}
    api = re.search(r"CUDA Version:\s*(\d+)\.(\d+)", raw)
    driver = re.search(r"Driver Version:\s*([\d.]+)", raw)
    return {
        "version": driver[1] if driver else None,
        "cuda_api": ".".join(api.groups()) if api else None,
        "supports_13_2": bool(api and tuple(map(int, api.groups())) >= (13, 2)),
    }
