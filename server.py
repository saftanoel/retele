#!/usr/bin/env python3
"""Serverul pentru Quiz Duel: TCP + UDP, bidirecțional și concurent.

Pornire exemplu:
    python3 server.py
"""

from __future__ import annotations

import argparse
import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from common import Colour, clean_name, decode_message, display_banner, read_tcp_messages, send_tcp, send_udp


QUESTIONS = (
    {
        "text": "Ce protocol oferă livrare fiabilă și păstrează ordinea datelor?",
        "options": ["UDP", "TCP", "IP", "ARP"],
        "correct": 2,
    },
    {
        "text": "Care este adresa IPv4 pentru calculatorul local?",
        "options": ["255.255.255.0", "8.8.8.8", "127.0.0.1", "0.0.0.0"],
        "correct": 3,
    },
    {
        "text": "Ce protocol este potrivit când viteza este mai importantă decât retransmiterea?",
        "options": ["TCP", "UDP", "HTTP", "FTP"],
        "correct": 2,
    },
)


@dataclass
class ClientSession:
    name: str
    connection: socket.socket
    address: tuple[str, int]
    token: str
    send_lock: threading.Lock = field(default_factory=threading.Lock)
    udp_address: Optional[tuple[str, int]] = None
    points: int = 0
    answered_round: int = -1


