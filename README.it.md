# Sottovoce

[English](README.md) · **Italiano**

![Sottovoce: da un video ai sottotitoli italiani, corretti ed esportati](docs/media/demo.gif)

<sub>L'app vera, registrata con una voce sintetica; l'avanzamento della trascrizione è accelerato.</sub>

**Sottotitoli italiani per i tuoi video, fatti sul tuo computer.** Sottovoce trascrive il parlato
italiano, traduce in italiano i video in inglese, spagnolo, francese o tedesco, ti fa controllare
ogni riga in un editor ed esporta un file `.srt` o un **MP4 con i sottotitoli impressi**, pronto
per i reel.

Nessun file viene caricato online, non serve un account e dopo la prima configurazione funziona
anche senza internet. Gratis e open source (MIT).

---

## Installazione

**Mac con Apple Silicon (M1 e successivi)**: apri il *Terminale* e incolla

```bash
curl -fsSL https://raw.githubusercontent.com/AleFlu/Sottovoce/main/install/macos.sh | bash
```

**Windows 10/11**: apri *PowerShell* e incolla

```powershell
irm https://raw.githubusercontent.com/AleFlu/Sottovoce/main/install/windows.ps1 | iex
```

Il comando scarica l'ultima versione dalla pagina [Releases](https://github.com/AleFlu/Sottovoce/releases),
la mette in Applicazioni (Mac) o nella tua cartella utente con i collegamenti nel menu Start e
sul desktop (Windows) e la apre. Per aggiornare basta rilanciarlo.

<details>
<summary>Preferisci scaricare il file a mano?</summary>

