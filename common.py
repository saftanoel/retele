"""Funcții comune pentru proiectul Quiz Duel.

Protocolul TCP trimite un obiect JSON pe fiecare linie. Pentru UDP, fiecare
datagramă conține un singur obiect JSON. JSON-ul face mesajele ușor de urmărit
în timpul demonstrației și nu necesită biblioteci externe.
"""

from __future__ import annotations

import json
import socket
import threading
from typing import Any, Dict, Iterable

MAX_UDP_MESSAGE = 4096


class Colour:
    """Coduri ANSI folosite doar pentru un terminal mai lizibil."""

    RESET = "\033[0m"
    BOLD = "\033[1m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    MAGENTA = "\033[95m"


def encode_message(message: Dict[str, Any], newline: bool = False) -> bytes:
    """Transformă un mesaj într-un JSON UTF-8 compact."""
    suffix = "\n" if newline else ""
    return (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + suffix).encode("utf-8")


def decode_message(data: bytes) -> Dict[str, Any]:
    """Decodează un mesaj JSON și produce ValueError pentru mesaje invalide."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Mesajul nu este JSON UTF-8 valid") from error
    if not isinstance(value, dict) or not isinstance(value.get("type"), str):
        raise ValueError("Mesajul trebuie să fie un obiect JSON cu câmpul 'type'")
    return value


def send_tcp(sock: socket.socket, message: Dict[str, Any], lock: threading.Lock) -> None:
    """Trimite atomic o linie JSON pe un socket TCP partajat de thread-uri."""
    with lock:
        sock.sendall(encode_message(message, newline=True))


def read_tcp_messages(reader: Any) -> Iterable[Dict[str, Any]]:
    """Citește obiecte JSON delimitate prin newline de pe un stream TCP."""
    for line in reader:
        if len(line) > MAX_UDP_MESSAGE:
            raise ValueError("Mesaj TCP prea lung")
        if line.strip():
            yield decode_message(line.encode("utf-8"))


def send_udp(sock: socket.socket, message: Dict[str, Any], address: tuple[str, int]) -> None:
    """Trimite un JSON într-o singură datagramă UDP."""
    sock.sendto(encode_message(message), address)


def display_banner(title: str) -> str:
    width = max(52, len(title) + 10)
    return "\n".join((
        f"{Colour.CYAN}{Colour.BOLD}╔{'═' * (width - 2)}╗",
        f"║{title.center(width - 2)}║",
        f"╚{'═' * (width - 2)}╝{Colour.RESET}",
    ))


def clean_name(value: Any) -> str:
    """Validează numele scurt afişat în lobby."""
    if not isinstance(value, str):
        raise ValueError("Numele trebuie să fie text")
    name = " ".join(value.strip().split())
    if not 2 <= len(name) <= 20:
        raise ValueError("Numele trebuie să conțină între 2 și 20 de caractere")
    if any(not (character.isalnum() or character in " -_") for character in name):
        raise ValueError("Numele poate avea doar litere, cifre, spațiu, - sau _")
    return name
