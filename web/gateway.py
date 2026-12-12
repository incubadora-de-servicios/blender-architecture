"""The web viewer of the chat: an HTTP gateway to the gRPC chat service, for a browser.

A browser cannot speak gRPC, so this small server (Python standard library + grpcio) keeps one
`Connect` stream to the chat service and gives the browser:

    GET  /                     the page (web/index.html, read again on each request)
    GET  /api/events           Server-Sent Events: a snapshot of the history, then each change
    POST /api/send             {"text": "..."}  -> SendMessage
    POST /api/cancel           {"message_id": "..."}  -> cancel_message on the Connect stream
    GET  /files/<sha3>/<name>  FileService.DownloadFile of a file of the service
    GET  /out/<path>           ./out (read only): the renders of this and earlier runs
    GET  /vendor/<path>        web/vendor: the 3D viewer (model-viewer), so the page needs no network

The page shows the history, the render PNGs, the progress of a render, the links to the files
(house.blend, house.json) and the glTF in a 3D viewer. The chat can also be a service on a
Celaut node, through `nodo tunnel`: CHAT_ADDR=host:port.

    CHAT_ADDR=localhost:50051 WEB_PORT=8080 python3 web/gateway.py

`chat.proto` is read at the start (grpc.protos_and_services, needs grpcio-tools): no stubs.
"""

import base64
import html
import json
import logging
import mimetypes
import os
import queue
import re
import sys
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import grpc
from google.protobuf import json_format

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PROTO_DIR = os.environ.get("CHAT_PROTO_DIR", os.path.join(REPO, "service", "proto"))
OUT_DIR = os.path.realpath(os.environ.get("OUT_DIR", "/out"))
VENDOR_DIR = os.path.join(HERE, "vendor")
sys.path.insert(0, PROTO_DIR)
pb, rpc = grpc.protos_and_services("chat.proto")

SHA3_256_TYPE = bytes.fromhex("a7ffc6f8bf1ed76651c14756a061d662f580ff4de43b49fa82d80a4b80f8434a")
HEX = re.compile(r"[0-9a-f]{64}")
MAX_BODY = 64 << 10
log = logging.getLogger("web")


def b64hex(value):
    return base64.b64decode(value).hex()


def to_json(message):
    """A Message as a dict for the page. Each file gets `url` and `sha3` from its SHA3-256 hash."""
    data = json_format.MessageToDict(message, preserving_proto_field_name=True)
    for part in data.get("content", []):
        for kind in ("file", "image", "audio"):
            if kind not in part:
                continue
            ref = part[kind] if kind == "file" else part[kind].get("file", {})
            for h in ref.get("hashes", []):
                if base64.b64decode(h.get("type", "")) == SHA3_256_TYPE:
                    ref["sha3"] = b64hex(h["value"])
                    name = re.sub(r"[^A-Za-z0-9._-]", "_", ref.get("filename") or "file")
                    ref["url"] = "/files/%s/%s" % (ref["sha3"], name)
    return data


