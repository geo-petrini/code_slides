# Code Slides

App web per costruire deck di slide di codice con transizioni **Magic Move** tra
slide consecutive. Stato attuale: **pubblicazione, gallery e player visitatore
(M4)** — editor con CodeMirror 6, anteprima Shiki/Magic Move, temi chiaro/scuro,
commento Markdown, upload immagine/audio, autosave, riordino e duplica slide,
gallery e player anonimo, export/import ZIP, registrazione, profili e gestione
utenti da parte dell'amministratore (M10).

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
| `ADMIN_EMAIL` | email del primo admin creato da `flask create-admin` |
| `ADMIN_PASSWORD` | password dello stesso admin |
| `DATABASE_URL` | opzionale; di default `instance/code_slides.sqlite3` |
| `UPLOAD_FOLDER` | opzionale; di default `instance/uploads` |
| `MAX_IMAGE_BYTES` | opzionale; default `5242880` (5 MB) |
| `MAX_AUDIO_BYTES` | opzionale; default `10485760` (10 MB) |
| `MAX_ATTACHMENT_BYTES` | opzionale; default `10485760` (10 MB), per gli altri tipi di file |
| `MAX_ATTACHMENTS_PER_SLIDE` | opzionale; default `10` |

Il caricamento avviene con `python-dotenv` (`load_dotenv()` in `app/config.py`),
quindi le variabili sono disponibili sia per l'app sia per i comandi CLI.
Non mettere mai `.env` sotto version control: è già escluso da `.gitignore`.

### Database e primo admin

```bash
export FLASK_APP=app
flask db upgrade
flask create-admin
```

`create-admin` legge `ADMIN_EMAIL` e `ADMIN_PASSWORD` dal `.env`, crea un
utente con ruolo `admin` e non stampa la password. Gli altri account nascono
da `/auth/register` (ruolo `author`) e possono essere promossi da `/admin/` o
da `flask set-role <email> admin`.

### Server di sviluppo

```bash
flask run --debug
```

- `/` — home pubblica
- `/auth/login` — login; `/auth/register` — registrazione self-service
- `/studio/` — elenco dei propri deck, creazione e pubblicazione
- `/studio/profile` — profilo modificabile; `/u/<id>` — profilo pubblico
- `/studio/decks/<id>` — editor (miniature / codice+commento+allegati / anteprima)
- `/studio/decks/<id>/status` — POST per pubblicare o tornare in bozza
- `/play/` — gallery dei soli deck pubblicati
- `/play/<slug>` — player visitatore (anonimo)

L'editor carica CodeMirror 6, Shiki, `@shikijs/magic-move`, SortableJS, `marked`
e `DOMPurify` come moduli ESM da esm.sh tramite un import map con versioni pinnate:
**serve connessione**, non ci sono pacchetti JS da installare e nessun bundler.
Il salvataggio è automatico (`PATCH /studio/slides/<id>`, `PATCH /studio/decks/<id>`)
con indicatore di stato. CodeMirror evidenzia il codice con lo stesso tema del
deck; Tab inserisce 4 spazi e Shift-Tab li rimuove. L'anteprima anima la
transizione dalla slide precedente alla corrente; dopo 1s di inattività ripete la
transizione, in loop se l'opzione è attiva (default). Il delta tra le due slide
è calcolato con il diff dei token: quelli aggiunti entrano in verde e quelli
rimossi escono in rosso. L'animazione è sempre attiva, anche con
`prefers-reduced-motion` (decisione esplicita). I commenti renderizzati stanno
sotto il codice animato. La UI usa Bootstrap 5.3.3 da CDN jsDelivr (con integrità
verificata) e solo pochissimo CSS custom. Nell'editor il commento sta sotto il
codice, gli allegati stanno alla destra del commento; quattro separatori
(slide, commento, allegati, anteprima) si trascinano o si azionano con le frecce.
L'editor occupa sempre tutta l'altezza disponibile: lista slide, codice e
anteprima hanno ciascuno la propria scrollbar, senza scroll della pagina. Sotto
1000px di viewport i pannelli si impilano, gli allegati passano sotto il
commento, i separatori orizzontali spariscono e torna la scrollbar di pagina.
Il selettore "Tema UI" nella navbar sceglie tra Bootstrap chiaro, Slate, Solar e
Darkly (Bootswatch 5.3.3 da CDN con integrità verificata); la preferenza resta
nel browser ed è indipendente dal tema del codice del deck.

Gli allegati sono serviti da `/studio/assets/<id>` solo all'autore proprietario:
ogni upload aggiunge un allegato (fino a `MAX_ATTACHMENTS_PER_SLIDE`) a una lista
unificata, riordinabile con drag & drop e con rimozione singola. Immagini e audio
sono mostrati nell'anteprima; gli altri file compaiono come nome file con link di
download e vengono serviti con `Content-Disposition: attachment`. Nella lista
slide, 📎 indica allegati e 💬 un commento. Il comando `flask cleanup-assets`
elimina eventuali file orfani dalla cartella upload.

