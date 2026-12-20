"""OBS Studio 5.x control channel. Video and audio stay in OBS's native pipeline."""

import base64
import hashlib
import json
import time

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkProxy
from PySide6.QtWebSockets import QWebSocket

from ..media import VIDEO, local_path
from ..recording import add_media
from ..storage import Store

OUTPUTS = 1 << 6


def identify(hello, password):
    """OBS WebSocket RPC 1, subscribed only to output notifications."""
    data = {"rpcVersion": 1, "eventSubscriptions": OUTPUTS}
    if auth := hello.get("authentication"):
        if not password:
            raise ValueError("Enter the password from OBS WebSocket Server Settings.")

        def digest(value):
            return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode("ascii")

        data["authentication"] = digest(digest(password + auth["salt"]) + auth["challenge"])
    return data


def import_replay(library, folder, saved, fps, marker=None):
    """Index only a completed video under the user's selected OBS output directory."""
    source = local_path(saved)
    if not source.is_absolute() or source.suffix.lower() not in VIDEO:
        raise ValueError("OBS must save a supported local video such as MKV or MP4.")
    source = local_path(source.resolve(strict=True))
    if not source.is_relative_to(folder) or not source.is_file():
        raise ValueError("Replay outside the selected OBS folder. Check the recording path.")
    with Store(library) as store:
        label, after = marker or ("OBS Replay", None)
        return add_media(store, source, label, source="OBS Studio", fps=fps, seconds_after=after)


def performance(stats, previous):
    """Show recent frame losses, not the sum since the user launched OBS."""
    labels = []
    for key, label in (("render", "render"), ("output", "output")):
        total = stats[key + "TotalFrames"] - previous[key + "TotalFrames"]
        missed = stats[key + "SkippedFrames"] - previous[key + "SkippedFrames"]
        if total > 0 and missed >= 0:
            labels.append(f"{missed / total:.1%} {label} skips")
    return "   ·   ".join(
        [
            f"{stats['activeFps']:.1f} fps",
            f"{stats['averageFrameRenderTime']:.2f} ms/frame",
            *labels,
        ]
    )


class ObsLink(QObject):
    """Small event-driven adapter using Qt's C++ socket and timers on the UI thread."""

    changed = Signal()
    saved = Signal(str)
    error = Signal(str)
    stats = Signal(str)
    closed = Signal(str)

    def __init__(self, parent, port, password):
        super().__init__(parent)
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid local OBS port.")
        self.password = password
        self.active = None
        self.fps = 30
        self.stage = "hello"
        self.requests = {}
        self.number = 0
        self.saving = False
        self.previous = None
        self.marker = None
        self.socket = QWebSocket(parent=self)
        self.socket.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.socket.setMaxAllowedIncomingMessageSize(65536)
        self.socket.textMessageReceived.connect(self.receive)
        self.socket.disconnected.connect(self.disconnected)
        self.socket.errorOccurred.connect(
            lambda *_: self.close("Cannot reach OBS. Check the WebSocket server and port.")
        )
        self.timer = QTimer(self, interval=3000)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.started = time.monotonic()
        self.socket.open(QUrl(f"ws://127.0.0.1:{port}"))

    def disconnected(self):
        code = self.socket.closeCode()
        if getattr(code, "value", code) == 4009:
            self.close("OBS authentication failed. Check the WebSocket password.")
        else:
            self.close("OBS disconnected. Check OBS for replay status.")

    def close(self, message="Disconnected. OBS keeps its current replay state."):
        if self.stage == "closed":
            return
        self.stage = "closed"
        self.password = ""
        self.timer.stop()
        self.socket.abort()
        self.closed.emit(message)

    def request(self, name):
        if self.stage != "ready" or any(item[0] == name for item in self.requests.values()):
            return
        self.number += 1
        key = str(self.number)
        self.requests[key] = (name, time.monotonic())
        self.socket.sendTextMessage(
            json.dumps({"op": 6, "d": {"requestType": name, "requestId": key}})
        )

    def toggle(self):
        if self.active is None or self.saving:
            return
        name = "StopReplayBuffer" if self.active else "StartReplayBuffer"
        self.active = None
        self.request(name)
        self.changed.emit()

    def save(self, marker=None):
        if (
            self.active
            and not self.saving
            and not any(name == "SaveReplayBuffer" for name, _ in self.requests.values())
        ):
            self.marker = marker
            self.saving = True
            self.save_time = time.monotonic()
            self.request("SaveReplayBuffer")
            self.changed.emit()
            return True
        return False

    def poll(self):
        now = time.monotonic()
        if (self.stage != "ready" and now - self.started > 9) or any(
            now - start > 12 for _, start in self.requests.values()
        ):
            self.close("OBS did not respond. Check the server and reconnect.")
            return
        if self.saving and now - self.save_time > 20:
            self.marker = None
            self.saving = False
            self.error.emit(
                "OBS has not confirmed a save. Check its recording path and free space."
            )
            self.changed.emit()
        self.request("GetStats")

    def receive(self, message):
        try:
            event = json.loads(message)
            op, data = event["op"], event["d"]
            if self.stage == "hello" and op == 0:
                if data.get("authentication") and not self.password:
                    self.close("Enter the password from OBS WebSocket Server Settings.")
                    return
                response = identify(data, self.password)
                self.password = ""
                self.stage = "identify"
                self.socket.sendTextMessage(json.dumps({"op": 1, "d": response}))
            elif self.stage == "identify" and op == 2:
                self.stage = "ready"
                for name in ("GetReplayBufferStatus", "GetVideoSettings", "GetStats"):
                    self.request(name)
            elif self.stage == "ready" and op == 7:
                self.reply(data)
            elif self.stage == "ready" and op == 5:
                if data["eventType"] == "ReplayBufferSaved":
                    path = data["eventData"]["savedReplayPath"]
                    if not isinstance(path, str) or not path:
                        raise ValueError
                    self.saving = False
                    self.saved.emit(path)
                    self.marker = None
                    self.changed.emit()
                elif data["eventType"] == "ReplayBufferStateChanged":
                    self.active = data["eventData"]["outputActive"] is True
                    if not self.active:
                        self.marker = None
                        self.saving = False
                    self.changed.emit()
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
            ArithmeticError,
            RecursionError,
        ):
            self.close("Invalid OBS response. Check the WebSocket version and port.")

    def reply(self, data):
        key = data["requestId"]
        if key not in self.requests:
            return
        name, _ = self.requests.pop(key)
        if name != data["requestType"]:
            raise ValueError
        if data["requestStatus"]["result"] is not True:
            if name == "GetReplayBufferStatus":
                self.close("Check Replay Buffer in OBS Settings → Output.")
                return
            if name == "SaveReplayBuffer":
                self.marker = None
                self.saving = False
            if name in ("StartReplayBuffer", "StopReplayBuffer", "SaveReplayBuffer"):
                self.error.emit(
                    "OBS could not complete the request. Check Replay Buffer and its Save hotkey in OBS."
                )
                self.request("GetReplayBufferStatus")
                self.changed.emit()
            return
        result = data.get("responseData", {})
        if name == "GetReplayBufferStatus":
            self.active = result["outputActive"] is True
            self.changed.emit()
        elif name in ("StartReplayBuffer", "StopReplayBuffer"):
            self.request("GetReplayBufferStatus")
        elif name == "GetVideoSettings":
            fps = round(result["fpsNumerator"] / result["fpsDenominator"])
            if 1 <= fps <= 120:
                self.fps = fps
        elif name == "GetStats":
            self.stats.emit(performance(result, self.previous or result))
            self.previous = result