class Mirror:
    """The history of the conversation as the page sees it, kept by one Connect stream."""

    def __init__(self, address):
        self.address = address
        self.channel = grpc.insecure_channel(address, options=(
            ("grpc.max_receive_message_length", 8 << 20),
            ("grpc.keepalive_time_ms", 30_000)))
        self.chat = rpc.ChatServiceStub(self.channel)
        self.files = rpc.FileServiceStub(self.channel)
        self.lock = threading.Lock()
        self.messages = {}  # message_id -> Message
        self.progress = {}  # message_id -> {"progress", "description"}
        self.title = None
        self.connected = False
        self.clients = []
        self.outbox = None
        threading.Thread(target=self.run, daemon=True).start()

    # -- the page side ----------------------------------------------------------------

    def snapshot(self):
        ordered = sorted(self.messages.values(), key=lambda m: m.sequence)
        return {"type": "snapshot", "connected": self.connected, "chat": self.address,
                "title": self.title, "messages": [to_json(m) for m in ordered],
                "progress": self.progress}

    def join(self):
        events = queue.Queue()
        with self.lock:
            events.put(self.snapshot())
            self.clients.append(events)
        return events

    def leave(self, events):
        with self.lock:
            if events in self.clients:
                self.clients.remove(events)

    def _broadcast(self, event):
        for events in self.clients:
            events.put(event)

    def send(self, text):
        request = pb.SendMessageRequest(content=[pb.ContentPart(text=pb.TextContent(text=text))],
                                        idempotency_key=uuid.uuid4().hex)
        return to_json(self.chat.SendMessage(request, timeout=30))

    def cancel(self, message_id):
        outbox = self.outbox
        if outbox is None:
            raise RuntimeError("not connected to the chat")
        outbox.put(pb.ClientEvent(cancel_message=pb.CancelMessageRequest(message_id=message_id),
                                  event_id=uuid.uuid4().hex[:32]))

    # -- the chat side ----------------------------------------------------------------

    def run(self):
        while True:
            try:
                self.follow()
            except grpc.RpcError as error:
                log.info("chat %s: %s", self.address, error.code())
            except Exception:  # noqa: BLE001 (keep trying)
                log.exception("chat stream")
            self.outbox = None
            with self.lock:
                if self.connected:
                    self.connected = False
                    self._broadcast({"type": "status", "connected": False})
            time.sleep(1.0)

    def follow(self):
        outbox = queue.Queue()
        outbox.put(pb.ClientEvent(subscribe=pb.SubscribeRequest(after_sequence=0)))

        def requests():
            while True:
                event = outbox.get()
                if event is None:
                    return
                yield event

        stream = self.chat.Connect(requests())
        replay = {}
        ready = False
        try:
            for event in stream:
                kind = event.WhichOneof("event")
                if not ready:  # the replay of the history, then SubscriptionReady
                    if kind == "message_created":
                        replay[event.message_created.message.message_id] = event.message_created.message
                    elif kind == "subscription_ready":
                        ready = True
                        self.outbox = outbox
                        with self.lock:
                            # A new server (after a reload) has a new history: start again.
                            self.messages, self.progress = replay, {}
                            self.title = event.subscription_ready.title or None
                            self.connected = True
                            self._broadcast(self.snapshot())
                    continue
                with self.lock:
                    self.apply(kind, getattr(event, kind))
        finally:
            outbox.put(None)

    def apply(self, kind, event):
        """One live event of the chat: change the mirror and tell the pages."""
        changed = None
        if kind == "message_created":
            changed = self.messages[event.message.message_id] = event.message
        elif kind == "message_delta":
            message = self.messages.get(event.message_id)
            if message is not None:
                if event.text_append:
                    if message.content and message.content[-1].WhichOneof("kind") == "text":
                        message.content[-1].text.text += event.text_append
                    else:
                        message.content.add().text.text = event.text_append
                message.reasoning += event.reasoning_append
                changed = message
        elif kind == "message_status_changed":
            message = self.messages.get(event.message_id)
            if message is not None:
                message.status = event.status
                message.updated_at = event.updated_at
                if event.HasField("error"):
                    message.error = event.error
                message.suggestions.extend(event.suggestions)
                self.progress.pop(event.message_id, None)
                changed = message
        elif kind == "message_pinned_changed":
            message = self.messages.get(event.message_id)
            if message is not None:
                message.pinned = event.pinned
                changed = message
        elif kind == "message_deleted":
            self.messages.pop(event.message_id, None)
            self._broadcast({"type": "deleted", "message_id": event.message_id})
        elif kind == "message_progress":
            self.progress[event.message_id] = {"progress": event.progress,
                                               "description": event.description}
            self._broadcast({"type": "progress", "message_id": event.message_id,
                             **self.progress[event.message_id]})
        elif kind == "conversation_title_changed":
            self.title = event.title if event.HasField("title") else None
            self._broadcast({"type": "title", "title": self.title})
        elif kind == "error":
            self._broadcast({"type": "error", "code": event.code, "message": event.message})
        if changed is not None:
            self._broadcast({"type": "message", "message": to_json(changed)})


