#!/usr/bin/env python3
"""Browser-based GUI and TCP/UDP client for Quiz Duel.

Run ``python3 gui_client.py`` after starting ``server.py``. The small local
HTTP server only serves the interface and its controls; quiz traffic still
travels directly between this client and the quiz server over TCP and UDP.
"""

from __future__ import annotations

import argparse
import copy
import json
import socket
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from common import clean_name, decode_message, read_tcp_messages, send_tcp, send_udp


class QuizClientBridge:
    """Connects the local browser interface to the TCP/UDP quiz server."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.connect_lock = threading.Lock()
        self.tcp_send_lock = threading.Lock()
        self.tcp_socket: Optional[socket.socket] = None
        self.udp_socket: Optional[socket.socket] = None
        self.tcp_reader: Any = None
        self.running = threading.Event()
        self.generation = 0
        self.host = "127.0.0.1"
        self.udp_port = 52001
        self.player_name = ""
        self.token = ""
        self.state: Dict[str, Any] = self._new_state()

    @staticmethod
    def _new_state() -> Dict[str, Any]:
        return {
            "connected": False,
            "connecting": False,
            "player_name": "",
            "status": "Deconectat",
            "round_number": 0,
            "question": "Conectează-te la server pentru a începe.",
            "options": [],
            "submitted": False,
            "feedback": "Întrebările și răspunsurile vor apărea aici.",
            "scores": [],
            "chat": [],
            "activity": [],
        }

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return copy.deepcopy(self.state)

    def connect(self, request: Dict[str, Any]) -> Dict[str, Any]:
        with self.connect_lock:
            with self.lock:
                if self.state["connected"] or self.state["connecting"]:
                    raise ValueError("Clientul este deja conectat sau se conectează.")
                self.state["connecting"] = True
                self.state["status"] = "Se conectează la server…"

            tcp_sock: Optional[socket.socket] = None
            udp_sock: Optional[socket.socket] = None
            try:
                host = str(request.get("host", "127.0.0.1")).strip()
                if not host:
                    raise ValueError("Completează adresa serverului.")
                tcp_port = self._port(request.get("tcp_port", 52000), "TCP")
                requested_udp_port = self._port(request.get("udp_port", 52001), "UDP")
                name = clean_name(request.get("name", ""))

                tcp_sock = socket.create_connection((host, tcp_port), timeout=5)
                tcp_sock.settimeout(None)
                send_tcp(tcp_sock, {"type": "HELLO", "name": name}, self.tcp_send_lock)
                reader = tcp_sock.makefile("r", encoding="utf-8", newline="\n")
                welcome = next(iter(read_tcp_messages(reader)))
                if welcome.get("type") == "ERROR":
                    raise ConnectionError(str(welcome.get("message", "Serverul a refuzat conexiunea.")))
                if welcome.get("type") != "WELCOME":
                    raise ConnectionError("Serverul a trimis un răspuns neașteptat.")

                udp_port = int(welcome.get("udp_port", requested_udp_port))
                token = str(welcome["token"])
                udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                udp_sock.bind(("", 0))
                udp_sock.settimeout(0.5)

                with self.lock:
                    self.generation += 1
                    generation = self.generation
                    self.running = threading.Event()
                    self.running.set()
                    self.tcp_socket = tcp_sock
                    self.udp_socket = udp_sock
                    self.tcp_reader = reader
                    self.host = host
                    self.udp_port = udp_port
                    self.player_name = name
                    self.token = token
                    self.state["connecting"] = False
                    self.state["connected"] = True
                    self.state["player_name"] = name
                    self.state["status"] = f"Conectat ca {name} · TCP + UDP active"
                threading.Thread(
                    target=self._tcp_receive_loop,
                    args=(tcp_sock, reader, generation, self.running),
                    name="gui-tcp-receiver",
                    daemon=True,
                ).start()
                threading.Thread(
                    target=self._udp_receive_loop,
                    args=(udp_sock, generation, self.running),
                    name="gui-udp-receiver",
                    daemon=True,
                ).start()
                send_udp(
                    udp_sock,
                    {"type": "REGISTER_UDP", "name": name, "token": token},
                    (host, udp_port),
                )
                self._log(f"Conectat la {host}:{tcp_port} prin TCP; UDP folosește portul {udp_port}.")
                return {"ok": True}
            except (OSError, ValueError, KeyError, StopIteration, ConnectionError) as error:
                for sock in (tcp_sock, udp_sock):
                    if sock is not None:
                        try:
                            sock.close()
                        except OSError:
                            pass
                with self.lock:
                    self.state["connecting"] = False
                    self.state["connected"] = False
                    self.state["status"] = "Conectarea a eșuat"
                    self.state["feedback"] = str(error)
                self._log(f"Conectarea a eșuat: {error}")
                return {"ok": False, "error": str(error)}

    @staticmethod
    def _port(value: Any, label: str) -> int:
        try:
            port = int(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Portul {label} trebuie să fie un număr.") from error
        if not 1 <= port <= 65535:
            raise ValueError(f"Portul {label} trebuie să fie între 1 și 65535.")
        return port

    def action(self, request: Dict[str, Any]) -> Dict[str, Any]:
        action_name = str(request.get("action", ""))
        with self.lock:
            connected = self.state["connected"]
            round_number = self.state["round_number"]
            submitted = self.state["submitted"]
        if action_name == "disconnect":
            self.disconnect()
            return {"ok": True}
        if not connected:
            return {"ok": False, "error": "Conectează-te mai întâi la server."}
        if action_name == "start":
            self._send_tcp({"type": "START"})
        elif action_name == "ping":
            self._send_tcp({"type": "PING"})
            self._send_udp({"type": "PING"})
        elif action_name in {"answer_tcp", "answer_udp"}:
            try:
                answer = int(request.get("answer", 0))
            except (TypeError, ValueError):
                answer = 0
            if round_number < 1:
                return {"ok": False, "error": "Apasă «Start / următoarea întrebare» mai întâi."}
            if answer not in (1, 2, 3, 4):
                return {"ok": False, "error": "Alege una dintre variantele 1–4."}
            if submitted:
                return {"ok": False, "error": "Ai trimis deja un răspuns în această rundă."}
            with self.lock:
                self.state["submitted"] = True
                self.state["feedback"] = f"Răspunsul {answer} a fost trimis prin {'TCP' if action_name == 'answer_tcp' else 'UDP'}…"
            if action_name == "answer_tcp":
                self._send_tcp({"type": "ANSWER", "answer": answer})
            else:
                self._send_udp({
                    "type": "ANSWER",
                    "name": self.player_name,
                    "token": self.token,
                    "answer": answer,
                })
            self._log(f"Client → server [{'TCP' if action_name == 'answer_tcp' else 'UDP'}]: ANSWER {answer}")
        elif action_name == "chat":
            text = str(request.get("text", "")).strip()
            if not text:
                return {"ok": False, "error": "Scrie un mesaj înainte de trimitere."}
            self._send_tcp({"type": "CHAT", "text": text[:160]})
        else:
            return {"ok": False, "error": "Acțiune necunoscută."}
        return {"ok": True}

    def disconnect(self) -> None:
        with self.lock:
            self.generation += 1
            self.running.clear()
            sockets = (self.tcp_socket, self.udp_socket)
            self.tcp_socket = None
            self.udp_socket = None
            self.tcp_reader = None
            self.state["connected"] = False
            self.state["connecting"] = False
            self.state["status"] = "Deconectat"
            self.state["submitted"] = False
        self._close_sockets(sockets)
        self._log("Clientul s-a deconectat.")

    def _send_tcp(self, message: Dict[str, Any]) -> None:
        with self.lock:
            sock = self.tcp_socket
        if sock is None:
            return
        try:
            send_tcp(sock, message, self.tcp_send_lock)
        except OSError as error:
            self._mark_lost(f"Conexiunea TCP s-a întrerupt: {error}", self.generation)

    def _send_udp(self, message: Dict[str, Any]) -> None:
        with self.lock:
            sock = self.udp_socket
            host = self.host
            port = self.udp_port
        if sock is None:
            return
        try:
            send_udp(sock, message, (host, port))
        except OSError as error:
            self._log(f"Eroare UDP la trimitere: {error}")

    def _tcp_receive_loop(
        self, sock: socket.socket, reader: Any, generation: int, running: threading.Event
    ) -> None:
        reason = "Conexiunea TCP cu serverul s-a închis."
        try:
            for message in read_tcp_messages(reader):
                self._handle_message(message, "TCP")
        except (ConnectionError, OSError, ValueError) as error:
            reason = f"Conexiunea TCP s-a închis: {error}"
        finally:
            if running.is_set():
                self._mark_lost(reason, generation)

    def _udp_receive_loop(self, sock: socket.socket, generation: int, running: threading.Event) -> None:
        while running.is_set():
            try:
                data, _address = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle_message(decode_message(data), "UDP")
            except ValueError as error:
                self._log(f"Datagramă UDP invalidă: {error}")

    def _handle_message(self, message: Dict[str, Any], transport: str) -> None:
        message_type = message.get("type")
        if message_type == "ROUND":
            number = int(message.get("round", 0))
            with self.lock:
                if number != self.state["round_number"]:
                    self.state["round_number"] = number
                    self.state["submitted"] = False
                    self.state["feedback"] = "Alege un răspuns și trimite-l prin TCP sau UDP."
                self.state["question"] = str(message.get("question", ""))
                self.state["options"] = list(message.get("options", []))
            self._log(f"Server → client [{transport}]: ROUND {number}")
        elif message_type == "SCOREBOARD":
            with self.lock:
                self.state["scores"] = list(message.get("players", []))
            self._log(f"Clasament actualizat prin {transport}.")
        elif message_type == "CHAT":
            entry = {"from": str(message.get("from", "Jucător")), "text": str(message.get("text", ""))}
            with self.lock:
                self.state["chat"].append(entry)
                self.state["chat"] = self.state["chat"][-100:]
        elif message_type == "ANSWER_RESULT":
            with self.lock:
                self.state["feedback"] = str(message.get("message", "Răspuns procesat."))
                self.state["last_correct"] = bool(message.get("correct"))
            self._log(f"Server → client [{transport}]: {message.get('message', '')}")
        elif message_type == "UDP_READY":
            with self.lock:
                self.state["status"] = f"Conectat ca {self.player_name} · TCP și UDP active"
            self._log("Server → client [UDP]: UDP_READY")
        elif message_type == "PONG":
            self._log(f"Server → client [{transport}]: PONG ({message.get('transport')})")
        elif message_type == "INFO":
            self._log(f"[{transport}] {message.get('message', '')}")
        elif message_type == "ERROR":
            with self.lock:
                self.state["feedback"] = str(message.get("message", "Eroare de la server."))
            self._log(f"Eroare [{transport}]: {message.get('message', '')}")
        else:
            self._log(f"[{transport}] {message}")

    def _mark_lost(self, reason: str, generation: int) -> None:
        with self.lock:
            if generation != self.generation or not self.state["connected"]:
                return
            self.generation += 1
            self.running.clear()
            sockets = (self.tcp_socket, self.udp_socket)
            self.tcp_socket = None
            self.udp_socket = None
            self.state["connected"] = False
            self.state["status"] = "Conexiune pierdută; reconectează clientul"
            self.state["feedback"] = reason
        self._close_sockets(sockets)
        self._log(reason)

    @staticmethod
    def _close_sockets(sockets: tuple[Optional[socket.socket], Optional[socket.socket]]) -> None:
        for sock in sockets:
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass

    def _log(self, text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        with self.lock:
            self.state["activity"].append(f"{stamp}  {text}")
            self.state["activity"] = self.state["activity"][-200:]


BRIDGE = QuizClientBridge()


class GUIRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - HTTP handler API name
        path = urlparse(self.path).path
        if path == "/":
            try:
                page = Path(__file__).with_name("gui.html").read_bytes()
            except OSError:
                self.send_error(500, "Nu găsesc gui.html în folderul proiectului.")
                return
            self._respond(200, page, "text/html; charset=utf-8")
        elif path == "/api/state":
            body = json.dumps(BRIDGE.snapshot(), ensure_ascii=False).encode("utf-8")
            self._respond(200, body, "application/json; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802 - HTTP handler API name
        path = urlparse(self.path).path
        if path not in {"/api/connect", "/api/action"}:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 16_384:
                raise ValueError("Cererea este prea mare.")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Corpul cererii trebuie să fie un obiect JSON.")
            result = BRIDGE.connect(data) if path == "/api/connect" else BRIDGE.action(data)
            status = 200 if result.get("ok") else 400
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            result = {"ok": False, "error": str(error)}
            status = 400
        body = json.dumps(result, ensure_ascii=False).encode("utf-8")
        self._respond(status, body, "application/json; charset=utf-8")

    def _respond(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *_args: Any) -> None:
        # Keep the terminal focused on the quiz server and client messages.
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="Interfață web locală pentru clientul Quiz Duel")
    parser.add_argument("--web-port", type=int, default=0, help="portul interfeței locale (0 = automat)")
    arguments = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", arguments.web_port), GUIRequestHandler)
    address = server.server_address[0]
    port = server.server_address[1]
    url = f"http://{address}:{port}/"
    print("Quiz Duel — interfață grafică în browser")
    print(f"Deschid: {url}")
    print("Oprește interfața cu Ctrl+C în acest terminal. Traficul jocului folosește TCP și UDP.")
    webbrowser.open(url)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nSe închide interfața clientului...")
    finally:
        BRIDGE.disconnect()
        server.server_close()


if __name__ == "__main__":
    main()
