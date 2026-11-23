# Code Slides

App web per costruire deck di slide di codice con transizioni **Magic Move** tra
slide consecutive. Stato attuale: **CRUD deck/slide ed editor (M2)** — elenco deck,
editor a tre zone, CodeMirror 6, autosave, riordino e duplica slide. Anteprima
animata e allegati arrivano in M3, pubblicazione e player in M4 (vedi
`_docs/REQUISITI.md`).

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
- `/studio/` — elenco dei propri deck e creazione di un nuovo deck
- `/studio/decks/<id>` — editor della slide (miniature / codice / proprietà)

L'editor carica CodeMirror 6, Shiki e SortableJS come moduli ESM da esm.sh
tramite un import map con versioni pinnate: **serve connessione**, non ci sono
pacchetti JS da installare e nessun bundler. Il salvataggio è automatico
(`PATCH /studio/slides/<id>` e `PATCH /studio/decks/<id>`) con indicatore di
stato; il tema dell'editor è fissato su `github-dark` (selettore temi in M3).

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
  studio/          # area autore: CRUD, autosave, riordino, duplica
  play/            # area pubblica (placeholder player)
  templates/
    studio/        # elenco deck ed editor a tre zone
  static/
    editor.js      # CodeMirror, SortableJS, autosave e selettore Shiki
    editor.css     # layout a tre zone e tema github-dark
tests/
instance/          # DB SQLite e upload (fuori da git)
```

## Decisioni prese

- **Build JS:** nessun bundler e nessuna installazione di pacchetti JS in dev.
  Il codice dell'app sta in `static/` come ES modules.
- **CDN:** dipendenze frontend via esm.sh con versioni pinnate in un import map;
  la demo richiede rete.
- **Editor/rendering:** CodeMirror 6 per modificare, Shiki per anteprima/player;
  tema `github-dark`. Magic Move userà `@shikijs/magic-move` (vecchio nome:
  `shiki-magic-move`).
- **Spike M0:** rinviato; validazione dell'animazione in M3.
- **Credenziali autore:** file `.env` + `.env.example`, caricati con
  `python-dotenv`; password non passata argomento da riga di comando.
- `next` dopo il login accetta solo URL relativi, per evitare redirect aperti
  (Werkzeug 3.1 non espone più `url_has_allowed_host_and_scheme`).
