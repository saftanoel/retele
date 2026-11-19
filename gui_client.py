#!/usr/bin/env python3
"""Interfață grafică Tkinter pentru clientul Quiz Duel.

Pornește server.py separat, apoi rulează `python3 gui_client.py`.
Tkinter face parte din distribuțiile Python standard care includ Tcl/Tk.
"""

from __future__ import annotations

import queue
import socket
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, scrolledtext, ttk
from typing import Any, Dict, Optional, Set, Tuple

from common import clean_name, decode_message, read_tcp_messages, send_tcp, send_udp


BACKGROUND = "#edf2f8"
CARD = "#ffffff"
INK = "#172033"
MUTED = "#637083"
BLUE = "#2457d6"
GREEN = "#15803d"
RED = "#b42318"


class QuizDuelGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Quiz Duel — Client")
        self.root.geometry("1080x790")
        self.root.minsize(900, 680)
        self.root.configure(bg=BACKGROUND)

        self.events: queue.Queue[Tuple[str, Any]] = queue.Queue()
        self.tcp_socket: Optional[socket.socket] = None
        self.udp_socket: Optional[socket.socket] = None
        self.tcp_reader: Any = None
        self.token: Optional[str] = None
        self.tcp_send_lock = threading.Lock()
        self.connected = False
        self.connecting = False
        self.running = threading.Event()
        self.player_name = ""
        self.host = "127.0.0.1"
        self.udp_port = 52001
        self.current_round = -1
        self.submitted_round: Optional[int] = None
        self.round_transports: Dict[int, Set[str]] = {}

        self.host_var = tk.StringVar(value="127.0.0.1")
        self.tcp_port_var = tk.StringVar(value="52000")
        self.udp_port_var = tk.StringVar(value="52001")
        self.name_var = tk.StringVar(value="")
        self.connection_var = tk.StringVar(value="Deconectat")
        self.round_var = tk.StringVar(value="Nicio rundă activă")
        self.question_var = tk.StringVar(value="Conectează-te la server pentru a începe.")
        self.transport_var = tk.StringVar(value="Întrebările și răspunsurile vor apărea aici.")
        self.answer_var = tk.IntVar(value=0)
        self.option_vars = [tk.StringVar(value=f"{index}. —") for index in range(1, 5)]

        self._configure_style()
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(80, self._poll_events)

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background=BACKGROUND)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BACKGROUND, foreground=INK, font=("Helvetica", 11))
        style.configure("Card.TLabel", background=CARD, foreground=INK, font=("Helvetica", 11))
        style.configure("Title.TLabel", background=BACKGROUND, foreground=INK, font=("Helvetica", 25, "bold"))
        style.configure("Subtitle.TLabel", background=BACKGROUND, foreground=MUTED, font=("Helvetica", 11))
        style.configure("Status.TLabel", background=CARD, foreground=BLUE, font=("Helvetica", 10, "bold"))
        style.configure("TLabelFrame", background=CARD)
        style.configure("TLabelFrame.Label", background=CARD, foreground=INK, font=("Helvetica", 12, "bold"))
        style.configure("TButton", font=("Helvetica", 11), padding=(10, 7))
        style.configure("Accent.TButton", background=BLUE, foreground="white", font=("Helvetica", 11, "bold"))
        style.map("Accent.TButton", background=[("active", "#1845b5"), ("disabled", "#aab7d2")])
        style.configure("Treeview", rowheight=27, font=("Helvetica", 10), background="white", fieldbackground="white")
        style.configure("Treeview.Heading", font=("Helvetica", 10, "bold"))
        style.configure("TRadiobutton", background=CARD, foreground=INK, font=("Helvetica", 12), padding=5)
        style.map("TRadiobutton", background=[("active", CARD)])

    def _build_ui(self) -> None:
        page = ttk.Frame(self.root, padding=(20, 16))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3, weight=1)

        heading = ttk.Frame(page)
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 13))
        ttk.Label(heading, text="QUIZ DUEL", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            heading,
            text="Quiz multiplayer prin TCP și UDP · alege un răspuns și vezi scorul live",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        self.connection_card = ttk.LabelFrame(page, text="Conexiune la server", padding=12)
        self.connection_card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        for column, weight in enumerate((3, 1, 1, 2, 2)):
            self.connection_card.columnconfigure(column, weight=weight)
        self._field(self.connection_card, "Server / IP", self.host_var, 0)
        self._field(self.connection_card, "Port TCP", self.tcp_port_var, 1)
        self._field(self.connection_card, "Port UDP", self.udp_port_var, 2)
        self._field(self.connection_card, "Numele tău", self.name_var, 3)
        self.connect_button = ttk.Button(
            self.connection_card, text="Conectare", style="Accent.TButton", command=self.connect
        )
        self.connect_button.grid(row=1, column=4, sticky="ew", padx=(8, 0), pady=(3, 0))
        ttk.Label(self.connection_card, textvariable=self.connection_var, style="Status.TLabel").grid(
            row=2, column=0, columnspan=5, sticky="w", pady=(10, 0)
        )

        content = ttk.Frame(page)
        content.grid(row=2, column=0, sticky="nsew", pady=(0, 14))
        content.columnconfigure(0, weight=3)
        content.columnconfigure(1, weight=2)
        content.rowconfigure(0, weight=1)

        self._build_game_card(content)
        self._build_score_card(content)
        self._build_bottom_tabs(page)

    @staticmethod
    def _field(parent: ttk.LabelFrame, label: str, variable: tk.StringVar, column: int) -> None:
        ttk.Label(parent, text=label).grid(row=0, column=column, sticky="w", padx=(0, 8))
        entry = ttk.Entry(parent, textvariable=variable)
        entry.grid(row=1, column=column, sticky="ew", padx=(0, 8), pady=(3, 0))
        if label == "Server / IP":
            entry.configure(width=22)

    def _build_game_card(self, parent: ttk.Frame) -> None:
        card = ttk.LabelFrame(parent, text="Joc", padding=16)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        card.columnconfigure(0, weight=1)

        top = ttk.Frame(card, style="Card.TFrame")
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, textvariable=self.round_var, style="Card.TLabel", font=("Helvetica", 13, "bold")).pack(side="left")
        self.start_button = ttk.Button(top, text="Start / următoarea", command=self.start_round, state="disabled")
        self.start_button.pack(side="right")

        self.question_label = ttk.Label(
            card,
            textvariable=self.question_var,
            style="Card.TLabel",
            font=("Helvetica", 16, "bold"),
            wraplength=600,
            justify="left",
        )
        self.question_label.grid(row=1, column=0, sticky="ew", pady=(20, 12))

        options = ttk.Frame(card, style="Card.TFrame")
        options.grid(row=2, column=0, sticky="ew")
        self.option_buttons = []
        for index, option_var in enumerate(self.option_vars, start=1):
            radio = ttk.Radiobutton(
                options,
                textvariable=option_var,
                variable=self.answer_var,
                value=index,
                state="disabled",
            )
            radio.pack(fill="x", anchor="w", pady=2)
            self.option_buttons.append(radio)

        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=3, column=0, sticky="ew", pady=(14, 7))
        self.tcp_answer_button = ttk.Button(
            actions, text="Răspunde prin TCP", command=lambda: self.submit_answer("TCP"), state="disabled"
        )
        self.tcp_answer_button.pack(side="left", padx=(0, 8))
        self.udp_answer_button = ttk.Button(
            actions, text="Răspunde prin UDP", command=lambda: self.submit_answer("UDP"), state="disabled"
        )
        self.udp_answer_button.pack(side="left", padx=(0, 8))
        self.ping_button = ttk.Button(actions, text="Ping TCP + UDP", command=self.ping, state="disabled")
        self.ping_button.pack(side="left")

        ttk.Label(card, textvariable=self.transport_var, style="Card.TLabel", foreground=MUTED).grid(
            row=4, column=0, sticky="w", pady=(7, 0)
        )

    def _build_score_card(self, parent: ttk.Frame) -> None:
        card = ttk.LabelFrame(parent, text="Clasament", padding=12)
        card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        card.columnconfigure(0, weight=1)
        card.rowconfigure(0, weight=1)
        self.score_tree = ttk.Treeview(card, columns=("name", "points"), show="headings", height=10)
        self.score_tree.heading("name", text="Jucător")
        self.score_tree.heading("points", text="Puncte")
        self.score_tree.column("name", anchor="w", width=150)
        self.score_tree.column("points", anchor="center", width=75)
        self.score_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(card, orient="vertical", command=self.score_tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.score_tree.configure(yscrollcommand=scrollbar.set)
        ttk.Label(
            card,
            text="Scorurile se actualizează după fiecare răspuns.",
            style="Card.TLabel",
            foreground=MUTED,
            wraplength=250,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def _build_bottom_tabs(self, parent: ttk.Frame) -> None:
        tabs = ttk.Notebook(parent)
        tabs.grid(row=3, column=0, sticky="nsew")

        chat_tab = ttk.Frame(tabs, padding=10)
        chat_tab.columnconfigure(0, weight=1)
        chat_tab.rowconfigure(0, weight=1)
        self.chat_view = scrolledtext.ScrolledText(chat_tab, height=7, wrap="word", state="disabled", font=("Helvetica", 10))
        self.chat_view.grid(row=0, column=0, columnspan=2, sticky="nsew", pady=(0, 8))
        self.chat_entry = ttk.Entry(chat_tab)
        self.chat_entry.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.chat_entry.bind("<Return>", self.send_chat)
        self.chat_send_button = ttk.Button(chat_tab, text="Trimite mesaj", command=self.send_chat, state="disabled")
        self.chat_send_button.grid(row=1, column=1)
        self.chat_entry.configure(state="disabled")
        tabs.add(chat_tab, text="Chat (TCP)")

        log_tab = ttk.Frame(tabs, padding=10)
        log_tab.columnconfigure(0, weight=1)
        log_tab.rowconfigure(0, weight=1)
        self.activity_view = scrolledtext.ScrolledText(
            log_tab, height=7, wrap="word", state="disabled", font=("Menlo", 10), background="#f8fafc"
        )
        self.activity_view.grid(row=0, column=0, sticky="nsew")
        tabs.add(log_tab, text="Activitate rețea")

    def connect(self) -> None:
        if self.connected or self.connecting:
            return
        try:
            self.host = self.host_var.get().strip()
            if not self.host:
                raise ValueError("Completează adresa serverului.")
            tcp_port = self._read_port(self.tcp_port_var.get(), "TCP")
            self.udp_port = self._read_port(self.udp_port_var.get(), "UDP")
            self.player_name = clean_name(self.name_var.get())
        except ValueError as error:
            messagebox.showerror("Date invalide", str(error), parent=self.root)
            return

        self.connecting = True
        self.connection_var.set(f"Se conectează la {self.host}:{tcp_port}…")
        self.connect_button.configure(state="disabled")
        threading.Thread(
            target=self._connect_worker,
            args=(self.host, tcp_port, self.udp_port, self.player_name),
            name="gui-connect",
            daemon=True,
        ).start()

    @staticmethod
    def _read_port(value: str, label: str) -> int:
        try:
            port = int(value)
        except ValueError as error:
            raise ValueError(f"Portul {label} trebuie să fie un număr.") from error
        if not 1 <= port <= 65535:
            raise ValueError(f"Portul {label} trebuie să fie între 1 și 65535.")
        return port

    def _connect_worker(self, host: str, tcp_port: int, udp_port: int, name: str) -> None:
        tcp_sock: Optional[socket.socket] = None
        udp_sock: Optional[socket.socket] = None
        try:
            tcp_sock = socket.create_connection((host, tcp_port), timeout=5)
            tcp_sock.settimeout(None)
            send_tcp(tcp_sock, {"type": "HELLO", "name": name}, self.tcp_send_lock)
            reader = tcp_sock.makefile("r", encoding="utf-8", newline="\n")
            welcome = next(iter(read_tcp_messages(reader)))
            if welcome.get("type") == "ERROR":
                raise ConnectionError(str(welcome.get("message", "Serverul a refuzat conexiunea.")))
            if welcome.get("type") != "WELCOME":
                raise ConnectionError("Serverul a trimis un răspuns neașteptat.")

            self.udp_port = int(welcome.get("udp_port", udp_port))
            token = str(welcome["token"])
            udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp_sock.bind(("", 0))
            udp_sock.settimeout(0.5)
            self.tcp_socket = tcp_sock
            self.udp_socket = udp_sock
            self.tcp_reader = reader
            self.running.set()

            threading.Thread(
                target=self._tcp_receive_loop, args=(tcp_sock, reader), name="gui-tcp-receiver", daemon=True
            ).start()
            threading.Thread(
                target=self._udp_receive_loop, args=(udp_sock,), name="gui-udp-receiver", daemon=True
            ).start()
            send_udp(
                udp_sock,
                {"type": "REGISTER_UDP", "name": name, "token": token},
                (host, self.udp_port),
            )
            self.events.put(("connected", welcome))
        except (OSError, ValueError, KeyError, StopIteration, ConnectionError) as error:
            self.running.clear()
            self.tcp_socket = None
            self.udp_socket = None
            for sock in (tcp_sock, udp_sock):
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            self.events.put(("connect_error", str(error)))

    def start_round(self) -> None:
        self._send_tcp({"type": "START"})

    def ping(self) -> None:
        self._send_tcp({"type": "PING"})
        self._send_udp({"type": "PING"})

    def submit_answer(self, transport: str) -> None:
        selected = self.answer_var.get()
        if self.current_round < 0:
            messagebox.showinfo("Nicio întrebare", "Apasă mai întâi «Start / următoarea».", parent=self.root)
            return
        if selected not in (1, 2, 3, 4):
            messagebox.showinfo("Alege un răspuns", "Selectează una dintre variantele 1–4.", parent=self.root)
            return
        if self.submitted_round == self.current_round:
            messagebox.showinfo("Răspuns trimis", "Ai răspuns deja în această rundă.", parent=self.root)
            return

        message = {"type": "ANSWER", "answer": selected}
        if transport == "UDP":
            message.update({"name": self.player_name, "token": getattr(self, "token", "")})
            self._send_udp(message)
        else:
            self._send_tcp(message)
        self.submitted_round = self.current_round
        self._set_answer_controls("disabled")
        self.transport_var.set(f"Răspunsul {selected} a fost trimis prin {transport}; aștept confirmarea serverului.")
        self._append_activity(f"Client → server [{transport}]: ANSWER {selected}")

    def send_chat(self, _event: Optional[tk.Event] = None) -> str:
        if not self.connected:
            return "break"
        text = self.chat_entry.get().strip()
        if text:
            self._send_tcp({"type": "CHAT", "text": text})
            self.chat_entry.delete(0, "end")
        return "break"

    def _send_tcp(self, message: Dict[str, Any]) -> None:
        if not self.connected or self.tcp_socket is None:
            return
        try:
            send_tcp(self.tcp_socket, message, self.tcp_send_lock)
        except OSError as error:
            self.events.put(("connection_lost", f"Conexiunea TCP s-a întrerupt: {error}"))

    def _send_udp(self, message: Dict[str, Any]) -> None:
        if not self.connected or self.udp_socket is None:
            return
        try:
            send_udp(self.udp_socket, message, (self.host, self.udp_port))
        except OSError as error:
            self._append_activity(f"Eroare UDP la trimitere: {error}")

    def _tcp_receive_loop(self, sock: socket.socket, reader: Any) -> None:
        reason = "Conexiunea TCP cu serverul s-a închis."
        try:
            for message in read_tcp_messages(reader):
                self.events.put(("message", (message, "TCP")))
        except (ConnectionError, OSError, ValueError) as error:
            reason = f"Conexiunea TCP s-a închis: {error}"
        finally:
            if self.running.is_set():
                self.events.put(("connection_lost", reason))

    def _udp_receive_loop(self, sock: socket.socket) -> None:
        while self.running.is_set():
            try:
                data, _address = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self.events.put(("message", (decode_message(data), "UDP")))
            except ValueError as error:
                self.events.put(("activity", f"Datagramă UDP invalidă: {error}"))

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "connected":
                    self.connecting = False
                    self.connected = True
                    self.token = str(payload.get("token", ""))
                    self.tcp_port_var.set(str(payload.get("tcp_port", self.tcp_port_var.get())))
                    self.udp_port = int(payload.get("udp_port", self.udp_port))
                    self.udp_port_var.set(str(self.udp_port))
                    self.connection_var.set(f"Conectat ca {self.player_name} la {self.host} · TCP + UDP")
                    self.connect_button.configure(text="Conectat", state="disabled")
                    self.start_button.configure(state="normal")
                    self.ping_button.configure(state="normal")
                    self.chat_entry.configure(state="normal")
                    self.chat_send_button.configure(state="normal")
                    self._set_connection_fields("disabled")
                    if self.current_round >= 0 and self.submitted_round != self.current_round:
                        self._set_answer_controls("normal")
                    self._append_activity(f"Conectat la server prin TCP ({self.tcp_port_var.get()}).")
                elif kind == "connect_error":
                    self.connecting = False
                    self.connect_button.configure(state="normal")
                    self.connection_var.set("Conectarea a eșuat")
                    messagebox.showerror("Conectare eșuată", str(payload), parent=self.root)
                elif kind == "connection_lost":
                    self.connected = False
                    self.running.clear()
                    self.connection_var.set("Conexiune pierdută · închide și redeschide clientul pentru reconectare")
                    self._set_answer_controls("disabled")
                    self.start_button.configure(state="disabled")
                    self.ping_button.configure(state="disabled")
                    self.chat_entry.configure(state="disabled")
                    self.chat_send_button.configure(state="disabled")
                    self.connect_button.configure(text="Conexiune pierdută", state="disabled")
                    self._close_sockets()
                    self._append_activity(str(payload))
                elif kind == "message":
                    message, transport = payload
                    self._handle_message(message, transport)
                elif kind == "activity":
                    self._append_activity(str(payload))
        except queue.Empty:
            pass
        if self.root.winfo_exists():
            self.root.after(80, self._poll_events)

    def _handle_message(self, message: Dict[str, Any], transport: str) -> None:
        message_type = message.get("type")
        if message_type == "ROUND":
            round_number = int(message.get("round", 0))
            if round_number != self.current_round:
                self.current_round = round_number
                self.submitted_round = None
                self.answer_var.set(0)
                self.round_var.set(f"RUNDA {round_number}")
                self.question_var.set(str(message.get("question", "")))
                self.question_label.configure(foreground=INK)
                options = message.get("options", [])
                for index, variable in enumerate(self.option_vars):
                    option = options[index] if index < len(options) else "—"
                    variable.set(f"{index + 1}. {option}")
                self._set_answer_controls("normal")
            channels = self.round_transports.setdefault(round_number, set())
            channels.add(transport)
            channel_text = " + ".join(sorted(channels))
            self.transport_var.set(f"Întrebare primită prin {channel_text} · răspunde prin TCP sau UDP.")
            self._append_activity(f"Server → client [{transport}]: ROUND {round_number}")
        elif message_type == "SCOREBOARD":
            self._update_scoreboard(message.get("players", []))
            self._append_activity(f"Clasament actualizat prin {transport}.")
        elif message_type == "CHAT":
            self._append_chat(f"{message.get('from', 'Jucător')}: {message.get('text', '')}")
        elif message_type == "ANSWER_RESULT":
            result_color = GREEN if message.get("correct") else RED
            self.transport_var.set(str(message.get("message", "Răspuns procesat.")) + f" · confirmare {transport}")
            self._append_activity(f"Server → client [{transport}]: {message.get('message', '')}")
            self.question_label.configure(foreground=result_color)
        elif message_type == "UDP_READY":
            self.connection_var.set(f"Conectat ca {self.player_name} · TCP și UDP active")
            self._append_activity("Server → client [UDP]: UDP_READY")
        elif message_type == "PONG":
            self._append_activity(f"Server → client [{transport}]: PONG ({message.get('transport')})")
        elif message_type == "INFO":
            self._append_activity(f"[{transport}] {message.get('message', '')}")
        elif message_type == "ERROR":
            self.transport_var.set(str(message.get("message", "Eroare de la server.")))
            self._append_activity(f"Eroare [{transport}]: {message.get('message', '')}")
        else:
            self._append_activity(f"[{transport}] {message}")

    def _update_scoreboard(self, players: Any) -> None:
        for item in self.score_tree.get_children():
            self.score_tree.delete(item)
        for player in players:
            self.score_tree.insert("", "end", values=(player.get("name", "?"), player.get("points", 0)))

    def _set_answer_controls(self, state: str) -> None:
        for radio in getattr(self, "option_buttons", []):
            radio.configure(state=state)
        for button_name in ("tcp_answer_button", "udp_answer_button"):
            button = getattr(self, button_name, None)
            if button is not None:
                button.configure(state=state if self.connected else "disabled")

    def _set_connection_fields(self, state: str) -> None:
        for child in self.connection_card.winfo_children():
            if isinstance(child, ttk.Entry):
                child.configure(state=state)

    def _append_activity(self, text: str) -> None:
        if not hasattr(self, "activity_view"):
            return
        stamp = datetime.now().strftime("%H:%M:%S")
        self._append_text(self.activity_view, f"{stamp}  {text}\n")

    def _append_chat(self, text: str) -> None:
        self._append_text(self.chat_view, text + "\n")

    @staticmethod
    def _append_text(widget: scrolledtext.ScrolledText, text: str) -> None:
        widget.configure(state="normal")
        widget.insert("end", text)
        widget.see("end")
        widget.configure(state="disabled")

    def close(self) -> None:
        self.running.clear()
        self._close_sockets()
        self.root.destroy()

    def _close_sockets(self) -> None:
        sockets = (self.tcp_socket, self.udp_socket)
        self.tcp_socket = None
        self.udp_socket = None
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


def main() -> None:
    root = tk.Tk()
    QuizDuelGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
