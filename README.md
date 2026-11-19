# retele

## Quiz Duel — proiect la Principiile Rețelelor de Calculatoare

Quiz Duel este o aplicație client–server cu o interfață grafică în browser. Jucătorii răspund la întrebări despre rețele, văd clasamentul live și pot trimite răspunsuri prin TCP sau UDP. `client.py` rămâne disponibil ca variantă de terminal. Interfața locală nu are nevoie de Tkinter sau de biblioteci externe.

Proiectul respectă cerința de bază pentru nota 5: comunicare **bidirecțională** client–server prin **TCP și UDP**. Include și o cerință suplimentară ușor de demonstrat: **concurență cu thread-uri** — serverul poate deservi mai mulți clienți TCP în același timp. GUI-ul afișează întrebările, clasamentul și protocolul folosit pentru răspuns.

Nu sunt necesare biblioteci externe; proiectul folosește Python 3.9+ și un browser obișnuit. `gui_client.py` deschide o pagină locală în browser, iar mesajele jocului circulă în continuare prin socket-urile TCP și UDP ale clientului Python.

## Demonstrație rapidă (pe același calculator)

Deschide două terminale în folderul proiectului. Serverul rulează în primul terminal; interfața grafică se deschide într-o filă nouă a browserului.

În primul terminal pornește serverul:

```bash
python3 server.py
```

În al doilea terminal pornește clientul grafic:

```bash
python3 gui_client.py
```

Browserul se deschide la o adresă locală afișată în terminal (portul interfeței se alege automat). În pagină lasă `127.0.0.1`, porturile `52000` și `52001`, scrie numele `Ana` și apasă **Conectare**. Dacă browserul nu se deschide singur, copiază adresa `http://127.0.0.1:...` afișată în terminal. Apoi:

- Apasă **Ping TCP + UDP** și verifică în tabul **Activitate rețea** că apar două răspunsuri `PONG`.
- Apasă **Start / următoarea**. GUI-ul afișează întrebarea o singură dată și indică dacă a fost primită prin `TCP + UDP`.
- Selectează răspunsul `2` și apasă **Răspunde prin TCP**.
- Apasă din nou **Start / următoarea**, selectează răspunsul `3` și apasă **Răspunde prin UDP**.
- Pentru chat, deschide tabul **Chat (TCP)**.

Pentru a arăta concurența, deschide un al treilea terminal și pornește încă un client:

```bash
python3 gui_client.py
```

Se deschide o a doua filă de browser. Conectează al doilea client ca `Mihai`. Ambele file primesc întrebările și clasamentul. Serverul rămâne în terminal și afișează conexiunile și răspunsurile. Oprește un client cu `Ctrl+C` în terminalul din care l-ai pornit.

## Pornire din VS Code

1. Instalează extensia **Python** de la Microsoft dacă VS Code o cere.
2. Alege `File → Open Folder...` și selectează folderul `retele`.
3. Deschide `server.py`, apoi apasă butonul ▶ sau deschide terminalul integrat și rulează `python3 server.py`.
4. Apasă `+` în zona Terminal pentru un al doilea terminal; rulează `python3 gui_client.py`. Se deschide browserul; dacă nu, copiază adresa afișată în terminal.

Este important ca serverul să pornească înaintea clientului.

## Pornire din PyCharm / IntelliJ IDEA cu plugin Python

1. `Open` → selectează folderul proiectului.
2. La primul fișier Python, alege un interpreter Python 3.9 sau mai nou.
3. Click dreapta pe `server.py` → **Run 'server'**.
4. Click dreapta pe `gui_client.py` → **Run 'gui_client'**; se deschide browserul. Completează numele în pagină și apasă **Conectare**.

## Două calculatoare din aceeași rețea

Pe calculatorul server:

```bash
python3 server.py --host 0.0.0.0
```

Identifică IP-ul local al serverului (de exemplu `192.168.1.23`). Pe calculatorul client pornește `python3 gui_client.py`, apoi completează IP-ul serverului în câmpul **Server / IP** din pagina care se deschide.

Porturile implicite sunt **52000/TCP** și **52001/UDP**. Dacă sistemul întreabă despre firewall, permite Python pentru rețeaua locală sau permite aceste două porturi. Dacă unul este ocupat, pornește serverul cu porturi alternative, de exemplu `python3 server.py --tcp-port 52010 --udp-port 52011`, apoi introdu aceleași numere în câmpurile TCP și UDP din GUI.

