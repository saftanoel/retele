# retele

## Quiz Duel — proiect la Principiile Rețelelor de Calculatoare

O aplicație client–server de tip quiz în terminal. Tema este diferită de Battleships: mai mulți participanți răspund la întrebări despre rețele și primesc un clasament live.

Proiectul respectă cerința de bază pentru nota 5: comunicare **bidirecțională** client–server prin **TCP și UDP**. Include și o cerință suplimentară ușor de demonstrat: **concurență cu thread-uri** — serverul poate deservi mai mulți clienți TCP în același timp. Interfața de terminal colorată afișează explicit protocolul fiecărui mesaj.

Nu sunt necesare module externe; este suficient Python 3.9+.

## Demonstrație rapidă (pe același calculator)

Deschide două terminale în folderul proiectului.

În primul terminal pornește serverul:

```bash
python3 server.py
```

În al doilea terminal pornește clientul:

```bash
python3 client.py --name Ana
```

În client scrie, pe rând:

```text
start
answer 2
next
udp 3
ping
```

Ce se vede la prezentare:

1. `start` pleacă de la client la server prin **TCP**, iar întrebarea se întoarce de la server la client prin **TCP** și, după înregistrare, și prin **UDP**.
2. `answer 2` trimite răspunsul prin **TCP**. Serverul trimite înapoi rezultatul și clasamentul.
3. `udp 3` trimite același tip de răspuns, dar într-o **datagramă UDP**. Serverul răspunde prin UDP.
4. `ping` arată două răspunsuri `PONG`: unul TCP, unul UDP.

Pentru a arăta concurența, deschide un al treilea terminal:

```bash
python3 client.py --name Mihai
```

Amândoi clienții primesc întrebările, mesajele de chat și clasamentul. Pe server apar conexiunile și tipul transportului pentru fiecare răspuns.

## Pornire din VS Code

1. Instalează extensia **Python** de la Microsoft dacă VS Code o cere.
2. Alege `File → Open Folder...` și selectează folderul `retele`.
3. Deschide `server.py`, apoi apasă butonul ▶ sau deschide terminalul integrat și rulează `python3 server.py`.
4. Apasă `+` în zona Terminal pentru un al doilea terminal; rulează `python3 client.py --name Ana`.

Este important ca serverul să pornească înaintea clientului.

## Pornire din PyCharm / IntelliJ IDEA cu plugin Python

1. `Open` → selectează folderul proiectului.
2. La primul fișier Python, alege un interpreter Python 3.9 sau mai nou.
3. Click dreapta pe `server.py` → **Run 'server'**.
4. Click dreapta pe `client.py` → **Modify Run Configuration** și în *Parameters* scrie `--name Ana`; apoi rulează configurația.

## Două calculatoare din aceeași rețea

Pe calculatorul server:

```bash
python3 server.py --host 0.0.0.0
```

Identifică IP-ul local al serverului (de exemplu `192.168.1.23`). Pe calculatorul client:

```bash
python3 client.py --host 192.168.1.23 --name Ana
```

Porturile implicite sunt **5000/TCP** și **5001/UDP**. Dacă sistemul întreabă despre firewall, permite Python pentru rețeaua locală sau permite aceste două porturi. Pentru demonstrația de mâine, varianta cu două terminale pe același calculator este cea mai sigură.

## Comenzi client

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
client.py ── TCP ──► server.py ── TCP ──► client.py
client.py ── UDP ──► server.py ── UDP ──► client.py
```

- `server.py` deschide un socket TCP pe portul 5000 și unul UDP pe portul 5001.
- Pentru fiecare client TCP acceptat, serverul creează un **thread** separat. Astfel un client lent nu blochează ceilalți clienți.
- Mai există un thread pentru bucla UDP. Un lock protejează lista de clienți, scorurile și trimiterea simultană pe TCP.
- Mesajele sunt obiecte JSON. În TCP fiecare mesaj are o linie proprie; în UDP un mesaj ocupă o singură datagramă.
- Clientul are două thread-uri de recepție, unul pentru TCP și unul pentru UDP, astfel poate primi date în timp ce utilizatorul tastează o comandă.

### Raportat la proiectul de referință

| Aspect | Jocul de referință | Quiz Duel |
| --- | --- | --- |
| TCP bidirecțional | mutări și mesaje de joc | comenzi, întrebări, răspunsuri și clasament |
| UDP bidirecțional | chat | înregistrare, întrebări, răspunsuri și confirmări |
| Concurență | thread pentru fiecare jucător | thread pentru fiecare client TCP și thread separat pentru UDP |
| Limbaje | Python și C++ | Python |
| Interfață | ferestre Tkinter cu table de joc | interfață în terminal, cu mesaje colorate |

Quiz Duel păstrează tema și codul mai simple, dar permite demonstrarea TCP, UDP și a concurenței. Nu include motor C++ sau interfață grafică Tkinter.

### Mini-scenariu de prezentare (1–2 minute)

> „Am făcut Quiz Duel, o aplicație client–server. Serverul ascultă simultan pe portul 5000 prin TCP și 5001 prin UDP. Clientul trimite `HELLO` prin TCP, primește un token și își înregistrează apoi adresa UDP. Deci avem comunicare în ambele direcții pe ambele protocoale. Prin `answer` trimit răspuns fiabil prin TCP; prin `udp` trimit o datagramă UDP, iar serverul răspunde cu confirmarea. Serverul folosește thread-uri pentru clienți multipli, iar clasamentul este transmis tuturor.”

## Verificare rapidă

Verifică sintaxa înainte de prezentare:

```bash
python3 -m py_compile common.py server.py client.py
```

## Fișiere

| Fișier | Rol |
| --- | --- |
| `server.py` | server concurent TCP + UDP și logica quizului |
| `client.py` | client interactiv care folosește ambele transporturi |
| `common.py` | protocol JSON, validare și afișare comună |
| `README.md` | ghid de rulare și teorie pentru prezentare |