La pubblicazione avviene con il pulsante "Pubblica" nello studio (o nell'editor):
lo slug non cambia, quindi i link pubblici restano stabili. La gallery mostra
solo i deck `published`, con titolo, descrizione e link al player. Nel player il
visitatore naviga con pulsanti, frecce o swipe, vede progressione e numero slide,
può copiare il codice e riprodurre l'audio; non c'è autoplay né replay automatico,
che restano esclusivi dell'anteprima dell'editor. Una bozza restituisce 404 a chi
non è l'autore; lo stesso controllo vale per gli asset serviti da
`/play/assets/<id>`.

### Export (M8)

Ogni deck può essere scaricato come `<titolo>.codeslides.zip` dal pulsante
"Esporta ZIP" nello studio o nell'editor, oppure da CLI:

```bash
flask export-deck 1                 # scrive ./Deck-di-A.codeslides.zip
flask export-deck 1 -o backup.zip   # percorso esplicito
```

L'archivio contiene `manifest.json` e i file sotto `assets/`. Il manifest è
versionato (`format: code-slides`, `schema_version: 1`, `db_revision`,
`exported_at`, `generator`), conserva titolo/descrizione/tema/`status` del deck
(solo informativo) e l'ordine di slide e allegati. Ogni allegato ha `ref`, `path`,
`original_name`, `mime`, `size_bytes` e `sha256`. Non compaiono slug, owner, ID
del database né timestamp interni: sono dati locali all'installazione.
Endpoint e CLI sono riservati all'autore del deck (la CLI lavora sul DB attivo).
`validate_manifest()` rifiuta con errore esplicito formati sconosciuti e
versioni non supportate.

### Import (M9)

Dal pulsante "Importa ZIP" in `studio/` si apre `/studio/import`: dopo il caricamento
l'app valida l'archivio e mostra un'anteprima con titolo, tema, slide e numero di
allegati. Solo con "Conferma import" viene creato un **nuovo deck in bozza**,
con slug e ID nuovi e posizioni preservate. L'anteprima è salvata in una cartella
di staging temporanea sul server, non nel cookie di sessione; file vuoti o scaduti
vengono scartati. Attenzione: un nuovo deck con lo stesso titolo riceve uno slug
differente.

Equivalente da CLI (l'owner può essere scelto con `--owner`, altrimenti usa
`ADMIN_EMAIL`):

```bash
flask import-deck backup.codeslides.zip --owner autore@example.com
```

Prima della creazione vengono verificati estensione, dimensione dell'archivio e
dei file decompressi, numero di allegati, percorsi sotto `assets/` (nessun
traversal), checksum, MIME e byte iniziali, applicando i limiti correnti di
upload. La creazione è transazionale: in caso di errore non resta alcun deck
parziale e i file già scritti vengono rimossi. Round-trip export → import →
export preserva i contenuti.

### Account e amministrazione (M10)

La registrazione è self-service su `/auth/register` (email + password di almeno
8 caratteri e conferma, senza verifica via email): crea un autore e accede subito.
Il profilo su `/studio/profile` permette di cambiare nome visualizzato e
biografia; `/u/<id>` mostra la versione pubblica, senza email.

Un account amministratore si crea con `flask create-admin` (credenziali da `.env`)
oppure promuovendo un autore con `flask set-role autore@example.com admin`.
Da `/admin/` l'admin può cercare utenti, sospenderli/riattivarli, cambiare il
ruolo ed eliminarli. La sospensione blocca login e sessioni esistenti, ma i deck
già pubblicati restano visibili; l'eliminazione rimuove anche deck, slide e file
su disco, dopo una pagina di conferma. Non si può toccare il proprio account né
rimuovere l'ultimo admin.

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
  deck_format.py   # manifest versionato, validazione, export/import ZIP
  cli.py           # flask create-admin, set-role, export-deck, import-deck, cleanup-assets
  admin/           # gestione utenti (sospensione, ruoli, eliminazione)
  auth/            # login, logout e registrazione
  studio/          # area autore: CRUD, autosave, allegati, riordino, import, profilo
  play/            # gallery, player e asset pubblici
  uploads.py       # validazione, salvataggio e cleanup degli allegati
  templates/
    _importmap.html  # CDN pinnate condivise tra editor e player
    admin/         # elenco utenti e conferma eliminazione
    auth/          # login e registrazione
    studio/        # elenco deck, editor con anteprima e profilo
    play/          # gallery, player e profilo pubblico
  static/
    editor.js      # CodeMirror, Magic Move, Markdown, upload, autosave
    editor.css     # layout editor, temi e anteprima
    player.js      # Magic Move + slider e tasti di navigazione, copia e asset
    player.css     # gallery, player, temi e delta animato
tests/
instance/          # DB SQLite e upload (fuori da git)
```

## Decisioni prese

- **Build JS:** nessun bundler e nessuna installazione di pacchetti JS in dev.
  Il codice dell'app sta in `static/` come ES modules.
- **CDN:** dipendenze frontend via esm.sh con versioni pinnate in un import map;
  la demo richiede rete.
- **Editor/rendering:** CodeMirror 6 per modificare (legacy mode `mode/<nome>`
  caricati da esm.sh), Shiki per anteprima/player; temi `github-dark`/`github-light`
  applicati a entrambi. Magic Move usa i sotto moduli `/core` e `/renderer` di
  `@shikijs/magic-move` (vecchio nome: `shiki-magic-move`).
- **Commento:** `marked` + `DOMPurify` con sanitizzazione senza attributi e link.
- **Allegati:** UUID sul disco, mime derivato dall'estensione e verificato con i
  magic bytes per immagini/audio, deny-list per i tipi pericolosi, limiti da `.env`;
  duplica slide copia i file, la rimozione compatta le posizioni.
- **Pubblicazione:** `draft`/`published` con slug immutabile; gallery limitata a
  titolo, descrizione e link. Il player non ha replay né autoplay: anima solo al
  cambio slide, come l'anteprima ma senza timer.
- **Spike M0:** rinviato; validazione dell'animazione completata in M3.
- **Credenziali autore:** file `.env` + `.env.example`, caricati con
  `python-dotenv`; password non passata argomento da riga di comando.
- `next` dopo il login accetta solo URL relativi, per evitare redirect aperti
  (Werkzeug 3.1 non espone più `url_has_allowed_host_and_scheme`).