## Acțiuni în GUI și comenzile clientului de terminal

În pagina web locală, butoanele corespund acestor mesaje:

| Acțiune GUI | Ce trimite / face | Protocol |
| --- | --- | --- |
| **Start / următoarea** | cere serverului următoarea întrebare | TCP |
| **Răspunde prin TCP** | trimite varianta selectată | TCP |
| **Răspunde prin UDP** | trimite varianta selectată ca datagramă | UDP |
| **Ping TCP + UDP** | verifică ambele conexiuni | TCP + UDP |
| **Chat (TCP)** | trimite mesaj tuturor clienților | TCP |

Alternativ, clientul de terminal `client.py` acceptă comenzile:

| Comandă | Ce face | Protocol |
| --- | --- | --- |
| `start` / `next` | pornește următoarea întrebare | TCP |
| `answer 1` ... `answer 4` | răspuns cu confirmare fiabilă | TCP |
| `udp 1` ... `udp 4` | răspuns trimis ca datagramă | UDP |
| `ping` | verifică ambele legături | TCP + UDP |
| `chat salut!` | trimite mesaj tuturor | TCP |
| `help` | afișează comenzile | local |
| `quit` | închide clientul | local |

## Explicație pe scurt pentru prezentare

### Ce este un socket?

Un **socket** este un capăt de comunicare în rețea. Îl putem vedea ca o ușă identificată prin adresa IP și port. Serverul creează socket-uri și ascultă; clientul se conectează sau trimite date către ele.

### TCP vs. UDP

| | TCP | UDP |
| --- | --- | --- |
| Conexiune | Da, prin `connect` / `accept` | Nu; se trimit datagrame independente |
| Garanții | Datele ajung în ordine sau se semnalează eroare | Un pachet poate fi pierdut, duplicat ori ajunge în altă ordine |
| Avantaj | Fiabilitate | Viteză și overhead mic |
| În proiect | conectare, întrebări, chat, răspuns `answer` | înregistrare, întrebări, răspuns `udp`, `ping` |

În acest proiect serverul **primește și trimite** mesaje pe ambele protocoale. Deci comunicarea este bidirecțională, nu doar client → server.

### Cum este organizat codul

```text
Browser ── HTTP local ──► gui_client.py ── TCP ──► server.py ── TCP ──► client
                             └────────── UDP ──► server.py ── UDP ──► client
```

- `server.py` deschide un socket TCP pe portul 52000 și unul UDP pe portul 52001.
- Pentru fiecare client TCP acceptat, serverul creează un **thread** separat. Astfel un client lent nu blochează ceilalți clienți.
- Mai există un thread pentru bucla UDP. Un lock protejează lista de clienți, scorurile și trimiterea simultană pe TCP.
- Mesajele sunt obiecte JSON. În TCP fiecare mesaj are o linie proprie; în UDP un mesaj ocupă o singură datagramă.
- Clientul grafic are thread-uri separate pentru recepția TCP și UDP; pagina cere periodic starea actualizată de la procesul local `gui_client.py`. HTTP este folosit doar între browser și interfața locală; comunicarea proiectului cu serverul Quiz Duel rămâne TCP și UDP.

### Mini-scenariu de prezentare (1–2 minute)

> „Am făcut Quiz Duel, o aplicație client–server cu interfață grafică. Serverul ascultă simultan pe portul 52000 prin TCP și 52001 prin UDP. Clientul se conectează prin TCP, apoi își înregistrează adresa UDP. Din GUI aleg o variantă și protocolul de trimitere; serverul răspunde prin același protocol și actualizează clasamentul. Serverul folosește thread-uri pentru clienți multipli.”

## Verificare rapidă

Verifică sintaxa înainte de prezentare:

```bash
python3 -m py_compile common.py server.py client.py gui_client.py
```

## Fișiere

| Fișier | Rol |
| --- | --- |
| `server.py` | server concurent TCP + UDP și logica quizului |
| `gui_client.py` | client TCP + UDP și server HTTP local pentru interfața grafică |
| `gui.html` | pagină web cu joc, clasament, chat și activitate rețea |
| `client.py` | client de terminal alternativ care folosește ambele transporturi |
| `common.py` | protocol JSON, validare și afișare comună |
| `README.md` | ghid de rulare și teorie pentru prezentare |
