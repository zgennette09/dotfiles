"""Regression tests for the real local app-server transport and status mapping."""
import base64
import hashlib
import json
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from live_codex import daemon_snapshot, GUID
from sources import apply_live_status


def read_client_message(stream):
    first, second = stream.read(2)
    assert first == 0x81 and second & 0x80
    size = second & 0x7F
    if size == 126:
        size = struct.unpack("!H", stream.read(2))[0]
    elif size == 127:
        size = struct.unpack("!Q", stream.read(8))[0]
    mask = stream.read(4)
    data = stream.read(size)
    return json.loads(bytes(value ^ mask[i % 4] for i, value in enumerate(data)))


def server_reply(connection, message):
    data = json.dumps(message).encode()
    header = bytes((0x81, len(data))) if len(data) < 126 else bytes((0x81, 126)) + struct.pack("!H", len(data))
    connection.sendall(header + data)


class LiveCodexTest(unittest.TestCase):
    def test_unix_websocket_and_loaded_thread_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "codex.sock"
            listener = socket.socket(socket.AF_UNIX)
            listener.bind(str(path))
            listener.listen(1)
            errors = []

            def serve():
                try:
                    with listener.accept()[0] as connection, connection.makefile("rb") as stream:
                        headers = {}
                        self.assertEqual(stream.readline().strip(), b"GET / HTTP/1.1")
                        while line := stream.readline().strip():
                            key, value = line.split(b":", 1)
                            headers[key.lower()] = value.strip()
                        accept = base64.b64encode(hashlib.sha1(headers[b"sec-websocket-key"] + GUID.encode()).digest())
                        connection.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")
                        initialize = read_client_message(stream)
                        self.assertEqual(initialize["method"], "initialize")
                        server_reply(connection, {"id": 0, "result": {}})
                        self.assertEqual(read_client_message(stream)["method"], "initialized")
                        loaded = read_client_message(stream)
                        self.assertEqual(loaded["method"], "thread/loaded/list")
                        server_reply(connection, {"method": "thread/status/changed", "params": {}})
                        server_reply(connection, {"id": loaded["id"], "result": {"data": ["child"]}})
                        read = read_client_message(stream)
                        self.assertEqual(read["method"], "thread/read")
                        self.assertFalse(read["params"]["includeTurns"])
                        thread = {"id": "child", "parentThreadId": "parent",
                                  "status": {"type": "active", "activeFlags": ["waitingOnApproval"]}}
                        server_reply(connection, {"id": read["id"], "result": {"thread": thread}})
                except BaseException as error:
                    errors.append(error)
                finally:
                    listener.close()

            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            snapshot = daemon_snapshot(path)
            worker.join(timeout=3)
            self.assertFalse(errors)
            self.assertEqual(snapshot["loaded"], 1)
            tasks = []
            apply_live_status(tasks, snapshot["threads"])
            self.assertEqual(tasks[0]["status"], "Waiting for approval")
            self.assertEqual(tasks[0]["parent"], "parent")

    def test_approval_input_and_private_session(self):
        mappings = [
            ([], "Running"),
            (["waitingOnApproval"], "Waiting for approval"),
            (["waitingOnUserInput"], "Waiting for input"),
            (["waitingOnApproval", "waitingOnUserInput"], "Waiting for approval + input"),
        ]
        for flags, expected in mappings:
            tasks = [{"id": "id", "status": "Unverified active"}]
            apply_live_status(tasks, [{"id": "id", "status": {"type": "active", "activeFlags": flags}}])
            self.assertEqual(tasks[0]["status"], expected)
        private = [{"id": "private", "status": "Unverified active"}]
        apply_live_status(private, [{"id": "private", "status": {"type": "notLoaded"}}])
        self.assertEqual(private[0]["status"], "Unverified active")
        self.assertNotIn("live_owner", private[0])


if __name__ == "__main__":
    unittest.main()