class QuizServer:
    """Un singur server care servește simultan TCP și UDP."""

    def __init__(self, host: str, tcp_port: int, udp_port: int) -> None:
        self.host = host
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.tcp_socket: Optional[socket.socket] = None
        self.udp_socket: Optional[socket.socket] = None
        self.running = threading.Event()
        self.clients: Dict[str, ClientSession] = {}
        self.clients_lock = threading.RLock()
        self.game_lock = threading.Lock()
        self.question_index = -1
        self.round_number = 0

    def start(self) -> None:
        self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp_socket.bind((self.host, self.tcp_port))
        self.tcp_socket.listen(10)
        self.tcp_socket.settimeout(0.5)
        self.tcp_port = self.tcp_socket.getsockname()[1]

        self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp_socket.bind((self.host, self.udp_port))
        self.udp_socket.settimeout(0.5)
        self.udp_port = self.udp_socket.getsockname()[1]

        self.running.set()
        print(display_banner("QUIZ DUEL — SERVER"))
        print(f"{Colour.GREEN}TCP ascultă pe {self.host}:{self.tcp_port}{Colour.RESET}")
        print(f"{Colour.MAGENTA}UDP ascultă pe {self.host}:{self.udp_port}{Colour.RESET}")
        print("Aștept clienți. Oprește cu Ctrl+C.\n")

        threading.Thread(target=self._accept_tcp_loop, name="tcp-accept", daemon=True).start()
        threading.Thread(target=self._udp_loop, name="udp-listener", daemon=True).start()

    def serve_forever(self) -> None:
        self.start()
        try:
            while self.running.is_set():
                # Serverul este controlat de clienți prin START/NEXT, nu are nevoie de input.
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("\nSe oprește serverul...")
        finally:
            self.stop()

    def stop(self) -> None:
        if not self.running.is_set():
            return
        self.running.clear()
        for sock in (self.tcp_socket, self.udp_socket):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        with self.clients_lock:
            sessions = list(self.clients.values())
            self.clients.clear()
        for session in sessions:
            try:
                session.connection.close()
            except OSError:
                pass
        print(f"{Colour.YELLOW}Server oprit.{Colour.RESET}")

    # ---------------- TCP ----------------
    def _accept_tcp_loop(self) -> None:
        assert self.tcp_socket is not None
        while self.running.is_set():
            try:
                connection, address = self.tcp_socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            print(f"{Colour.CYAN}[TCP] conexiune nouă de la {address[0]}:{address[1]}{Colour.RESET}")
            threading.Thread(
                target=self._handle_tcp_client,
                args=(connection, address),
                name=f"tcp-client-{address[1]}",
                daemon=True,
            ).start()

    def _handle_tcp_client(self, connection: socket.socket, address: tuple[str, int]) -> None:
        session: Optional[ClientSession] = None
        try:
            connection.settimeout(30)
            reader = connection.makefile("r", encoding="utf-8", newline="\n")
            first_message = next(iter(read_tcp_messages(reader)))
            if first_message.get("type") != "HELLO":
                self._send_raw_error(connection, "Primul mesaj TCP trebuie să fie HELLO.")
                return
            name = clean_name(first_message.get("name"))
            token = secrets.token_urlsafe(12)
            with self.clients_lock:
                if name.lower() in (existing.lower() for existing in self.clients):
                    self._send_raw_error(connection, "Acest nume este deja folosit.")
                    return
                session = ClientSession(name=name, connection=connection, address=address, token=token)
                self.clients[name] = session

            connection.settimeout(None)
            self._send_tcp(session, {
                "type": "WELCOME",
                "message": f"Bun venit, {name}! Înregistrează UDP automat, apoi scrie 'help'.",
                "token": token,
                "tcp_port": self.tcp_port,
                "udp_port": self.udp_port,
            })
            self._broadcast_tcp({"type": "INFO", "message": f"{name} a intrat în lobby."}, except_name=name)
            self._send_scoreboard(session)

            for message in read_tcp_messages(reader):
                self._handle_tcp_message(session, message)
        except (ConnectionError, OSError, ValueError, StopIteration) as error:
            if self.running.is_set():
                description = str(error) or "conexiune închisă"
                print(f"{Colour.YELLOW}[TCP] client {address} deconectat: {description}{Colour.RESET}")
        finally:
            if session is not None:
                self._disconnect(session)
            try:
                connection.close()
            except OSError:
                pass

    def _handle_tcp_message(self, session: ClientSession, message: Dict[str, Any]) -> None:
        message_type = message.get("type")
        if message_type == "PING":
            self._send_tcp(session, {"type": "PONG", "transport": "TCP"})
        elif message_type in {"START", "NEXT"}:
            self._start_next_round(session.name)
        elif message_type == "ANSWER":
            self._process_answer(session, message.get("answer"), "TCP")
        elif message_type == "CHAT":
            text = str(message.get("text", "")).strip()
            if not text or len(text) > 160:
                self._send_tcp(session, {"type": "ERROR", "message": "Mesajul chat trebuie să aibă 1–160 caractere."})
                return
            self._broadcast_tcp({"type": "CHAT", "from": session.name, "text": text})
        else:
            self._send_tcp(session, {"type": "ERROR", "message": f"Comandă TCP necunoscută: {message_type}"})

    # ---------------- UDP ----------------
    def _udp_loop(self) -> None:
        assert self.udp_socket is not None
        while self.running.is_set():
            try:
                data, address = self.udp_socket.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                message = decode_message(data)
                self._handle_udp_message(message, address)
            except ValueError as error:
                self._send_udp({"type": "ERROR", "message": str(error)}, address)

    def _handle_udp_message(self, message: Dict[str, Any], address: tuple[str, int]) -> None:
        message_type = message.get("type")
        if message_type == "PING":
            self._send_udp({"type": "PONG", "transport": "UDP"}, address)
            return

        session = self._session_from_udp_identity(message)
        if session is None:
            self._send_udp({"type": "ERROR", "message": "Identitate UDP invalidă. Conectează mai întâi clientul TCP."}, address)
            return
        if message_type == "REGISTER_UDP":
            session.udp_address = address
            self._send_udp({"type": "UDP_READY", "message": "UDP bidirecțional este activ."}, address)
            self._send_current_round_udp(session)
            print(f"{Colour.MAGENTA}[UDP] {session.name} înregistrat la {address[0]}:{address[1]}{Colour.RESET}")
        elif message_type == "ANSWER":
            # Registrul face ca răspunsurile ulterioare să meargă la aceeași adresă UDP.
            session.udp_address = address
            self._process_answer(session, message.get("answer"), "UDP")
        else:
            self._send_udp({"type": "ERROR", "message": f"Comandă UDP necunoscută: {message_type}"}, address)

    # ---------------- Logica jocului ----------------
    def _start_next_round(self, started_by: str) -> None:
        with self.game_lock:
            self.question_index = (self.question_index + 1) % len(QUESTIONS)
            self.round_number += 1
            question = QUESTIONS[self.question_index]
            with self.clients_lock:
                for session in self.clients.values():
                    session.answered_round = -1
        payload = self._round_payload(question)
        self._broadcast_tcp(payload)
        self._broadcast_udp(payload)
        self._broadcast_tcp({"type": "INFO", "message": f"Runda {self.round_number} a fost pornită de {started_by}."})
        print(f"{Colour.GREEN}[JOC] Runda {self.round_number} a început ({started_by}).{Colour.RESET}")

    def _process_answer(self, session: ClientSession, answer: Any, transport: str) -> None:
        if not isinstance(answer, int) or not 1 <= answer <= 4:
            self._reply(session, transport, {"type": "ERROR", "message": "Răspunsul trebuie să fie un număr 1–4."})
            return
        with self.game_lock:
            if self.question_index < 0:
                self._reply(session, transport, {"type": "ERROR", "message": "Nu există încă o întrebare. Scrie start."})
                return
            if session.answered_round == self.round_number:
                self._reply(session, transport, {"type": "ERROR", "message": "Ai răspuns deja în această rundă."})
                return
            session.answered_round = self.round_number
            correct = QUESTIONS[self.question_index]["correct"]
            is_correct = answer == correct
            if is_correct:
                session.points += 1
        result = {
            "type": "ANSWER_RESULT",
            "transport": transport,
            "correct": is_correct,
            "message": "Corect! +1 punct." if is_correct else f"Nu chiar. Varianta corectă era {correct}.",
        }
        self._reply(session, transport, result)
        self._broadcast_scoreboard()
        print(f"[{transport}] {session.name}: răspuns {answer} — {'corect' if is_correct else 'greșit'}")

    def _round_payload(self, question: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "type": "ROUND",
            "round": self.round_number,
            "question": question["text"],
            "options": question["options"],
        }

    # ---------------- Trimitere / stare ----------------
    def _send_tcp(self, session: ClientSession, message: Dict[str, Any]) -> None:
        try:
            send_tcp(session.connection, message, session.send_lock)
        except OSError:
            pass

    @staticmethod
    def _send_raw_error(connection: socket.socket, message: str) -> None:
        try:
            connection.sendall((f'{{"type":"ERROR","message":"{message}"}}\n').encode("utf-8"))
        except OSError:
            pass

    def _send_udp(self, message: Dict[str, Any], address: tuple[str, int]) -> None:
        if self.udp_socket is None:
            return
        try:
            send_udp(self.udp_socket, message, address)
        except OSError:
            pass

    def _broadcast_tcp(self, message: Dict[str, Any], except_name: Optional[str] = None) -> None:
        with self.clients_lock:
            recipients = [s for s in self.clients.values() if s.name != except_name]
        for session in recipients:
            self._send_tcp(session, message)

    def _broadcast_udp(self, message: Dict[str, Any]) -> None:
        with self.clients_lock:
            addresses = [session.udp_address for session in self.clients.values() if session.udp_address]
        for address in addresses:
            self._send_udp(message, address)

    def _reply(self, session: ClientSession, transport: str, message: Dict[str, Any]) -> None:
        if transport == "UDP" and session.udp_address is not None:
            self._send_udp(message, session.udp_address)
        else:
            self._send_tcp(session, message)

    def _scoreboard_payload(self) -> Dict[str, Any]:
        with self.clients_lock:
            ranking = sorted(
                ({"name": session.name, "points": session.points} for session in self.clients.values()),
                key=lambda row: (-row["points"], row["name"].lower()),
            )
        return {"type": "SCOREBOARD", "players": ranking}

    def _send_scoreboard(self, session: ClientSession) -> None:
        self._send_tcp(session, self._scoreboard_payload())

    def _broadcast_scoreboard(self) -> None:
        payload = self._scoreboard_payload()
        self._broadcast_tcp(payload)
        self._broadcast_udp(payload)

    def _send_current_round_udp(self, session: ClientSession) -> None:
        with self.game_lock:
            if self.question_index >= 0 and session.udp_address:
                self._send_udp(self._round_payload(QUESTIONS[self.question_index]), session.udp_address)

    def _session_from_udp_identity(self, message: Dict[str, Any]) -> Optional[ClientSession]:
        name = message.get("name")
        token = message.get("token")
        if not isinstance(name, str) or not isinstance(token, str):
            return None
        with self.clients_lock:
            session = self.clients.get(name)
            return session if session is not None and secrets.compare_digest(session.token, token) else None

    def _disconnect(self, session: ClientSession) -> None:
        removed = False
        with self.clients_lock:
            if self.clients.get(session.name) is session:
                del self.clients[session.name]
                removed = True
        if removed:
            self._broadcast_tcp({"type": "INFO", "message": f"{session.name} a părăsit lobby-ul."})
            self._broadcast_scoreboard()
            print(f"{Colour.YELLOW}[TCP] {session.name} s-a deconectat.{Colour.RESET}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Server TCP + UDP pentru Quiz Duel")
    parser.add_argument("--host", default="0.0.0.0", help="interfața pe care ascultă serverul (implicit: 0.0.0.0)")
    parser.add_argument("--tcp-port", type=int, default=52000, help="port TCP (implicit: 52000)")
    parser.add_argument("--udp-port", type=int, default=52001, help="port UDP (implicit: 52001)")
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    QuizServer(arguments.host, arguments.tcp_port, arguments.udp_port).serve_forever()