class Handler(BaseHTTPRequestHandler):
    server_version = "blender-architecture-web"
    protocol_version = "HTTP/1.1"
    mirror = None

    def log_message(self, fmt, *args):
        log.debug("%s " + fmt, self.address_string(), *args)

    def reply(self, status, body, mime="application/json; charset=utf-8", headers=()):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as handle:
                return self.reply(200, handle.read(), "text/html; charset=utf-8")
        if path == "/api/events":
            return self.events()
        if path == "/api/state":
            with self.mirror.lock:
                return self.reply(200, self.mirror.snapshot())
        if path.startswith("/files/"):
            return self.download(path)
        if path.startswith("/out/"):
            return self.out_file(path)
        if path.startswith("/vendor/"):
            return self.vendor_file(path)
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self.reply(413, {"error": "too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/api/send":
                text = str(body.get("text", "")).strip()
                if not text:
                    return self.reply(400, {"error": "empty text"})
                return self.reply(200, self.mirror.send(text))
            if self.path == "/api/cancel":
                self.mirror.cancel(str(body.get("message_id", "")))
                return self.reply(200, {"ok": True})
        except grpc.RpcError as error:
            reason = dict(error.trailing_metadata() or ()).get("chat-reason", "")
            return self.reply(502, {"error": error.details(), "code": str(error.code()), "reason": reason})
        except (ValueError, RuntimeError) as error:
            return self.reply(400, {"error": str(error)})
        self.reply(404, {"error": "not found"})

    def events(self):
        """Server-Sent Events: one JSON event per `data:` line; a comment every 15 s."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        events = self.mirror.join()
        try:
            while True:
                try:
                    event = events.get(timeout=15)
                    chunk = "data: %s\n\n" % json.dumps(event)
                except queue.Empty:
                    chunk = ": keepalive\n\n"
                self.wfile.write(chunk.encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self.mirror.leave(events)

    def download(self, path):
        parts = path.split("/")
        value = parts[2] if len(parts) > 2 else ""
        if not HEX.fullmatch(value):
            return self.reply(400, {"error": "bad hash"})
        name = unquote(parts[3]) if len(parts) > 3 else "file"
        request = pb.DownloadFileRequest(hash=pb.Hash(type=SHA3_256_TYPE, value=bytes.fromhex(value)))
        try:
            body = b"".join(r.chunk for r in self.mirror.files.DownloadFile(request, timeout=120))
        except grpc.RpcError as error:
            status = 404 if error.code() == grpc.StatusCode.NOT_FOUND else 502
            return self.reply(status, {"error": error.details()})
        self.reply(200, body, self.mime(name),
                   [("Content-Disposition", 'inline; filename="%s"' % name)])

    def out_file(self, path):
        """A file of ./out, or a list of the entries of a directory of it."""
        target = os.path.realpath(os.path.join(OUT_DIR, unquote(path[len("/out/"):])))
        if target != OUT_DIR and not target.startswith(OUT_DIR + os.sep):
            return self.reply(404, {"error": "not found"})
        if os.path.isdir(target):
            if not path.endswith("/"):
                return self.reply(301, b"", headers=[("Location", path + "/")])
            rows = "".join('<li><a href="%s%s">%s%s</a></li>' % (
                html.escape(name), "/" if os.path.isdir(os.path.join(target, name)) else "",
                html.escape(name), "/" if os.path.isdir(os.path.join(target, name)) else "")
                for name in sorted(os.listdir(target), reverse=True))
            return self.reply(200, "<!doctype html><title>%s</title><h3>%s</h3><ul>%s</ul>" % (
                html.escape(path), html.escape(path), rows), "text/html; charset=utf-8")
        if not os.path.isfile(target):
            return self.reply(404, {"error": "not found"})
        with open(target, "rb") as handle:
            self.reply(200, handle.read(), self.mime(target))

    def vendor_file(self, path):
        """A file of web/vendor: the copy of model-viewer that the page loads."""
        root = os.path.realpath(VENDOR_DIR)
        target = os.path.realpath(os.path.join(root, unquote(path[len("/vendor/"):])))
        if not target.startswith(root + os.sep) or not os.path.isfile(target):
            return self.reply(404, {"error": "not found"})
        with open(target, "rb") as handle:
            self.reply(200, handle.read(), self.mime(target))

    @staticmethod
    def mime(name):
        if name.endswith(".glb"):
            return "model/gltf-binary"
        if name.endswith(".blend"):
            return "application/x-blender"
        if name.endswith((".js", ".mjs")):
            # A module script needs a JavaScript MIME type, whatever the system's mime.types says.
            return "text/javascript; charset=utf-8"
        return mimetypes.guess_type(name)[0] or "application/octet-stream"


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    address = os.environ.get("CHAT_ADDR", "localhost:50051")
    port = int(os.environ.get("WEB_PORT", "8080"))
    Handler.mirror = Mirror(address)
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    log.info("web viewer on http://localhost:%d, chat at %s", port, address)
    server.serve_forever()


if __name__ == "__main__":
    main()
