# Code Slides: requisiti e istruzioni per l'agent

> Documento di riferimento per lo sviluppo in modalità **H3** (Human Agency Scale: partnership paritaria).
> L'agent legge questo file all'inizio di ogni sessione e lo considera la fonte di verità. Se un punto è ambiguo o in conflitto con la realtà del codice, **si ferma e chiede**, non decide da solo.

---

## 1. Visione

App web per costruire **deck di slide di codice**. Ogni slide contiene codice; passando da una slide alla successiva il sistema anima la differenza con l'effetto **Magic Move** (token che si spostano, compaiono, scompaiono).

Ogni slide può avere: **titolo**, **commento scritto** e fino a
`MAX_ATTACHMENTS_PER_SLIDE` **allegati di qualunque tipo** (immagini mostrate,
audio con player, gli altri come nome file e download).

Due tipi di utente:

- **Autore** (con login): crea, modifica e pubblica i deck.
- **Visitatore**: accede in modalità *play* ai deck **pubblicati**, in sola lettura.

**Fuori scopo (esplicito):** export MP4, autoplay temporizzato, altri tipi di animazione oltre al Magic Move (eventualmente in futuro, non prioritari).

---

## 2. Modello dati (Flask-SQLAlchemy, SQLite)

I file stanno su filesystem (`instance/uploads/`), nel DB solo i metadati. Niente BLOB.

**User**
- `id`, `email` (unica), `password_hash`, `role` (`author`), `created_at`

