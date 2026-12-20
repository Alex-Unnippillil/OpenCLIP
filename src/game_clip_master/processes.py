"""Start console tools without taking foreground focus from a Windows game."""

import subprocess

# Redirection alone doesn't prevent a new console when launched from pythonw.
# Preserve the recorder's process group, pipe ownership and shutdown semantics.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_tool(args, *, creationflags=0, **kwargs):
    return subprocess.run(args, creationflags=creationflags | NO_WINDOW, **kwargs)


def start_tool(args, *, creationflags=0, **kwargs):
    return subprocess.Popen(args, creationflags=creationflags | NO_WINDOW, **kwargs)
