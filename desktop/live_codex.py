"""Read-only access to the documented local Codex app-server WebSocket.

Unix sockets carry RFC 6455 frames, unlike the app-server's stdio JSONL
transport. No thread is resumed or subscribed to by this observer.
"""
import base64
import hashlib
import json
import os
import socket
import struct
import time

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_FRAME = 8 * 1024 * 1024


class UnixWebSocket:
    def __init__(self, path, timeout=3):
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.deadline = time.monotonic() + timeout
        self.buffer = bytearray()
        try:
            self._timeout()
            self.socket.connect(str(path))
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            request = (
                "GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n"
                "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                f"Sec-WebSocket-Key: {key}\r\n\r\n"
            )
            self.socket.sendall(request.encode("ascii"))
            while b"\r\n\r\n" not in self.buffer:
                if len(self.buffer) > 16384:
                    raise ValueError("WebSocket response headers too large")
                self._receive()
            head, _, remaining = self.buffer.partition(b"\r\n\r\n")
            self.buffer = bytearray(remaining)
            lines = head.decode("ascii").split("\r\n")
            headers = dict(line.lower().split(":", 1) for line in lines[1:] if ":" in line)
            expected = base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")
            # Header names are insensitive; the base64 value is case-sensitive.
            accept = next((line.split(":", 1)[1].strip() for line in lines[1:]
                           if line.lower().startswith("sec-websocket-accept:")), "")
            if not lines[0].startswith("HTTP/1.1 101 ") or accept != expected:
                raise ValueError("Codex socket did not accept WebSocket upgrade")
            if headers.get("upgrade", "").strip() != "websocket":
                raise ValueError("Missing WebSocket upgrade header")
        except BaseException:
            self.close()
            raise

    def _timeout(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Codex socket deadline exceeded")
        self.socket.settimeout(remaining)

    def _receive(self):
        self._timeout()
        chunk = self.socket.recv(65536)
        if not chunk:
            raise EOFError("Codex disconnected")
        self.buffer.extend(chunk)

    def _read(self, size):
        while len(self.buffer) < size:
            self._receive()
        result = bytes(self.buffer[:size])
        del self.buffer[:size]
        return result

    def _frame(self, opcode, data):
        length = len(data)
        mask = os.urandom(4)
        if length < 126:
            header = bytes((0x80 | opcode, 0x80 | length))
        elif length <= 65535:
            header = bytes((0x80 | opcode, 0xFE)) + struct.pack("!H", length)
        else:
            header = bytes((0x80 | opcode, 0xFF)) + struct.pack("!Q", length)
        self._timeout()
        self.socket.sendall(header + mask + bytes(value ^ mask[i % 4] for i, value in enumerate(data)))

    def send(self, message):
        self._frame(1, json.dumps(message, separators=(",", ":")).encode("utf-8"))

    def receive(self):
        data = bytearray()
        fragmented = False
        while True:
            first, second = self._read(2)
            final, opcode = bool(first & 0x80), first & 0x0F
            if first & 0x70 or second & 0x80:
                raise ValueError("Unsupported WebSocket frame")
            size = second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self._read(8))[0]
            if size > MAX_FRAME or len(data) + size > MAX_FRAME:
                raise ValueError("Oversized Codex WebSocket message")
            payload = self._read(size)
            if opcode == 8:
                raise EOFError("Codex closed the WebSocket")
            if opcode == 9:
                self._frame(10, payload)
                continue
            if opcode == 10:
                continue
            if (opcode == 1 and not fragmented) or (opcode == 0 and fragmented):
                data.extend(payload)
                if final:
                    message = json.loads(data)
                    if isinstance(message, dict):
                        return message
                    raise ValueError("Unexpected Codex message")
                fragmented = True
                continue
            raise ValueError("Unsupported WebSocket message")

    def close(self):
        self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        self.close()


def initialize(connection):
    connection.send({"id": 0, "method": "initialize", "params": {
        "clientInfo": {"name": "agent-desktop", "title": "Agent Desktop", "version": "1.1.0"},
        "capabilities": {"experimentalApi": True},
    }})
    while True:
        reply = connection.receive()
        if reply.get("id") == 0:
            if "result" not in reply:
                raise ValueError("App-server initialization failed")
            break
    connection.send({"method": "initialized"})


def request_many(connection, requests):
    pending = {request["id"] for request in requests}
    for request in requests:
        connection.send(request)
    results = {}
    try:
        while pending:
            reply = connection.receive()
            request_id = reply.get("id")
            # Ignore unrelated notifications and server requests. This observer
            # never decides approvals or supplies input on another client's behalf.
            if request_id in pending and ("result" in reply or "error" in reply):
                pending.remove(request_id)
                if "result" in reply:
                    results[request_id] = reply["result"]
    except (TimeoutError, EOFError, OSError, ValueError):
        pass
    return results


def daemon_snapshot(path, include_quota=False, timeout=2.5):
    """Return status only for threads actually loaded by this server."""
    if not path.is_socket():
        return None
    try:
        with UnixWebSocket(path, timeout) as connection:
            initialize(connection)
            requests = [{"id": 1, "method": "thread/loaded/list", "params": {"limit": 100}}]
            if include_quota:
                requests.append({"id": 2, "method": "account/rateLimits/read"})
            results = request_many(connection, requests)
            if 1 not in results:
                return None
            ids = [thread for thread in results[1].get("data", []) if isinstance(thread, str)]
            reads = [{"id": index + 10, "method": "thread/read",
                      "params": {"threadId": thread, "includeTurns": False}}
                     for index, thread in enumerate(ids[:100])]
            details = request_many(connection, reads)
            threads = [value["thread"] for value in details.values()
                       if isinstance(value.get("thread"), dict)]
            return {"threads": threads, "loaded": len(ids), "quota": results.get(2)}
    except (OSError, EOFError, ValueError, TimeoutError):
        return None