**Deck**
- `id`, `owner_id` (FK User), `title`, `description`
- `theme` (tema Shiki, es. `github-dark`)
- `status` (`draft` | `published`), `slug` (unico, usato nell'URL pubblico)
- `created_at`, `updated_at`

**Slide**
- `id`, `deck_id` (FK, cascade delete), `position` (intero, ordinamento)
- `title`, `code` (testo), `language` (id linguaggio Shiki, **per singola slide**), `comment` (testo)
- `created_at`, `updated_at`

**Asset**
- `id`, `slide_id` (FK, cascade delete), `position` (1-based, compatta)
- `path`, `mime`, `size_bytes`, `original_name`
- Nessun `kind`: la categoria di rendering (`image` | `audio` | `file`) è derivata da `mime`.
- Vincolo applicativo: **al massimo `MAX_ATTACHMENTS_PER_SLIDE` allegati per slide**.

Migrazioni con Flask-Migrate (Alembic). Alla cancellazione di slide/deck i file orfani vanno rimossi dal filesystem.

---

## 3. Requisiti funzionali

### 3.1 Autenticazione
- Login/logout dell'autore (Flask-Login, hash con Werkzeug, protezione CSRF).
- Creazione degli autori tramite comando CLI (`flask create-author`); niente registrazione pubblica per ora.
- Ogni autore vede e modifica **solo** i propri deck.

### 3.2 Gestione deck e slide (area autore)
- CRUD di deck e slide.
- Riordino delle slide con drag & drop.
- **Duplica slide** con un clic (caso d'uso principale: copia la precedente e modifica).
- Autosave con indicatore di stato (salvato / in salvataggio / errore).
- Pubblica / rimetti in bozza un deck.

### 3.3 Editor
- Layout a tre zone: miniature a sinistra, editor al centro, proprietà della slide a destra (titolo, linguaggio, commento, immagine, audio).
- Editor di codice con syntax highlight (CodeMirror 6).
- Selettore linguaggio per slide, con **tutti i linguaggi supportati da Shiki**.
- Anteprima live della transizione dalla slide precedente a quella corrente.

### 3.4 Animazione
- **Magic Move** nativo tramite `@shikijs/magic-move` (nuovo nome di `shiki-magic-move`), tra slide consecutive.
- Il codice animato è sempre testo vero (DOM), mai immagini.
- Il cambio di linguaggio tra due slide consecutive deve funzionare (il diff è a livello di token).
- Durata ed easing: valori di default fissi, configurabili solo se emerge l'esigenza.

### 3.5 Allegati
- **Immagini**: upload, anteprima, zoom, riordino e rimozione.
- **Audio**: upload, player nell'editor e nel player pubblico (play/pausa, barra di avanzamento). **Solo upload**, niente registrazione dal browser.
- **Altri file**: nome del file e link di download, con `Content-Disposition: attachment` e `X-Content-Type-Options: nosniff`.
- Lista unificata nell'editor con contatore `n / MAX_ATTACHMENTS_PER_SLIDE` e pulsante "Sfoglia" sopra l'elenco; la lista scorre internamente senza allargare il pannello. Drag & drop solo nell'editor, anteprima e player seguono l'ordine.
- **Commento**: testo semplice con Markdown minimale, mostrato come didascalia/note della slide.
- Validazione server-side: estensione, MIME derivato dall'estensione, magic bytes per immagini/audio, deny-list per tipi pericolosi, limiti di dimensione configurabili (vedi 5).

### 3.6 Player (visitatore e anteprima autore)
- Navigazione **solo manuale**: frecce da tastiera, pulsanti avanti/indietro, swipe su mobile.
- **Nessun avanzamento automatico**, nessuna durata per slide: l'audio non guida i tempi.
- Indicatore di **progressione sul set di slide**: barra di avanzamento e numero slide (`3 / 12`).
- L'audio della slide è avviabile dall'utente (play/pausa); al cambio slide si ferma.
- Vista **testo in sola lettura** del codice della slide corrente (selezionabile, con pulsante "Copia codice"), così il copia/incolla resta possibile.
- Mostra titolo, commento e immagine della slide.

### 3.7 Pubblicazione e accesso visitatore
- Un deck `published` è accessibile in play tramite URL pubblico `/play/<slug>`.
- La gallery su `/play/` elenca i deck `published` con cards (titolo, descrizione, autore con link al profilo pubblico, data di creazione e ultimo aggiornamento, link al player). I draft non sono elencati né raggiungibili.
- La gallery permette di **cercare** per titolo, autore (nome visualizzato o email) o data di creazione (`gg/mm/aaaa`, `aaaa-mm-gg`, `gg-mm-aaaa`, `gg/mm/aa`) e di **ordinare** per titolo, autore, data di creazione o ultimo aggiornamento (crescente/decrescente). Ricerca e ordinamento sono lato server via parametri GET (`q`, `sort`, `order`), con URL condivisibili e fallback ai default (`updated_at` decrescente) per valori non validi.
- Un deck `draft` restituisce 404 ai non autori.
- Gli asset di un deck pubblicato sono serviti ai visitatori; quelli di un deck in bozza solo all'autore.
- Il visitatore non può modificare nulla e non vede l'area autore.

---

## 4. Output

L'output è **il player HTML servito dal sito**, con:

1. **Animazione Magic Move nativa** nel browser.
2. **Testo del codice in sola lettura** sulla pagina (copia/incolla garantito).

Non è previsto alcun export video. L'export come file HTML autonomo scaricabile **non è nel perimetro iniziale** (vedi punto 8).

---

## 5. Requisiti non funzionali

- **Highlight coerente**: Shiki è l'unica fonte di stile per anteprima e player; CodeMirror 6 è usato solo per la modifica del testo. Il deck sceglie `github-dark` o `github-light` e lo stesso tema vale per editor, anteprima e player.
- **Linguaggi**: tutti quelli di Shiki, con **caricamento lazy** della grammatica del linguaggio usato, per non pesare sul caricamento iniziale.
- **Upload**: immagini png/jpg/jpeg/webp/gif fino a 5 MB (`MAX_IMAGE_BYTES`); audio mp3/wav/ogg/m4a fino a 10 MB (`MAX_AUDIO_BYTES`); altri tipi fino a 10 MB (`MAX_ATTACHMENT_BYTES`). Massimo `MAX_ATTACHMENTS_PER_SLIDE` allegati per slide (default 10, fallback al default se il valore non è valido). Validazione su estensione, MIME derivato e byte iniziali per immagini/audio; deny-list per HTML/SVG/JS/eseguibili; nomi file generati dal server (UUID), mai fidarsi del nome originale.
- **Sicurezza**: CSRF su tutte le POST, controllo di ownership su ogni risorsa, nessun path traversal, rendering del Markdown dei commenti con sanitizzazione (niente HTML grezzo non sicuro).
- **Accessibilità**: navigazione completa da tastiera, contrasto adeguato nei temi, `aria-live` sul numero slide. Nota: per decisione esplicita dell'umano l'anteprima anima sempre il delta anche con `prefers-reduced-motion` attivo.
- **Prestazioni**: slide con codice fino a ~300 righe devono animare in modo fluido.
- **Test**: pytest per backend (modelli, permessi, upload, pubblicazione); test end-to-end minimi con Playwright per il player.
- **Responsive**: player usabile su mobile; editor ottimizzato per desktop.

---

## 6. Stack

- **Backend**: Flask, Flask-SQLAlchemy, Flask-Migrate, Flask-Login, Flask-WTF (CSRF), SQLite.
- **Template**: Jinja2.
- **Frontend**: JS vanilla (ES modules) o htmx per le interazioni semplici; **niente framework SPA**.
- **Librerie JS**: CodeMirror 6, Shiki, `@shikijs/magic-move` (sotto moduli `/core` e `/renderer`), SortableJS (drag & drop), `marked` + `DOMPurify` per il commento Markdown.
- **Build JS**: **deciso con l'umano: nessun bundler e nessuna installazione di pacchetti JS nell'ambiente dev**. Le dipendenze frontend sono caricate come ES modules da CDN (**esm.sh**) con versioni pinnate in un import map. Il codice applicativo resta in `static/` come ES modules. La validazione del Magic Move prevista in M0 è rinviata a M3.
- **Test**: pytest, Playwright.

Struttura suggerita:

```
app/
  __init__.py        # app factory
  models.py
  auth/              # blueprint login
  studio/            # blueprint area autore
  play/              # blueprint area pubblica
  uploads.py         # validazione e salvataggio file
  templates/
  static/
migrations/
tests/
instance/            # db e uploads (fuori da git)
REQUISITI.md
```

---

## 7. Modalità di lavoro H3 per l'agent

**Principio:** le decisioni di prodotto e di design sono dell'umano; implementazione e proposte tecniche sono dell'agent; ogni tappa è rivista da entrambi.

### Regole
1. **Prima di ogni milestone**: l'agent riassume cosa farà, propone i **criteri di accettazione** e attende l'ok.
2. **Piccoli passi**: commit frequenti e atomici, con messaggi chiari.
3. **Test insieme al codice**: ogni funzionalità arriva con i suoi test; i test devono passare prima di dichiarare completata una milestone.
4. **Niente decisioni di prodotto in autonomia**: se emerge una scelta di UX, comportamento o ambito non coperta qui, l'agent **la sottopone con 2-3 opzioni e una raccomandazione**, poi attende.
5. **Niente espansioni di ambito**: nessuna funzione non richiesta (es. durate, autoplay, MP4, altre animazioni).
6. **Fine milestone**: demo eseguibile, elenco di cosa è stato fatto, cosa non è stato fatto, rischi e debito tecnico, e checklist di accettazione da far verificare all'umano.
7. **Trasparenza sui dubbi**: se una libreria non si comporta come atteso, l'agent lo dice subito con evidenze, non lo aggira in silenzio.
8. Questo documento va aggiornato quando cambiano le decisioni.

### Milestone

**M0, spike Magic Move (rischio maggiore) — rinviato**
- Pagina minimale con due snippet di codice e transizione animata tramite `@shikijs/magic-move`.
- Verificare: cambio di linguaggio tra slide, snippet lunghi, caricamento lazy dei linguaggi, dimensione del bundle, qualità del delta animato.
- Decisione sulla strategia JS già presa (nessun bundler, CDN con versioni pinnate); il controllo dell'animazione è spostato in M3, quando nasce l'anteprima.
- *Accettazione*: l'umano vede il risultato e conferma che la resa dell'animazione è soddisfacente.

**M1, fondamenta e autenticazione**
- App factory, modelli, migrazioni, login/logout, comando `create-author`, ownership.
- *Accettazione*: un autore accede e non può toccare i deck altrui (test).

**M2, CRUD deck/slide ed editor**
- Elenco deck, editor a tre zone, CodeMirror con selettore linguaggio, autosave, riordino, duplica slide.
- *Accettazione*: si costruisce un deck di 10 slide con linguaggi diversi senza perdere dati.

**M3, anteprima animata e allegati**
- Anteprima live della transizione nell'editor; titolo, commento Markdown, upload immagine e audio con player, selettore del tema.
- Layout: titolo/descrizione del deck nella nav (autosave); titolo slide e linguaggio nella toolbar sopra il codice; commento e controlli allegati sotto il codice; anteprima nella colonna destra con selettore tema.
- Animazione: al cambio slide si calcola il delta tra `precedente` e `corrente` con il diff dei token (`syncTokenKeys`): i token comuni si spostano, quelli aggiunti entrano evidenziati in verde, quelli rimossi escono in rosso. Dopo 1s di inattività parte un replay limitato a quella coppia solo se "Loop" è attivo (predefinito); con Loop disattivato l'animazione avviene una sola volta. La slide selezionata non cambia. L'animazione resta attiva anche con `prefers-reduced-motion`. L'altezza dell'anteprima viene prenotata prima dell'animazione con un clone nascosto a stessa larghezza/tipografia: in avanti si riserva l'altezza di destinazione, indietro si mantiene il massimo tra quella corrente e quella di destinazione e si riduce solo a fine animazione, evitando overflow in entrambi i sensi (stessa logica del player).
- Immagine sotto il codice animato in anteprima e nel futuro player, con pulsante per aprirla a dimensione originale in un overlay modale. L'audio della slide è nel pannello di anteprima, sotto l'immagine e sopra il selettore tema.
- Layout ridimensionabile: separatori trascinabili (anche da tastiera) tra slide/editor/anteprima e tra codice/commento.
- CodeMirror evidenzia il codice con lo stesso tema del deck; Tab inserisce 4 spazi (Shift-Tab li rimuove).
- Nella lista slide, indicatore 📎 se ci sono allegati e 💬 se c'è un commento.
- Duplica slide copia anche gli allegati; sostituzione e cancellazione rimuovono i file dal disco.
- *Accettazione*: allegati persistenti, validati, accessibili solo all'autore e rimossi correttamente (file inclusi); commento sanitizzato; tema coerente; delta animato e replay verificati anche con reduced-motion attivo; anteprima aggiornata durante la digitazione.

**M4, pubblicazione, gallery e player visitatore**
- Stato draft/published, URL `/play/<slug>`, player con Magic Move, vista testo in sola lettura con copia, barra di progressione e numero slide, audio.
- Gallery pubblica all'URL `/play/`: cards con titolo, descrizione, autore, date e link `/play/<slug>` dei soli deck `published`. Ricerca (titolo, autore, data di creazione) e ordinamento (titolo, autore, data di creazione, ultimo aggiornamento; crescente/decrescente) lato server con parametri GET. Niente thumbnail né impaginazione; i deck in bozza non compaiono.
- *Accettazione*: un visitatore anonimo guarda un deck pubblicato, copia il codice, non accede a bozze né all'area autore; dalla gallery vede solo i deck pubblicati, li cerca e li ordina e riesce ad aprirli.

**M5, rifinitura**
- Accessibilità, responsive, gestione errori, test end-to-end, README di avvio e deploy.
- *Accettazione*: checklist di sezione 5 soddisfatta.

**M6, backend allegati generici**
- Modello senza `kind` e con `position`; migrazione Alembic (downgrade non supportato in presenza di allegati generici); nuove variabili da `.env`; validazione estensione→mime con deny-list e magic bytes; upload/delete/reorder per ID; payload con `display`; header di download per i file non immagine/audio; documentazione e test.
- *Accettazione*: 10 allegati misti accettati e il successivo rifiutato con 400; riordino e rimozione compattano le posizioni; ownership invariato; file serviti con header corretti; `flask db upgrade` applicato su un DB con dati preesistenti; `pytest` verde.

**M7, UI allegati generici**
- Lista unificata degli allegati nell'editor con upload multiplo, contatore, drag & drop e rimozione; anteprima e player con immagini, audio e righe di download; accessibilità e responsive.
- *Accettazione*: si caricano, riordinano e rimuovono allegati misti; nel player pubblico i file non immagine/audio si scaricano; indicatore 📎 aggiornato.

**M8, formato ed export**
- ZIP `.codeslides.zip` con `manifest.json` (`format`, `schema_version`, `db_revision`, `exported_at`, `generator`, metadati deck con `status` informativo) e `assets/`; asset con `ref`, `path`, `original_name`, `mime`, `size_bytes`, `sha256`. Endpoint HTTP e CLI `flask export-deck`. Niente slug, owner, timestamp o ID DB usati nel file.
- *Accettazione*: archivio ispezionabile; contenuti e ordine preservati; versioni non supportate o `format` sconosciuto rifiutati con errore chiaro.

**M9, import e robustezza**
- `POST /studio/import` (pagina dedicata, scelta con l'umano) e CLI `flask import-deck`: nuovo deck dell'autore corrente in `draft`, slug e ID nuovi, posizioni preservate, limiti correnti applicati. Validazione di dimensioni, numero di file, percorsi sotto `assets/`, checksum, MIME e byte iniziali; staging su disco e transazione con rollback. Test di round-trip e di casi malevoli.
- *Accettazione*: export→import→export preserva i contenuti; nessun deck parziale in caso di errore; traversal, checksum errato e limiti superati rifiutati.

**M10, account e ruoli**
- `User` con `active`, `display_name`, `bio` e migrazione Alembic da `c7d1e9f2a3b4`. `is_active` per Flask-Login: la sospensione blocca login e sessioni correnti, ma i deck pubblicati restano visibili.
- Registrazione self-service `/auth/register` (email, password minima 8 caratteri, conferma) senza verifica email; primo admin da `flask create-admin` con `ADMIN_EMAIL`/`ADMIN_PASSWORD`, promozioni da UI o `flask set-role`.
- `/admin/`: ricerca utenti, sospensione, riattivazione, promozione/retrocessione, eliminazione con conferma; l'eliminazione rimuove deck, slide e file su disco. Salvaguardie su sé stesso e sull'ultimo admin.
- Profilo `/studio/profile` modificabile (nome visualizzato, bio, conteggio deck pubblicati) e profilo pubblico `/u/<id>` senza email.
- *Accettazione*: registrazione duplicata rifiutata; sospeso non accede e perde la sessione; admin gestisce gli altri account; non-admin riceve 403; profilo pubblico mostra solo account attivi.

**M12 (richiesta aperta, da non dimenticare), gestione deck degli utenti eliminati**
- L'admin deve poter **esportare e importare deck per conto di altri utenti** e/o **riassegnare i deck di un account eliminato** (anche a sé stesso), così si può rimuovere un utente senza cancellare i suoi contenuti.
- Rinvio esplicito dell'umano: non implementare in M10; documentare qui e riprendere in una feature branch dedicata. Per ora la conferma di eliminazione avvisa che i deck verranno cancellati e suggerisce di esportarli prima.

---

## 8. Decisioni

### Chiuse
| Tema | Decisione |
|---|---|
| Output | Player HTML con Magic Move nativo + testo del codice in sola lettura. Niente MP4. |
| Utenti | Autore con login; visitatore per il play dei contenuti pubblicati. |
| Animazione | Solo Magic Move per ora. |
| Audio | Solo upload e riproduzione. |
| Tempi | Nessuna durata per slide né autoplay; solo indicatore di progressione e numero slide. |
| Linguaggi | Slide multi-linguaggio; tutti quelli supportati da Shiki. |
| Build JS | Nessun bundler e nessuna installazione di pacchetti JS in dev: ES modules dell'app serviti da `static/`. |
| CDN | Moduli ESM caricati da **esm.sh** con versioni pinnate in un import map. La demo richiede rete. |
| Editor vs rendering | CodeMirror 6 solo per modificare il testo; Shiki per anteprima e player. Tema fisso `github-dark` in M2, selettore temi in M3. |
| Libreria animazione | `@shikijs/magic-move` (ex `shiki-magic-move`). |
| Spike M0 | Rinviato: la validazione del Magic Move si fa in M3 con l'anteprima. |
| Layout M3 | Nav con metadati deck editabili; toolbar slide sopra il codice; commento e allegati sotto; anteprima e tema a destra. |
| Layout editor M7 (decisione umana) | Commento sotto il codice, separato da uno splitter verticale (ridimensiona l'altezza). Allegati a destra del commento, separati da uno splitter orizzontale (ridimensiona la larghezza). Sotto 1000px di viewport gli allegati passano sotto il commento e gli splitter orizzontali spariscono. Quattro splitter in tutto: slide, commento, allegati, anteprima; tutti trascinabili e azionabili con le frecce. |
| CSS M7 (decisione umana) | Bootstrap **5.3.3** stabile via CDN jsDelivr; template riscritti con classi Bootstrap e CSS custom ridotto al minimo (splitter, variabili di larghezza/altezza, monospazio, colori dei temi e degli allegati). Niente Bootstrap 6 alpha e nessun file vendor locale. |
| Layout verticale e scroll (decisione umana) | Su desktop il `body.editor-page` è un flex column alto `100vh`: main, riga e pannelli riempiono sempre lo spazio anche con poco contenuto. Ogni colonna ha la propria scrollbar (lista slide, CodeMirror, commento/anteprima/allegati); nessuno scroll di pagina. Sotto 1000px i pannelli si impilano, si applica `overflow: visible` e torna un'unica scrollbar di pagina. Il codice può crescere senza spingere via `details-row`. |
| Tema UI (decisione umana) | Selettore nel modal "Impostazioni interfaccia" aperto dall'icona ingranaggio della navbar, con Bootstrap chiaro e Bootswatch **5.3.3** Slate (predefinito) e Solar, entrambi da CDN jsDelivr con SRI. Darkly è stato rimosso perché i suoi colori rendevano illeggibili alcuni testi sui badge. La scelta è salvata in `localStorage` (`code-slides-ui-theme`) ed è indipendente da `Deck.theme`, che resta il tema del codice e dell'anteprima. Slide e allegati usano lo stesso stile a card con bottoni Bootstrap. |
| Flusso import M9 (decisione umana) | Pagina dedicata `/studio/import` con pulsante in `studio/`: upload ZIP, validazione lato server, anteprima e conferma esplicita. Niente AJAX come base del flusso. L'anteprima viene mantenuta in una cartella temporanea sul server (token opaco in sessione), non nei cookie, così archivi grandi non gonfiano la sessione. |
| Navbar mobile (decisione umana) | Hamburger mantenuto e spostato a destra; brand Code Slides sempre fuori dal menu collassato, visibile a sinistra. Da desktop (`lg`+) ingranaggio impostazioni solo icona e utente icona + email + dropdown. Sotto `lg`, dentro il menu: ingranaggio esteso con testo "Impostazioni UI" e utente esteso con email (troncata con ellissi se troppo lunga); "Accedi" usa lo stesso stile bottone di "Registrati". |
| Preferenze lettura player (decisione umana) | Impostazioni UI raggruppate in un modal Bootstrap aperto dall'icona `bi bi-gear-fill` nella navbar; resta aperto fino a click sul backdrop o sulla X (Esc chiusura standard Bootstrap). Il modal mostra sempre il tema; nel player mostra anche dimensione testo (Fase 1: scala relativa unica per codice e commento, `<select>` 80%–200%) e larghezza (Fase 2: preset Standard/Larga/Piena, visibile solo da desktop). Preferenze salvate in `localStorage` (`code-slides-player-prefs`) e applicate prima del primo paint; il tema UI resta indipendente. Fase 3 (contrasto/colori) e Fase 4 (font family da `static/fonts/`) da analizzare prima di implementare. |
| Temi M3 | Solo `github-dark` e `github-light`, salvati su `Deck.theme` e applicati anche a CodeMirror. |
| Commento | `marked` + `DOMPurify` da esm.sh; HTML sanitizzato senza attributi né link. |
| Anteprima | `@shikijs/magic-move` serve i soli sotto moduli `/core` e `/renderer`; highlighter singleton con grammatiche lazy. |
| Replay anteprima | **Cambio decisione su richiesta dell'umano**: il replay dopo 1s di inattività parte solo se Loop è attivo (predefinito); con Loop disattivato l'animazione avviene una sola volta al cambio slide/modifica. **Solo editor**: il player M4 resta senza autoplay. |
| Gallery M4 | `/play/` mostra solo i deck `published` come cards con titolo, descrizione, autore, date e link `/play/<slug>`; nessuna thumbnail né paginazione. **Aggiornata su richiesta dell'umano**: ricerca e ordinamento (vedi riga seguente). |
| Ricerca e ordinamento gallery (decisione umana) | Form GET su `/play/` con `q`, `sort` (`title`, `owner`, `created_at`, `updated_at`) e `order` (`asc`/`desc`); nessuna route POST né modifica dei metodi della route esistente. Ricerca testuale case-insensitive su titolo, `display_name`/email dell'autore e, se `q` è una data valida, sull'intera giornata di `created_at`. Default `updated_at` decrescente; direzione predefinita crescente per titolo e autore. Valori non validi ricadono sui default. |
| Pubblicazione | POST `/studio/decks/<id>/status` con `status` ammesso `draft`/`published`, CSRF e ownership; lo slug non cambia mai. |
| Bozze in anteggio | L'autore può aprire le proprie bozze su `/play/<slug>` e `/play/assets/<id>`; per tutti gli altri sono 404. Stessa regola nelle due route. |
| Player M4 | Navigazione manuale (pulsanti, frecce, swipe), copia del codice con fallback, progressione e numero slide. Nessun replay né autoplay: l'animazione avviene solo al cambio slide. L'altezza del contenitore del codice viene prenotata prima dell'animazione (con un clone nascosto a stessa larghezza/tipografia) perché Magic Move posiziona i token in assoluto: in avanti si riserva l'altezza di destinazione, indietro si mantiene il massimo tra alta corrente e di destinazione e si riduce solo a fine animazione, evitando overflow in entrambi i sensi. |
| Import map | Parziale condivisa `_importmap.html`, inclusa sia dall'editor sia dal player con le stesse versioni pinnate. |
| Delta animato | Diff dei token con `syncTokenKeys`: move sui comuni, enter verdi, leave rossi. Durata 600ms. |
| Reduced motion | **Cambio decisione su richiesta dell'umano**: non più rispettato nell'anteprima, l'animazione è sempre attiva. |
| Commento renderizzato | Sotto il codice animato nel pannello di anteprima; la textarea resta sotto il codice in editor. |
| Stato salvataggio | Unico indicatore `deck-save-status` nella nav; rimosso il duplicato nella toolbar slide. |
| Immagine | Sotto il codice animato, sia in anteprima sia nel player. |
| Allegati | Nessun `kind`: upload sempre additivo, rimozione per ID con compattazione delle posizioni, duplica slide copia tutti gli allegati con nuovi UUID. |
| Limiti allegati | `MAX_ATTACHMENTS_PER_SLIDE=10` con fallback al default per valori non validi; `MAX_ATTACHMENT_BYTES` per i tipi non immagine/audio |
| Validazione file | MIME derivato dall'estensione; magic bytes per immagini/audio; deny-list per HTML/SVG/JS/eseguibili; MIME dichiarato dal client non usato per i file generici |
| Download | I file non immagine/audio sono serviti con `Content-Disposition: attachment` e `X-Content-Type-Options: nosniff`, anche nel player pubblico |
| Ordinamento allegati | `position` 1-based compatta; drag & drop solo nella lista editor con `PATCH /studio/slides/<id>/assets/reorder`; anteprima e player in sola lettura |
| Migrazione allegati | `upgrade` supportato; `downgrade` rifiutato con messaggio esplicito se esistono allegati non immagine/audio o più file dello stesso tipo su una slide |
| Export/import | ZIP con `manifest.json` versionato (`schema_version`) e `db_revision` della migrazione; import crea sempre un deck nuovo in `draft`; limiti superati → rifiuto esplicito |
| Formato M8 (decisione umana) | `format: code-slides`, `schema_version: 1`, head Alembic come `db_revision`, `exported_at` ISO-8601 UTC e `generator`. Il deck ha titolo/descrizione/tema e `status` solo informativo; slide con `position` 1-based, allegati con `ref` progressivo (`a1`, `a2`, …), `path` sotto `assets/`, `original_name`, `mime`, `size_bytes` e `sha256` dei byte reali. Niente slug, owner, ID DB o timestamp interni. `validate_manifest()` rifiuta formato/versione sconosciuti e percorsi traversal con messaggi espliciti; export via `GET /studio/decks/<id>/export` e `flask export-deck`. |
| Cleanup file | Cancellazione sincrona su delete/sostituzione + comando `flask cleanup-assets` per gli orfani pregressi; nessuno sweep automatico all'avvio. |
| Ridimensionamento | Separatori trascinabili tra i tre pannelli e tra codice/commento; dimensioni salvate solo nella sessione, non persistenti. |
| Editor codice | Evidenziazione CodeMirror con i legacy mode da esm.sh (`mode/<nome>`) e tema del deck; Tab = 4 spazi, Shift-Tab li rimuove. |
| Anteprima tecnica | Il nodo dell'anteprima porta la classe `shiki-magic-move-container` (posizionamento e transizioni CSS); il replay usa la coda sequenziale per evitare sovrapposizioni. L'altezza del contenitore viene prenotata con un clone nascosto (`.preview-code-measure`) e ripristinata a fine animazione. |
| Immagine ingrandita | Pulsante "Ingrandisci immagine" → `<dialog>` modale con la stessa immagine; chiusura con pulsante, backdrop o Esc. |
| Indicatori slide | 📎 per allegati, 💬 per commento nella lista delle slide. |
| Credenziali (decisione umana M10) | `ADMIN_EMAIL` e `ADMIN_PASSWORD` in `.env` (gitignorato), caricati con `python-dotenv` e usati da `flask create-admin`; sostituiscono `AUTHOR_EMAIL`/`AUTHOR_PASSWORD`. Nessuna password come argomento CLI. |
| Registrazione e ruoli (decisione umana M10) | Self-service senza verifica email, ruolo `author`; admin creato da CLI e promozioni da UI/`flask set-role`. Sospensione reversibile con blocco immediato delle sessioni; deck pubblicati non vengono nascosti. |
| Eliminazione utente (decisione umana M10) | Conferma esplicita con conteggio deck; per ora i deck vengono cancellati insieme all'account. Export/import lato admin e riassegnazione dei deck sono rinviati e tracciati come M12. |

### Assunzioni dell'agent (da confermare o correggere nelle milestone successive)
1. **Il visitatore è anonimo** e accede tramite link pubblico, senza account. Se serve un login anche per i visitatori, va definito prima di M4.
2. ~~Gli autori si creano da CLI~~ — **superata in M10**: ora c'è registrazione pubblica; solo il primo admin nasce da CLI (`flask create-admin`).
3. **Allegati illimitati per tipo**, con un massimo configurabile per slide (M6: `MAX_ATTACHMENTS_PER_SLIDE`).
4. **Nessun export HTML autonomo scaricabile**; l'export previsto è il deck in ZIP con manifest versionato (M8-M9).
5. **Un solo tema Shiki per deck**, scelto dall'autore da un elenco ristretto.

### Ancora aperte
- ~~Strategia di deploy~~ — **chiusa**: l'umano ha aggiunto Dockerfile e compose.
- M12: export/import di deck da parte dell'admin e riassegnazione dei deck di utenti eliminati (vedi milestone qui sopra).
- Preferenze di lettura del player: Fase 3 (contrasto/temi colori) e Fase 4 (font family da `static/fonts/`) da analizzare prima di implementare.