Scarica lo zip del tuo sistema da [Releases](https://github.com/AleFlu/Sottovoce/releases) e
scompattalo. L'app è gratuita, quindi non è firmata con un certificato a pagamento, e la prima
volta il sistema chiede conferma:

- **macOS**: apri l'app, chiudi l'avviso, poi vai in **Impostazioni di Sistema → Privacy e
  sicurezza** e premi **Apri comunque**.
- **Windows**: nella finestra blu di SmartScreen premi **Ulteriori informazioni → Esegui comunque**.

</details>

**Mac Intel o Linux:** si compila dal codice, vedi [Compilare dal codice](#compilare-dal-codice).

### Primo avvio

Trascina un video nella Home, scegli la lingua del video e **Film** o **Reel**, poi premi
**Avvia trascrizione**. La prima volta l'app chiede prima di scaricare il modello di
riconoscimento consigliato per il tuo computer (1,5–3 GB) e, se il video va tradotto, il modello
di traduzione (circa 5 GB). Si scaricano una volta sola.

---

## Cosa fa

**Trascrive**
- Whisper (`large-v3` e modelli più leggeri) con faster-whisper, con il tempo di ogni parola
- Riconosce la lingua dal parlato, non dalla musica della sigla; funzionano anche i video in più lingue
- Riduzione del rumore e filtro della voce, così Whisper inventa meno frasi
- **Glossario** per nomi, marchi e termini inglesi (`iPhone`, `deploy`, `social media`…);
  **Cerca nomi** propone i nomi dei personaggi del film da Wikipedia, tu scegli quali tenere

**Traduce in italiano** *(facoltativo; pronto su Apple Silicon)*
- Inglese, spagnolo, francese o tedesco → italiano, con **Gemma 4** di Google in locale
- Stessi tempi dell'originale; le righe troppo veloci da leggere vengono accorciate
- Interrotta? Quello che era già tradotto resta e viene riusato

**Chi parla** *(facoltativo)*
- Riconosce le voci, va a capo quando cambia chi parla e scrive due battute brevi come dialogo
  (`- …` / `- …`)

**Film o reel**
- **Film**: fino a 2 righe da 42 caratteri, punteggiatura completa
- **Reel**: una riga corta; **Dinamico**: 2–3 parole alla volta
- Regole di lettura: caratteri al secondo, tempo minimo e massimo sullo schermo

**Modifica**
- Tabella e Inspector con tempi al millisecondo, annullamento illimitato
- Le parole su cui Whisper era incerto sono evidenziate; il correttore italiano sottolinea i refusi
- Avvisi di tre tipi (velocità di lettura e tempi, ortografia, parole da riascoltare), con i filtri sopra la tabella e ‹ › per passare dall'uno all'altro
- L'Inspector dice come correggere ogni avviso ("allunga di 0,30 s o togli 6 caratteri") e mostra la riga originale di un sottotitolo tradotto
- Anteprima del video con i sottotitoli e forma d'onda da ingrandire, scorrere e trascinare
- Si trascinano i bordi di un sottotitolo, lo si sposta, o si premono I / O sul cursore
- Riproduzione da 0,25× a 4×, con i pulsanti − / + accanto al menu della velocità

**Esporta**
- SRT, WebVTT, TXT, ASS e il progetto `.v2srt` per continuare a lavorarci
- **MP4 con i sottotitoli impressi** in quattro stili (classico, grande, contorno, parola
  evidenziata per i reel); i video HDR restano HDR
- **Solo un pezzo**: due maniglie sulla barra sotto il video scelgono dove inizia e dove finisce

---

## Requisiti

- **RAM:** 8 GB (16 GB consigliati per il modello migliore e per la traduzione)
- **Disco:** circa 2–5 GB per l'app e il modello di riconoscimento, altri 5 GB per la traduzione
- **Internet:** solo per scaricare i modelli, una volta. Unica eccezione facoltativa: *Cerca
  nomi* manda a Wikipedia il titolo del film, e nient'altro

L'app legge RAM e scheda grafica e consiglia i modelli adatti. Su un Mac da 8 GB la traduzione
richiede 2–4 secondi a sottotitolo: durante le traduzioni lunghe chiudi le app pesanti.

**File accettati:** MP4, MOV, MKV, AVI, WebM, M4V · MP3, WAV, M4A, FLAC, OGG, AAC, WMA · SRT e `.v2srt`.

---

## Scorciatoie da tastiera

⌘ su macOS, Ctrl su Windows e Linux.

| Tasti | Azione |
|---|---|
| ⌘O · ⌘N | Apri file · nuova trascrizione |
| Spazio · J / K / L | Play/pausa · indietro 2 s (più lento se va) / pausa a 1× / play (più veloce se va) |
| ← / → · ⇧← / ⇧→ | ±1 s · sottotitolo precedente / successivo |
| I / O | Inizio / fine del sottotitolo al cursore |
| ⌘K · ⌘M · ⌘⇧K | Dividi · unisci col successivo · elimina |
| ⌘Z · ⌘⇧Z | Annulla · ripeti |
| ⌘F · ⌘⌥F | Cerca · trova e sostituisci |
| ⌘S · ⌘⇧S · ⌘E | Esporta SRT · salva progetto · tab Esportazione |
| ⌘⇧L | Tema chiaro/scuro |

---

## Se qualcosa non va

- **Mancano battute in un film con musica, folla o sussurri:** spegni **Filtro VAD** in
  **Altre impostazioni** nella Home. Lascialo acceso per i video parlati e rumorosi.
- **La traduzione non c'è (Windows, Mac Intel):** installa `llama-cpp-python`
  ([istruzioni](https://github.com/abetlen/llama-cpp-python#installation)); senza, l'app solo
  trascrive e lo dice.
- **Qualcosa è andato storto:** il log è `videosrt.log` in `~/Library/Caches/VideoSRT` (Mac),
  `%LOCALAPPDATA%\VideoSRT` (Windows) o `~/.cache/VideoSRT` (Linux). Lì ci sono anche i
  salvataggi automatici.

---

## Compilare dal codice

Servono Python 3.10+ e FFmpeg.

```bash
git clone https://github.com/AleFlu/Sottovoce.git && cd Sottovoce
packaging/macos/install.sh --run          # Mac: installa FFmpeg, pacchetti Python, modelli delle voci e avvia
```

Windows: installa [Python 3.11](https://www.python.org/downloads/) (spunta *Add Python to PATH*)
e FFmpeg ([come](packaging/windows/README.md)), poi lancia `packaging\windows\setup_windows.bat --run`.
App autonome `.app` / `.exe`: vedi [`packaging/`](packaging/README.md).

Test e controllo del codice:

```bash
pip install -r app/requirements.txt -r requirements-dev.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q
ruff check app
```

Le release le compila GitHub Actions quando si pubblica un tag `v*`.

---

## Come funziona

```
video / audio ──► FFmpeg (audio a 16 kHz, riduzione del rumore) ──► filtro della voce (Silero VAD)
      ▼
Whisper (faster-whisper) ──► parole con i tempi ──► sottotitoli impaginati per la lettura
      ▼                                  chi parla (sherpa-onnx, facoltativo)
lingua straniera? ──► Gemma 4 (llama.cpp) traduce in italiano, stessi tempi
      ▼
editor ──► SRT / VTT / TXT / ASS / .v2srt / MP4 con i sottotitoli (FFmpeg)
```

La guida completa: **[docs/COME-FUNZIONA.md](docs/COME-FUNZIONA.md)**.

---

## Licenza

**MIT**: puoi usarlo, modificarlo e ridistribuirlo liberamente, mantenendo la nota di copyright.
Testo completo in [LICENSE](LICENSE). Nessuna garanzia.

Le licenze dei componenti di terze parti sono elencate nel [README in inglese](README.md#license).
FFmpeg gira come programma separato e non è collegato a Sottovoce, quindi il codice del progetto
resta MIT. I pacchetti della pagina Releases contengono FFmpeg (build GPL): il suo codice sorgente
è su [ffmpeg.org](https://ffmpeg.org/download.html).
