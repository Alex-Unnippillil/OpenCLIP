"""Independent, local-first gameplay analysis and editing."""

import os

# The runtime and its converter read this on import, including in spawned workers.
os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
