#!/usr/bin/env python3
"""Client de terminal pentru Quiz Duel.

Clientul se conectează prin TCP și deschide în paralel un socket UDP. Ambele
direcții de comunicare sunt vizibile cu etichete colorate în consolă.
"""

from __future__ import annotations

import argparse
import socket
import threading
from typing import Any, Dict, Optional

from common import Colour, decode_message, display_banner, read_tcp_messages, send_tcp, send_udp


HELP = """
Comenzi:
  start / next        pornește următoarea întrebare (TCP → server)
  answer <1-4>        răspunde fiabil prin TCP
  udp <1-4>           răspunde rapid prin UDP
  ping                verifică TCP și UDP; serverul răspunde cu PONG
  chat <text>         mesaj pentru toți clienții conectați
  help                afișează această listă
  quit                închide clientul
""".strip()


class QuizClient:
    def __init__(self, host: str, tcp_port: int, udp_port: int, name: str) -> None:
        self.host = host
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.name = name
        self.tcp_socket: Optional[socket.socket] = None
        self.udp_socket: Optional[socket.socket] = None
        self.token: Optional[str] = None
        self.running = threading.Event()
        self.tcp_send_lock = threading.Lock()
        self.print_lock = threading.Lock()

    def connect(self) -> bool:
        try:
            self.tcp_socket = socket.create_connection((self.host, self.tcp_port), timeout=5)
            self.tcp_socket.settimeout(None)
            send_tcp(self.tcp_socket, {"type": "HELLO", "name": self.name}, self.tcp_send_lock)
            reader = self.tcp_socket.makefile("r", encoding="utf-8", newline="\n")
            welcome = next(iter(read_tcp_messages(reader)))
            if welcome.get("type") == "ERROR":
                self._print(f"{Colour.RED}Eroare server: {welcome.get('message')}{Colour.RESET}")
                return False
            if welcome.get("type") != "WELCOME":
                self._print(f"{Colour.RED}Răspuns neașteptat de la server.{Colour.RESET}")
                return False
            self.token = str(welcome["token"])
            self.udp_port = int(welcome.get("udp_port", self.udp_port))

            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.bind(("", 0))
            self.udp_socket.settimeout(0.5)
            self.running.set()
            threading.Thread(target=self._tcp_receive_loop, args=(reader,), name="tcp-receiver", daemon=True).start()
            threading.Thread(target=self._udp_receive_loop, name="udp-receiver", daemon=True).start()
            self._send_udp({"type": "REGISTER_UDP", "name": self.name, "token": self.token})
            return True
        except (OSError, ValueError, KeyError, StopIteration) as error:
            self._print(f"{Colour.RED}Nu mă pot conecta la server: {error}{Colour.RESET}")
            self.close()
            return False

    def run(self) -> None:
        self._print(display_banner("QUIZ DUEL — CLIENT"))
        if not self.connect():
            return
        self._print(f"{Colour.GREEN}Conectat ca {self.name} la {self.host}:{self.tcp_port} (TCP) și {self.udp_port} (UDP).{Colour.RESET}")
        self._print("Scrie 'help' pentru comenzi. Încearcă 'start', apoi 'answer 2' sau 'udp 2'.")
        try:
            while self.running.is_set():
                try:
                    command = input(f"{Colour.BOLD}{self.name}>{Colour.RESET} ").strip()
                except EOFError:
                    command = "quit"
                if not command:
                    continue
                if not self._run_command(command):
                    break
        except KeyboardInterrupt:
            self._print("\nSe închide clientul...")
        finally:
            self.close()

    def close(self) -> None:
        if self.running.is_set():
            self.running.clear()
        for sock in (self.tcp_socket, self.udp_socket):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    def _run_command(self, command: str) -> bool:
        word, _, rest = command.partition(" ")
        word = word.lower()
        if word in {"quit", "exit", "q"}:
            return False
        if word == "help":
            self._print(HELP)
        elif word in {"start", "next"}:
            self._send_tcp({"type": word.upper()})
        elif word == "answer":
            answer = self._parse_answer(rest)
            if answer is not None:
                self._send_tcp({"type": "ANSWER", "answer": answer})
        elif word == "udp":
            answer = self._parse_answer(rest)
            if answer is not None:
                self._send_udp({"type": "ANSWER", "name": self.name, "token": self.token, "answer": answer})
        elif word == "ping":
            self._send_tcp({"type": "PING"})
            self._send_udp({"type": "PING"})
        elif word == "chat":
            if rest.strip():
                self._send_tcp({"type": "CHAT", "text": rest.strip()})
            else:
                self._print("Folosește: chat <mesaj>")
        else:
            self._print("Comandă necunoscută. Scrie 'help'.")
        return True

    @staticmethod
    def _parse_answer(value: str) -> Optional[int]:
        try:
            answer = int(value.strip())
            if not 1 <= answer <= 4:
                raise ValueError
            return answer
        except ValueError:
            print("Răspuns invalid. Folosește un număr între 1 și 4.")
            return None

    def _send_tcp(self, message: Dict[str, Any]) -> None:
        if self.tcp_socket is None:
            return
        try:
            send_tcp(self.tcp_socket, message, self.tcp_send_lock)
        except OSError:
            self._print(f"{Colour.RED}Conexiunea TCP s-a întrerupt.{Colour.RESET}")
            self.running.clear()

    def _send_udp(self, message: Dict[str, Any]) -> None:
        if self.udp_socket is None:
            return
        try:
            send_udp(self.udp_socket, message, (self.host, self.udp_port))
        except OSError:
            self._print(f"{Colour.RED}Nu pot trimite datagrama UDP.{Colour.RESET}")

    def _tcp_receive_loop(self, reader: Any) -> None:
        try:
            for message in read_tcp_messages(reader):
                self._show_message(message, "TCP")
        except (ConnectionError, OSError, ValueError) as error:
            if self.running.is_set():
                self._print(f"{Colour.RED}[TCP] conexiunea s-a închis: {error}{Colour.RESET}")
        finally:
            self.running.clear()

    def _udp_receive_loop(self) -> None:
        assert self.udp_socket is not None
        while self.running.is_set():
            try:
                data, _ = self.udp_socket.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._show_message(decode_message(data), "UDP")
            except ValueError as error:
                self._print(f"{Colour.RED}[UDP] mesaj invalid: {error}{Colour.RESET}")

    def _show_message(self, message: Dict[str, Any], received_via: str) -> None:
        message_type = message.get("type")
        label_colour = Colour.CYAN if received_via == "TCP" else Colour.MAGENTA
        label = f"{label_colour}[{received_via} ← server]{Colour.RESET}"
        if message_type == "ROUND":
            options = message.get("options", [])
            lines = [f"{label} {Colour.BOLD}RUNDA {message.get('round')}{Colour.RESET}", str(message.get("question", ""))]
            lines.extend(f"  {index}. {option}" for index, option in enumerate(options, start=1))
            lines.append("Răspunde cu: answer <număr> (TCP) sau udp <număr> (UDP)")
            self._print("\n".join(lines))
        elif message_type == "SCOREBOARD":
            players = message.get("players", [])
            score = " | ".join(f"{row.get('name')}: {row.get('points')}p" for row in players) or "fără jucători"
            self._print(f"{label} {Colour.YELLOW}CLASAMENT: {score}{Colour.RESET}")
        elif message_type == "CHAT":
            self._print(f"{label} {message.get('from')}: {message.get('text')}")
        elif message_type in {"ERROR"}:
            self._print(f"{label} {Colour.RED}{message.get('message')}{Colour.RESET}")
        elif message_type == "ANSWER_RESULT":
            colour = Colour.GREEN if message.get("correct") else Colour.YELLOW
            transport = message.get("transport", received_via)
            self._print(f"{label} {colour}{message.get('message')} (răspuns procesat prin {transport}){Colour.RESET}")
        elif message_type == "WELCOME":
            self._print(f"{label} {Colour.GREEN}{message.get('message')}{Colour.RESET}")
        elif message_type == "UDP_READY":
            self._print(f"{label} {Colour.MAGENTA}{message.get('message')}{Colour.RESET}")
        elif message_type == "PONG":
            self._print(f"{label} PONG — comunicarea {message.get('transport')} funcționează.")
        else:
            self._print(f"{label} {message.get('message', message)}")

    def _print(self, text: str) -> None:
        with self.print_lock:
            print(text, flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Client TCP + UDP pentru Quiz Duel")
    parser.add_argument("--host", default="127.0.0.1", help="IP-ul calculatorului pe care rulează serverul")
    parser.add_argument("--tcp-port", type=int, default=52000, help="port TCP (implicit: 52000)")
    parser.add_argument("--udp-port", type=int, default=52001, help="port UDP (implicit: 52001)")
    parser.add_argument("--name", help="numele afişat în joc; dacă lipsește, se cere în consolă")
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    player_name = arguments.name or input("Numele tău (2–20 caractere): ").strip()
    QuizClient(arguments.host, arguments.tcp_port, arguments.udp_port, player_name).run()
