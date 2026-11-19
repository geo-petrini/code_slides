# Code Slides

App web per costruire deck di slide di codice con transizioni **Magic Move** tra
slide consecutive. Stato attuale: **fondamenta (M1)** — modelli, autenticazione e
controllo di ownership. Editor, animazione e player pubblico arrivano nelle
milestone successive (vedi `_docs/REQUISITI.md`).

## Avvio

Richiesto Python 3.10+ (sviluppato con Python 3.14).

```bash
python3 -m venv .venv
source .venv/bin/activate          # su Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
```

### Configurazione (.env)

Le impostazioni locali e i segreti stanno in un file `.env` **non committato**.
Parti dall'esempio:

```bash
cp .env.example .env
```

Poi modifica `.env`:

| Variabile | Uso |
|---|---|
| `SECRET_KEY` | chiave segreta di Flask; usa una stringa casuale lunga |
| `AUTHOR_EMAIL` | email dell'autore creato da `flask create-author` |
| `AUTHOR_PASSWORD` | password dello stesso autore |
| `DATABASE_URL` | opzionale; di default `instance/code_slides.sqlite3` |

Il caricamento avviene con `python-dotenv` (`load_dotenv()` in `app/config.py`),
quindi le variabili sono disponibili sia per l'app sia per i comandi CLI.
Non mettere mai `.env` sotto version control: è già escluso da `.gitignore`.

### Database e autore

```bash
export FLASK_APP=app
flask db upgrade
flask create-author
```

`create-author` legge `AUTHOR_EMAIL` e `AUTHOR_PASSWORD` dal `.env`, crea un
utente con ruolo `author` e non stampa la password. Non esiste registrazione
pubblica: gli autori si creano solo da CLI.

### Server di sviluppo

```bash
flask run --debug
```

- `/` — home pubblica
- `/auth/login` — login autore
- `/studio/` — area autore (richiede login; al momento sola lettura)

### Test

```bash
python -m pytest
```

I test usano un database SQLite in memoria e non toccano `instance/`.

## Struttura

```
app/
  __init__.py      # application factory create_app()
  config.py        # Config / TestingConfig, load_dotenv()
  extensions.py    # db, migrate, login_manager, csrf
  models.py        # User, Deck, Slide, Asset
  cli.py           # flask create-author
  auth/            # login/logout
  studio/          # area autore (ownership)
  play/            # area pubblica (placeholder player)
  templates/
  static/
tests/
instance/          # DB SQLite e upload (fuori da git)
```

## Decisioni prese

- **Build JS:** nessun bundler. Le dipendenze frontend verranno servite come ES
  modules da `static/` senza CDN a runtime (da verificare in M0 con Shiki).
- **Credenziali autore:** file `.env` + `.env.example`, caricati con
  `python-dotenv`; password non passata argomento da riga di comando.
- `next` dopo il login accetta solo URL relativi, per evitare redirect aperti
  (Werkzeug 3.1 non espone più `url_has_allowed_host_and_scheme`).
