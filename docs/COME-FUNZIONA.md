# Come funziona Sottovoce

Una guida completa all'app: cosa vede chi la usa, cosa succede dentro quando si trascrive e si
traduce, dove finiscono i file e come è organizzato il codice. Per installarla c'è il
[README](../README.it.md).

**Indice**

1. [In breve](#1-in-breve)
2. [Il percorso di un video](#2-il-percorso-di-un-video)
3. [Dentro la trascrizione](#3-dentro-la-trascrizione)
4. [Chi parla](#4-chi-parla)
5. [Come si formano i sottotitoli](#5-come-si-formano-i-sottotitoli)
6. [La traduzione](#6-la-traduzione)
7. [L'editor](#7-leditor)
8. [L'esportazione](#8-lesportazione)
9. [Il progetto, i salvataggi e l'annullamento](#9-il-progetto-i-salvataggi-e-lannullamento)
10. [Più progetti, più copie dell'app e la memoria](#10-più-progetti-più-copie-dellapp-e-la-memoria)
11. [I modelli e dove stanno le cose](#11-i-modelli-e-dove-stanno-le-cose)
12. [Il codice](#12-il-codice)
13. [Test, CI e build](#13-test-ci-e-build)
14. [Limiti noti](#14-limiti-noti)

---

## 1. In breve

Sottovoce prende un video o un audio e produce **sottotitoli italiani**:

- se si parla italiano, li **trascrive** con Whisper;
- se si parla inglese, spagnolo, francese o tedesco, prima trascrive nella lingua del video e poi
  **traduce** in italiano con Gemma 4;
- i sottotitoli escono già impaginati per la lettura (**film** o **reel**), si rivedono
  nell'**editor** e si esportano come file (`.srt`, `.vtt`, `.txt`, `.ass`, progetto `.v2srt`)
  o come **video MP4 con i sottotitoli impressi**.

Tutto gira sul computer: niente cloud, niente account. Internet serve solo la prima volta, per
scaricare i modelli.

```mermaid
flowchart LR
    A[Video o audio] --> B[Trascrizione<br/>Whisper]
    B --> C{Lingua del video<br/>= italiano?}
    C -- sì --> E[Sottotitoli]
    C -- no --> D[Traduzione<br/>Gemma 4]
    D --> E
    E --> F[Editor]
    F --> G[SRT · VTT · TXT · ASS · .v2srt]
    F --> H[MP4 con sottotitoli]
```

---

## 2. Il percorso di un video

L'app ha una finestra con **progetti in schede** (come un browser). Ogni progetto ha tre tab:
**Trascrizione**, **Editor**, **Esportazione**.

### Home

È la tab Trascrizione prima di cominciare. A sinistra la **zona di rilascio** (si trascina il
file o si clicca) e i **recenti**; a destra le **impostazioni**:

| Impostazione | Cosa decide |
|---|---|
| **Lingua del video** | Automatica, Italiano, Inglese, Spagnolo, Francese, Tedesco |
| **Lingua dei sottotitoli** | Italiano (traduce se serve) o "Come il video" (solo trascrizione) |
| **Formato** | FILM o REEL; con REEL compare l'interruttore **Dinamico** |
| **Persone che parlano** | Una sola, oppure "Riconosci da sola" / un numero preciso di voci |
| **Modello** | quale Whisper usare; il consigliato per questo computer è segnato |
| **Altre impostazioni** | glossario, prompt, filtro voce (VAD), limiti di leggibilità |

Il pulsante **Avvia** stima anche quanto ci vorrà, in base alla velocità misurata sulle
trascrizioni precedenti.

Le impostazioni si possono salvare e condividere come **profilo** `.vsrtconfig`
(*File → Importa / Esporta configurazione*).

### Avanzamento

Mostra le fasi (pre-elaborazione audio, caricamento del modello, trascrizione, segmentazione,
ottimizzazione dei tempi e, se serve, traduzione), la percentuale, il tempo trascorso e quello
che manca. Nel log compare ogni frase appena trascritta o tradotta. **Interrompi** chiede
conferma: una trascrizione interrotta si perde, una traduzione interrotta apre il progetto
trascritto e tiene le righe già tradotte per la volta dopo.

### Risultato

Un riepilogo (quanti sottotitoli, statistiche) e un'anteprima in sola lettura. Se la traduzione
non è stata fatta o non è riuscita, il motivo è scritto qui sopra l'anteprima. Da qui si va
all'**Editor** o all'**Esportazione**.

### Editor e Esportazione

Vedi le sezioni [7](#7-leditor) e [8](#8-lesportazione).

---

## 3. Dentro la trascrizione

Il lavoro pesante sta in `app/engine.py` e gira in un thread a parte
(`core/transcription_worker.py`), così l'interfaccia resta reattiva.

```mermaid
flowchart TD
    A[File] --> B[FFmpeg: audio mono 16 kHz]
    B --> C[Riduzione rumore<br/>highpass · afftdn · loudnorm]
    C --> D[Silero VAD: dove c'è voce]
    D --> E[Rilevamento della lingua<br/>sul parlato, in più punti]
    E --> F[faster-whisper<br/>beam search, prompt, glossario]
    F --> G[Parole con inizio, fine, probabilità]
    G --> H[Recupero del parlato saltato]
    H --> I[Chi parla<br/>facoltativo]
    I --> J[Impaginazione in sottotitoli]
```

**Passo per passo**

1. **Audio.** FFmpeg estrae l'audio a 16 kHz. Con la riduzione del rumore attiva toglie i bassi
   (`highpass` 80 Hz), il fruscio (`afftdn`) e livella il volume (`loudnorm`). Se la
   pre-elaborazione fallisce si usa l'audio originale.
2. **Filtro voce (VAD).** Silero VAD segna i tratti con voce; Whisper non riceve i silenzi e la
   musica, e così inventa meno frasi. Nei film con musica, folla o sussurri il VAD perde però
   battute vere: lì conviene spegnerlo (Altre impostazioni). Misurato su Dune 2, battute
   inglesi sbagliate dal 33 % al 14 %; sui video parlati e rumorosi è invece meglio acceso.
3. **Lingua.** In "Automatica" la lingua si riconosce ascoltando il parlato trovato dal VAD in
   più punti del video, non l'inizio del file (sigle e musica ingannavano Whisper). Se due punti
   sicuri danno lingue diverse, il video è in più lingue e Whisper lavora in modalità
   multilingue.
4. **Whisper.** faster-whisper (CTranslate2) decodifica con beam search (5), temperature di
   ripiego e un **prompt iniziale** scritto come un esempio di trascrizione ben fatta: Whisper
   non segue istruzioni, imita lo stile del testo che lo precede. Il **glossario** aggiunge nomi,
   marchi e termini inglesi da scrivere così come sono; arriva a Whisper come una breve frase
   nella lingua del video, perché una frase in un'altra lingua finiva copiata nei sottotitoli.
   Misurato su clip italiane e inglesi, il glossario non aggiunge errori: in italiano le parole
   sbagliate restano le stesse, in inglese scendono dal 20,0 % al 16,9 %.
   Un glossario lungo però **rallenta**: si ripassa a Whisper a ogni finestra di 30 secondi, e con
   tanti nomi che non c'entrano col video Whisper scarta il risultato e ritenta (75 s di clip:
   73 s senza glossario, 85 con 10 termini, 240–280 con 20). Oltre 15 termini la Home lo dice.
   Ogni parola esce con inizio, fine e probabilità.

   **Cerca nomi**, accanto al glossario, propone i nomi di un film o di una serie. Il titolo
   viene dal nome del file, ripulito da anno, risoluzione e tag (`Dune.Part.Two.2024.1080p` →
   "Dune Part Two"; vuoto per i nomi delle fotocamere come `VID_20240501_1234`). Si cerca solo
   quando premi Cerca, dopo aver visto il titolo, sulla Wikipedia della lingua del video
   (italiano se è automatica). Dalla trama e dal cast l'app tiene le parole con la maiuscola fuori da inizio
   frase che il dizionario della lingua non conosce, unisce quelle vicine ("Paul Atreides")
   ma stacca i termini del mondo del film dai titoli e dai nomi ("Sith Lord Count Dooku" →
   "Sith", "Dooku"), lascia fuori l'introduzione (regista e attori) e gli attori del cast
   ("interpretato da", "as") e ordina per frequenza: nessun modello, quindi è istantanea. I nomi arrivano come caselle da spuntare e si aggiungono in fondo al glossario,
   senza toccare quello che c'è già scritto. Valgono per quel video: scegliendone un altro, o
   cercando un altro titolo, si tolgono da soli; quelli scritti a mano restano. È l'unica funzione che va in rete, e manda solo il
   titolo, con i certificati HTTPS del sistema: senza internet il pulsante è grigio, e un
   errore di rete diventa un messaggio nella finestra.
5. **Parlato saltato.** Se il VAD dice "qui c'è voce" ma Whisper non ha scritto nulla, quel
   tratto viene ritrascritto da solo; le parole "stirate" su molti secondi vengono sostituite.
   Spesso quel tratto è musica, e Whisper ci inventa saluti da video in rete ("Thanks for
   watching", "Sottotitoli a cura di…"): una frase così, con parole incerte, viene tolta.
   Lo stesso vale per tutta la trascrizione, insieme al testo ripetuto per secondi ("I'm a
   tech nerd." ×14): col VAD spento è quello che Whisper scrive sulla musica.
6. **Parole incerte.** Le parole con probabilità sotto 0,5 restano segnate e l'editor le
   evidenzia.

L'avanzamento di Whisper arriva a blocchi di 30 secondi: per non lasciare la barra ferma,
l'app la fa salire con la velocità attesa (misurata sulle trascrizioni precedenti e salvata
per ogni modello), senza mai superare il 90 % né tornare indietro.

---

## 4. Chi parla

Facoltativo, in `core/diarization.py`, con **sherpa-onnx** e due modelli piccoli (segmentazione
pyannote 3.0 e impronta della voce 3D-Speaker, circa 40 MB in tutto).

- Si analizza l'audio **originale** (non quello ripulito per Whisper) e si trovano i turni di
  ciascuna voce.
- Ogni parola prende la voce del turno con cui si sovrappone di più.
- L'impaginazione va a capo a ogni cambio di voce.
- Nei film due battute brevi e complete diventano un **dialogo** su due righe (`- …` / `- …`,
  come nella guida Netflix); nei reel mai.
- Nell'editor si dà un nome a ogni voce ("Persona 1" → "Luca"); i nomi restano nel `.v2srt`.

Costa circa 10 secondi in più per ogni minuto di audio. Senza sherpa-onnx o senza i modelli
l'app trascrive lo stesso e la Home dice perché la funzione non è disponibile.

---

## 5. Come si formano i sottotitoli

`core/subtitle_layout.py` trasforma le parole con i tempi in sottotitoli, seguendo regole di
leggibilità professionali.

| Formato | Righe | Caratteri per riga | Durata massima | Note |
|---|---|---|---|---|
| **Film** | 2 | 42 | 7 s | punteggiatura completa |
| **Reel** | 1 | 32 | 4 s | niente punto o virgola in fondo |
| **Dinamico** | 1 | 24 | 2,5 s | al massimo 3 parole |

Regole comuni:

- **velocità di lettura**: l'obiettivo è 17 caratteri al secondo, oltre 20 l'editor segna errore;
- **durata minima** 0,83 s;
- l'a capo non lascia mai un articolo o una preposizione in fondo alla riga;
- i tagli cadono dove la frase respira (punteggiatura, pause), non a metà di un gruppo di parole.

Ogni sottotitolo conserva le **parole con i tempi** di Whisper: servono per la parola evidenziata
nei reel e per dividere un sottotitolo nel punto giusto. Quando il testo cambia, le parole si
riallineano al testo nuovo (`core/word_timing.py`).

---

## 6. La traduzione

Codice in `core/translation*.py`, `core/translator.py`, `core/translate_project.py`.

### Il modello

**Gemma 4** di Google (licenza Apache 2.0) in formato GGUF, eseguito in locale con
**llama.cpp** (pacchetto `llama-cpp-python`; su Mac Apple Silicon usa la GPU con Metal). Il
modello si sceglie in base alla memoria del computer:

| Memoria | Modello | Peso |
|---|---|---|
| sotto i 16 GB | Gemma 4 E4B Q4_0 | 4,6 GB |
| da 16 GB | Gemma 4 E4B Q8_0 | 8 GB |
| da 24 GB | Gemma 4 26B-A4B Q4_0 | 14,6 GB |

Si scarica una volta da Hugging Face, dopo una domanda all'avvio (versione fissata e controllo
SHA-256). Si può anche indicare a mano un `.gguf` già sul disco.

### Il flusso

```mermaid
sequenceDiagram
    participant U as Utente
    participant P as Progetto
    participant W as Whisper
    participant G as Gemma 4
    U->>P: Avvia (video inglese, sottotitoli in italiano)
    P->>W: trascrizione
    W-->>P: sottotitoli in inglese + lingua rilevata
    P->>P: autosave subito
    P->>W: libera la memoria
    P->>G: traduzione (quando è il suo turno)
    G-->>P: righe italiane, a blocchi
    P-->>U: Risultato tradotto
```

1. Si trascrive nella lingua del video. Se la lingua dei sottotitoli è diversa, la traduzione
   parte da sola; il progetto trascritto viene salvato subito nell'autosave.
2. Whisper esce dalla memoria prima che entri Gemma: su 8 GB non ci stanno tutti e due.
3. Le righe si mandano al modello **a blocchi di 25**, con un prompt che chiede una traduzione
   naturale e la lunghezza giusta per ogni riga.
4. **Film**: sottotitolo per sottotitolo, tempi invariati. Una frase spezzata su più
   sottotitoli si traduce intera ("Io e Vincent / saremmo stati soddisfatti", non "avremmo
   bastato") e torna negli stessi sottotitoli, coi loro tempi, tagliata mai dopo un articolo
   o una preposizione.
   **Reel e Dinamico**: la frase intera si traduce e si ridivide dentro il suo intervallo di
   tempo, con la punteggiatura leggera.
5. Le righe tradotte che superano il limite di lettura, anche di poco, si rimandano al
   modello per **accorciarle**.
6. Ogni sottotitolo tradotto tiene l'**originale** (`source_text`): l'editor lo mostra con
   "Mostra originale", e l'esportazione può dare l'originale o le due lingue insieme.

### Interruzioni, crash e cache

- Ogni blocco tradotto va subito in una **cache** (`translations/` nella cartella cache, 30
  giorni). Dopo un annullamento o un crash, rilanciando la traduzione le righe già fatte non
  tornano al modello.
- La chiave della cache comprende lingua d'origine, glossario e versione del prompt: cambiando
  uno di questi si ritraduce.
- **Interrompi** ferma anche la risposta a metà; il blocco interrotto non va in cache.
- Le righe vuote o i rifiuti del modello ("I can't translate…") non vanno in cache: si
  richiedono una volta, poi resta l'originale.

### Dall'editor

Un SRT importato o un progetto non tradotto si traduce dal menu **Modifica → Traduci in
italiano…**: si sceglie la lingua dell'originale, e alla fine i sottotitoli tradotti entrano con
un solo passo di annullamento.

### Velocità

Su un Mac M1 con 8 GB servono **2–4 secondi per sottotitolo**. Quasi tutto il tempo va nel
generare il testo. Il modello (~5 GB) viene letto dal file attraverso la memoria del sistema:
se altre app pesanti sono aperte, macOS lo butta fuori e lo rilegge dal disco a ogni parola,
e si passa da 2,2 a 3,7 secondi. La flash attention di llama.cpp è accesa: circa il 12 % più
veloce, a testo identico. L'app impara la velocità vera e la usa per le stime.

---

## 7. L'editor

```
┌───────────────────────────────┬──────────────────────────────┐
│  Monitor video                │  Inspector                   │
│  (sottotitoli sopra)          │  testo · avvisi · originale  │
├───────────────────────────────┤  tempi · chi parla           │
│  Forma d'onda + corsia dei    │                              │
│  sottotitoli                  │                              │
├───────────────────────────────┴──────────────────────────────┤
│  Filtri: Tutti · Lettura · Ortografia · Da riascoltare  ‹ ›  │
│  Tabella: # · inizio · fine · durata · testo · (originale)   │
└──────────────────────────────────────────────────────────────┘
```

- **Tabella** (`ui/subtitle_timeline.py`): modifica diretta di testo e tempi. Se una colonna
  allargata non ci sta, la tabella scorre di lato con la rotella o due dita.
- **Avvisi, in tre tipi** (`SubtitleTableModel.row_review`): *lettura* (vuoto, tempi errati,
  sovrapposto, troppo veloce in rosso; troppo breve e veloce, cioè oltre l'obiettivo di 17
  caratteri al secondo ma sotto il massimo, in giallo), *ortografia* (giallo) e *da
  riascoltare*, le parole incerte di Whisper (grigio). Nella cella del testo c'è un pallino
  per tipo, sempre allo stesso posto; il tooltip della riga li elenca tutti.
- **Filtri** sopra la tabella (`ui/issue_filter_bar.py`): quante righe ha ogni tipo; un clic
  mostra solo quelle (un secondo clic torna a Tutti), **‹ ›** vanno al problema precedente o
  successivo. La riga appena corretta resta visibile finché non si passa a un'altra; corretto
  l'ultimo problema del tipo scelto si torna a Tutti. Con un filtro attivo eliminare una riga,
  Maiusc+←/→ e la riproduzione restano fra le righe filtrate.
- **Inspector**: in alto il testo, sotto gli avvisi con il rimedio in numeri ("Allunga di
  0,30 s o togli 6 caratteri"), le parole da correggere come pulsanti (clic = suggerimenti e
  "Aggiungi al dizionario") e **Riascolta** per le parole incerte. Poi l'originale, se il
  sottotitolo è tradotto ("Originale · inglese", si può selezionare e copiare), i tempi al
  millisecondo e chi parla. Non tocca mai i dati da solo: manda una richiesta e l'editor crea
  il comando annullabile.
- **Forma d'onda**: clic per spostarsi, trascinare per lo scrub, rotella o due dita per
  scorrere, ⌘ + rotella o pizzico per lo zoom.
- **Corsia dei sottotitoli**, come in un programma di montaggio: trascinare un bordo cambia
  inizio o fine, trascinare il blocco lo sposta (con aggancio al playhead e ai vicini),
  lasciarlo su un altro scambia i testi, lasciarlo in una pausa lo sposta lì; disegnare nella
  corsia vuota crea un sottotitolo nuovo. **I** e **O** mettono inizio e fine al playhead.
- **Revisione**: le parole incerte di Whisper sono evidenziate finché la riga non si modifica;
  il controllo ortografico italiano sottolinea i refusi, con suggerimenti e "Aggiungi al
  dizionario". Le parole del glossario della Home contano come giuste; una parola quasi uguale
  a un termine ("Uzul" con "Usul" nel glossario) è sottolineata anche se l'ha scritta Whisper,
  e il clic destro propone per primo il termine.
- **Velocità**: il menu sotto il video va da 0,25× a 4×, e i pulsanti **−** e **+** accanto
  scendono o salgono di un passo. In riproduzione anche **J** e **L** rallentano e accelerano;
  **K** mette in pausa e torna a 1×.
- **Timeline grande** (⌘⇧E): monitor sopra e forma d'onda a tutta larghezza.
- **Schermo intero** del video con i sottotitoli: doppio clic sul monitor.
- Tutto si fa anche da tastiera; le scorciatoie principali sono nel README. Entrando
  nell'editor il focus va alla tabella, così **Spazio** fa partire il video invece di premere
  il primo pulsante della finestra (prima metteva il video a schermo intero). Spazio su un
  pulsante lo preme e in un campo di testo scrive uno spazio, come ci si aspetta.

---

## 8. L'esportazione

Codice in `core/export_formats.py` (una sola tabella dei formati), `ui/export_tab.py`,
`core/burn_in.py`, `core/subtitle_render.py`.

### File di sottotitoli

| Formato | Per cosa |
|---|---|
| **SRT** | lo standard universale (⌘S) |
| **VTT** | video sul web |
| **TXT** | solo il testo, senza tempi |
| **ASS** | stili avanzati |
| **.v2srt** | il progetto completo, da riaprire (⌘⇧S) |

Di un progetto tradotto, la riga **Lingua** della tab Esportazione sceglie **Italiano**,
**Originale** o **Italiano e originale** (italiano sopra, originale sotto). Il `.v2srt` salva
sempre tutto, qualunque lingua sia scelta.

Le scorciatoie **YouTube Studio**, **Vimeo** e **Premiere / DaVinci** copiano o salvano l'SRT
pronto per quei programmi.

### Taglio: esportare solo un pezzo

Sulla barra di posizione sotto il video ci sono due **maniglie** (la presa larga verso
l'interno), una per lato. Di partenza stanno ai due estremi, quindi si esporta tutto il video.
Trascinandole si sceglie il pezzo da tenere: fuori dal pezzo la barra è scura, e mentre si
trascina il video va al punto della maniglia. Nella tab Esportazione la riga **Taglio**
mostra inizio, fine e durata; i tempi si possono scrivere per correggerli al millisecondo, e
**Tutto il video** toglie il taglio.

Il taglio vale per tutte le esportazioni: file di sottotitoli, video, "Pubblica direttamente"
e la finestra Esporta (⌘S). I sottotitoli fuori dal pezzo spariscono, quelli a cavallo dei
bordi vengono accorciati, e i tempi ripartono da 0. Il progetto `.v2srt` invece salva sempre
tutto, insieme al taglio, che si ritrova riaprendolo e si annulla con ⌘Z. Codice in
`core/export_range.py`.

### Video con i sottotitoli impressi

```mermaid
flowchart LR
    A[Sottotitoli] --> B[Qt disegna ogni sottotitolo<br/>in un PNG trasparente]
    B --> C[FFmpeg sovrappone i PNG<br/>al video nei loro tempi]
    C --> D[MP4]
```

- Il disegno è lo stesso dell'anteprima dell'editor: quello che si vede è quello che esce.
- **Stili**: Classico (riquadro scuro), Grande, Contorno, **Parola evidenziata** (per i reel:
  un'immagine per parola, la parola detta in quel momento si accende). Un reel parte con la
  parola evidenziata, un film con il classico; lo stile si salva nel progetto.
- Nei video verticali i sottotitoli stanno sopra i pulsanti dei social.
- La grandezza del testo è in proporzione al lato corto del video, senza un minimo in pixel:
  in un video a 144p il sottotitolo occupa la stessa parte dell'immagine che in Full HD.
- **Codifica**: sul Mac l'encoder hardware (VideoToolbox) al bitrate della sorgente; se non va
  si prova libx264, poi gli altri. Un video **HDR** dell'iPhone resta HDR (HEVC a 10 bit, colori
  della sorgente copiati). L'audio si copia senza ricodificarlo quando possibile.
- Si fa così, e non con i filtri `subtitles` o `drawtext` di FFmpeg, perché l'FFmpeg di
  Homebrew non li ha.

### Esportare non è salvare

Solo il `.v2srt` salva il progetto. Un SRT esportato perde voci, stile e testo originale: per
questo, dopo un'esportazione, chiudendo l'app chiede ancora se salvare il progetto.

---

## 9. Il progetto, i salvataggi e l'annullamento

### Cosa c'è in un progetto

Un **sottotitolo** (`core/subtitle_model.py`, classe `Subtitle`) contiene:

| Campo | Cosa |
|---|---|
| `start`, `end`, `text` | tempi in secondi e testo |
| `words` | parole con i tempi di Whisper |
| `asr_text`, `uncertain` | testo scritto da Whisper e parole incerte |
| `speakers` | chi parla (una voce, o due per un dialogo) |
| `source_text`, `source_words` | l'originale, se il sottotitolo è tradotto |

Il **progetto** (`SubtitleProject`) aggiunge il percorso del video, i nomi delle voci, lo stile
dei sottotitoli, il formato, le lingue e il modello di traduzione usato.

### Il file `.v2srt`

È un JSON con tutti questi campi (`core/v2srt_io.py`). I campi nuovi sono facoltativi, quindi i
progetti vecchi si aprono sempre.

### Autosave

Ogni 2 minuti, e subito dopo una trascrizione o una traduzione, il progetto si salva in
`autosave_<processo>_<scheda>.v2srt` nella cartella cache. Dopo un crash, al riavvio l'app
propone di recuperarlo. Ogni copia dell'app ha i suoi file, così due copie aperte non si
pestano i piedi.

### Annullamento

Ogni modifica ai sottotitoli è un comando nella pila di annullamento di Qt
(`core/undo_commands.py`): testo, tempi, dividi, unisci, sposta, scambia, rinomina una voce,
cambia stile, traduci dall'editor. Annullare non ha limiti.

### Domande prima di perdere lavoro

Chiudere una scheda, l'app o avviare un altro video nello stesso progetto chiede **Salva / Non
salvare / Annulla** se ci sono modifiche o un risultato mai salvato come progetto.

---

## 10. Più progetti, più copie dell'app e la memoria

Su un computer da 8 GB Whisper e Gemma non ci stanno insieme. Per questo c'è una **coda**
(`ui/progress_widget.py`, `_Activity`):

- una **traduzione** aspetta che finisca ogni altro lavoro;
- una **trascrizione** aspetta solo le traduzioni; due trascrizioni possono andare insieme;
- quando la traduzione parte, Whisper viene tolto dalla memoria.

La stessa regola vale fra **copie dell'app aperte insieme** (su Windows ogni apertura è un
processo nuovo): le copie si coordinano con piccoli file di serratura nella cartella `locks/`
(`core/work_locks.py`). Chi aspetta mostra "In attesa dell'altro progetto…" e riprova da solo.

Il **download** di un modello non entra nella coda: non occupa memoria e parte subito.

---

## 11. I modelli e dove stanno le cose

### Modelli

| Modello | Da dove | Dove finisce |
|---|---|---|
| Whisper (tiny … large-v3) | Hugging Face, alla prima trascrizione, dopo una domanda | cache di Hugging Face (`~/.cache/huggingface/hub`) |
| Gemma 4 | Hugging Face, alla prima traduzione, dopo una domanda | cache di Hugging Face |
| Voci (sherpa-onnx) | `tools/scarica_modelli_voci.py`, lanciato da `install.sh` e `setup_windows.bat`; nell'app compilata sono inclusi | `_build_speakers/` (sviluppo) |
| Silero VAD | incluso in faster-whisper | — |

I download girano in un processo a parte: **Annulla** lo ferma davvero, e il download
interrotto riparte da dove era arrivato.

### Cartelle

| Cosa | macOS | Windows |
|---|---|---|
| L'app, installata col comando in una riga | `/Applications/Sottovoce.app` (o `~/Applications` se non si può scrivere in Applicazioni) | `%LOCALAPPDATA%\Programs\Sottovoce`, con i collegamenti nel menu Start e sul desktop |
| Log (`videosrt.log`), autosave, cache delle traduzioni, serrature | `~/Library/Caches/VideoSRT` | `%LOCALAPPDATA%\VideoSRT` |
| Impostazioni (finestra, ultime scelte, velocità misurate, recenti) | `~/Library/Preferences/com.videosrt.v2.plist` | registro, `HKCU\Software\VideoSRT\v2` |

Su Linux la cartella cache è `~/.cache/VideoSRT`.

Le cartelle e le impostazioni si chiamano ancora **VideoSRT**, il primo nome dell'app: così chi
aggiorna una versione vecchia ritrova preferenze, autosave e profili `.vsrtconfig`. Il nome
Sottovoce è quello che si vede (finestra, splash, app compilata).

---

## 12. Il codice

### La mappa

```
app/
├── main.py               avvio, splash, versione
├── self_test.py          autotest dell'app compilata (--self-test)
├── engine.py             la pipeline di trascrizione
├── platform_support.py   l'unico posto che sa su che sistema gira
├── core/                 la logica, senza interfaccia
│   ├── subtitle_model.py         sottotitoli e progetto
│   ├── subtitle_table_model.py   il modello della tabella, i tempi scritti, gli avvisi
│   ├── subtitle_layout.py        impaginazione e regole di lettura
│   ├── transcription_config.py   impostazioni e profili .vsrtconfig
│   ├── transcription_worker.py   thread della trascrizione
│   ├── diarization.py            chi parla
│   ├── whisper_models.py         catalogo, consiglio e download dei modelli Whisper
│   ├── translation*.py           prompt, cache, modelli, ridivisione delle frasi
│   ├── translation_worker.py     thread della traduzione
│   ├── translator.py             il collegamento con llama.cpp
│   ├── translate_project.py      traduzione di un progetto intero
│   ├── language_versions.py      esportare italiano, originale o bilingue
│   ├── export_formats.py         la tabella dei formati
│   ├── export_range.py           il taglio: sottotitoli del pezzo da esportare
│   ├── srt_io.py, v2srt_io.py    lettura e scrittura dei file
│   ├── burn_in.py                video con i sottotitoli impressi
│   ├── subtitle_render.py        disegno dei sottotitoli (anteprima e video)
│   ├── undo_commands.py          i comandi annullabili
│   ├── spelling.py               ortografia e parole incerte
│   ├── name_extraction.py        nomi propri da un testo, titolo dal nome del file
│   ├── name_search.py            Cerca nomi: Wikipedia, in un thread
│   ├── timing_edit.py            regole per i tempi a mano
│   ├── word_timing.py            tempi delle parole
│   ├── work_locks.py             coda fra copie dell'app
│   └── audio_player.py           riproduzione e seek
├── ui/                   l'interfaccia (PySide6)
│   ├── main_window.py, project_tab_bar.py   finestra, menu, schede dei progetti
│   ├── project_widget.py         un progetto: le tre tab e il loro stato
│   ├── home_widget.py, progress_widget.py, result_widget.py
│   ├── editor_tab.py, workspace.py, subtitle_timeline.py, inspector_widget.py
│   ├── issue_filter_bar.py       filtri per tipo di avviso sopra la tabella
│   ├── waveform_widget.py, review_marks.py, find_replace_dialog.py
│   ├── name_search_dialog.py, network_status.py   Cerca nomi e stato della rete
│   ├── preview_area.py, transport_bar.py
│   ├── export_tab.py, export_panel.py, export_dialogs.py
│   └── theme.py, brand.py, icons.py, widgets.py, prefs.py
└── tests/                circa 1600 test (pytest, interfaccia senza schermo)
packaging/                setup e build per macOS (Apple Silicon, Intel) e Windows
install/                  comandi di installazione in una riga (macOS, Windows)
.github/workflows/        CI (lint e test) e build con la release
tools/                    download dei modelli delle voci
docs/                     questa guida e la GIF del README
```

### Le regole che tengono in piedi tutto

- `core/` non importa mai da `ui/`: la logica si prova senza finestre.
- Tutto ciò che dipende dal sistema operativo sta in `platform_support.py`.
- Ogni modifica ai sottotitoli passa dalla pila di annullamento.
- I colori vengono dai token del tema (`ui/theme.py`), mai scritti a mano: così chiaro e scuro
  funzionano ovunque.
- Interfaccia, commenti e docstring in italiano; nomi nel codice in inglese.
- Ogni bug corretto ha un test che prima falliva.

---

## 13. Test, CI e build

- **Test**: `QT_QPA_PLATFORM=offscreen python -m pytest -q` dalla root. L'interfaccia gira senza
  schermo; i modelli veri non servono (i test usano worker finti, impostazioni isolate e una
  cache di Hugging Face vuota). Alcuni test con media veri si saltano se manca FFmpeg.
- **Lint**: `ruff check app`.
- **CI** (`.github/workflows/ci.yml`): lint e test a ogni push su macOS, Windows e Ubuntu.
- **Build** (`.github/workflows/build.yml`, a mano o sui tag `v*`): compila l'app per macOS
  Apple Silicon e Windows e lancia l'autotest dell'app finita. Su un tag `v*` pubblica la
  release (vedi sotto).
- **Autotest** (`app/self_test.py`, `--self-test`): controlla nell'app compilata FFmpeg e i suoi
  encoder, CTranslate2, il VAD, Qt Multimedia, i font, il download in un processo a parte, la
  traduzione se c'è, ed esporta un piccolo video.
- **Build in locale**: `bash packaging/macos/apple-silicon/build.sh`,
  `bash packaging/macos/intel/build.sh`, `python packaging\windows\build_windows.py`. Dettagli
  in [`packaging/`](../packaging/README.md).

### Rilascio e installazione in una riga

```mermaid
flowchart LR
    A[git tag v1.2.0<br/>git push --tags] --> B[build.yml<br/>app macOS e Windows<br/>+ autotest]
    B --> C[Release su GitHub<br/>Sottovoce-macOS-arm64.zip<br/>Sottovoce-Windows.zip]
    C --> D["install/macos.sh<br/>curl … | bash"]
    C --> E["install/windows.ps1<br/>irm … | iex"]
```

- Una versione nuova si pubblica con un tag `v*` (il numero sta in `app/main.py` e in
  `packaging/macos/build_mac.py`). Il job `release` aspetta le due build, ne fa gli zip e crea
  la release con le note generate da GitHub.
- I comandi di `install/` scaricano sempre l'**ultima** release
  (`releases/latest/download/…`), quindi per aggiornare basta rilanciarli.
- **macOS** (`install/macos.sh`): controlla che sia un Mac Apple Silicon e che l'app non sia
  aperta, scompatta con `ditto`, sostituisce la versione vecchia, toglie la quarantena e apre
  l'app.
- **Windows** (`install/windows.ps1`): scompatta in `%LOCALAPPDATA%\Programs\Sottovoce`
  (niente permessi di amministratore) con .NET, perché `Expand-Archive` cambia fra Windows
  PowerShell e PowerShell 7; sblocca i file, crea i collegamenti e avvia l'app.
- Un file scaricato con `curl` o `irm` non porta il segno "scaricato da internet" che mettono i
  browser: per questo Gatekeeper e SmartScreen non bloccano l'app, che non è firmata.
- `app/tests/test_install_scripts.py` prova i due script con uno zip finto servito da un
  piccolo server locale, come farebbe GitHub, e controlla che scarichino proprio i file che
  la release pubblica.

---

## 14. Limiti noti

- **Traduzione su 8 GB**: lenta se il computer è carico (vedi [sezione 6](#velocità)). Gli
  errori che restano (gergo, insulti, qualche frase forzata) dipendono dal modello da 4 miliardi
  di parametri; un modello più grande richiede più memoria.
- **Traduzione su Windows e Mac Intel**: `llama-cpp-python` va installato a mano.
- **Nomi nella traduzione**: i termini del glossario arrivano alla traduzione da tenere così
  come sono. I nomi che Cerca nomi trova su un film inglese restano quindi quelli originali
  (Gryffindor, Longbottom) e non quelli del doppiaggio italiano (Grifondoro, Paciock).
- **Lingue**: la traduzione va solo verso l'italiano, da inglese, spagnolo, francese e tedesco.
- **App non firmata**: il progetto è gratuito, quindi l'app non ha un certificato a pagamento.
  Con i comandi di installazione in una riga si apre senza avvisi; scaricata dal browser,
  al primo avvio macOS e Windows chiedono conferma.
- **Whisper sul Mac** usa il processore, non la GPU: la versione per GPU di Apple è ancora
  sperimentale e non è stata misurata.
