# CreateBook Studio

**Coloring Book Studio**: app web **locale** per creare libri da colorare per bambini e pubblicarli su **Amazon KDP** (stampa su richiesta: stampa e spedizione le fa Amazon).

Due AI lavorano insieme, ognuna con il **tuo abbonamento**:

| Pannello | Chi | Cosa fa | Come si collega |
|---|---|---|---|
| **claude** | Claude (Pro/Max) | progetta il libro, controlla ogni disegno, scrive la scheda Amazon, esegue le tue richieste in chat | Claude Code (`claude`) |
| **openai** | ChatGPT (Plus/Pro) | disegna le pagine e la copertina | Codex CLI (`codex`) |

Nell'area di lavoro vedi i due pannelli "terminale" che si passano i messaggi: Claude manda la richiesta di disegno, OpenAI la esegue, Claude controlla il risultato e, se non va bene (ombre, linee spezzate, errori anatomici, testo…), riscrive la scena e chiede un nuovo tentativo.

L'app **non salva le password** dei tuoi abbonamenti: Claude Code e Codex usano il login che fai una sola volta nel terminale.

## Cosa produce

- **PDF degli interni** pronto per KDP: 8,5 × 11 pollici, bianco e nero, frontespizio, pagina copyright, "Questo libro appartiene a", ogni disegno su una pagina di destra con il **retro bianco** (i pennarelli non rovinano il disegno successivo). Disegni portati a 300 DPI e resi in bianco e nero puro.
- **PDF della copertina** completo (retro + dorso + fronte con abbondanza), con lo spazio libero per il codice a barre. La larghezza del dorso è calcolata dal numero di pagine.
- **Scheda Amazon**: titolo, sottotitolo, descrizione, 7 parole chiave, categorie, età di lettura.

## Installazione e avvio

Funziona su **Windows** e su **Mac** (Intel e Apple Silicon). Il file di avvio controlla da solo cosa manca e ti dice come installarlo.

### 1. Scarica il progetto

Su GitHub: **Code → Download ZIP**, poi estrai lo ZIP in una cartella (ad esempio Documenti).

### 2. Primo avvio: doppio clic su avvia

| Windows | Mac |
|---|---|
| doppio clic su **`avvia.bat`** | doppio clic su **`avvia.command`** |

Al primo avvio il file controlla:

1. **Python 3.11 o più recente**. Se manca, su Windows propone di installarlo (winget); su Mac lo installa con Homebrew se presente, altrimenti apre la pagina di download. Dopo l'installazione chiudi la finestra e rifai doppio clic.
2. Prepara l'ambiente e installa le librerie (qualche minuto, solo la prima volta).
3. **Claude Code** e **Codex CLI**: se mancano ti mostra i comandi per installarli (vedi sotto). L'app parte comunque.
4. **Crea l'icona «Coloring Book Studio»**:
   - **Windows**: sulla Scrivania e nel menu Start (puoi fissarla sulla barra delle applicazioni);
   - **Mac**: un'app in Applicazioni (la trovi con Spotlight e puoi tenerla nel Dock) e un collegamento sulla Scrivania.

Poi apre l'app e **la finestra nera / del Terminale si chiude da sola** (se ci sono avvisi da leggere, aspetta prima che tu prema un tasto). L'app si apre direttamente sulla pagina dei libri: non serve nessun login, perché l'app è raggiungibile **solo da questo computer** (e accetta solo richieste fatte dalle sue pagine).

**Solo su Mac, la prima volta:** macOS può bloccare `avvia.command` perché scaricato da internet ("non può essere aperto perché Apple non può verificarlo"). Fai **clic destro (o Ctrl+clic) → Apri → Apri**, oppure Impostazioni di Sistema → Privacy e sicurezza → **Apri comunque**. L'app creata in Applicazioni invece non ha bisogno di sblocco. Se macOS chiede il permesso di accedere alla cartella dell'app (Download, Documenti…), premi **Consenti**.

### Dalla volta dopo: usa l'icona

Doppio clic sull'icona **Coloring Book Studio**: l'app si apre **nella sua finestra** (su Windows ingrandita a tutto schermo), senza Chrome né finestre di terminale, con la sua icona nella barra delle applicazioni (Windows) o nel Dock (Mac). Chiudendo la finestra si spegne tutto. Se l'app è già aperta, l'icona riporta in primo piano la finestra.

- I link esterni (KDP, ChatGPT, Amazon) si aprono nel tuo browser, dove sei già collegato.
- Scaricando i PDF compare la finestra per scegliere dove salvarli.
- La finestra usa il motore web del sistema: WebKit sul Mac, Microsoft Edge WebView2 su Windows (già presente su Windows 10 e 11). Se non è disponibile, l'app si apre nel browser.
- Preferisci la scheda del browser? **Impostazioni → Come si apre l'app**.
I messaggi dell'app finiscono nel file `data/app.log`; se l'avvio non riesce, si apre una pagina con l'errore.

**Aggiornamenti**: scarica la nuova versione, copia la cartella `data` della vecchia nella nuova e avvia **una volta** `avvia.bat` / `avvia.command` dalla nuova cartella: l'icona si aggiorna da sola. Se l'icona sparisce, la ricrei da **Impostazioni → Ricrea l'icona**.

### 3. Collega i tuoi abbonamenti (una volta sola)

Installa **Node.js** da https://nodejs.org (versione LTS), poi apri il **Terminale** (Mac) o il **Prompt dei comandi** (Windows) e lancia:

```bash
npm install -g @anthropic-ai/claude-code @openai/codex
```

Login con l'abbonamento Claude (scegli l'accesso con account Claude, completa nel browser, poi esci con `/exit`):

```bash
claude
```

Login con l'abbonamento ChatGPT (scegli "Sign in with ChatGPT"):

```bash
codex login
```

Su Mac, se `npm install -g` risponde con un errore di permessi (EACCES), ripeti il comando mettendo `sudo` davanti e inserisci la password del Mac.

Infine nell'app apri **Impostazioni** e premi "Verifica collegamento" per Claude e per OpenAI.

Da terminale puoi avviare l'app anche con `./avvia.sh` (Mac e Linux).

### Chiudere l'app

- Chiudi la **finestra dell'app**, oppure premi **⏻ Chiudi app** in alto a destra. Se usi la scheda del browser, puoi anche chiudere la scheda o il browser.
- L'app si spegne (dopo circa 15 secondi se hai chiuso il browser). Non resta nessuna finestra di terminale aperta: sia dall'icona sia da avvia.bat / avvia.command l'app gira senza.
- Per vedere i messaggi dell'app: file `data/app.log`, oppure avviala da un terminale con `./avvia.sh` (Mac/Linux).
- Se l'app sta ancora generando o controllando pagine, aspetta di aver finito prima di spegnersi da sola.
- Se si ferma per un errore, la finestra **resta aperta** per farti leggere il messaggio.
- Sul Mac, la prima volta macOS potrebbe chiedere il permesso al Terminale di controllare il Terminale stesso (per chiudere la finestra): premi **Consenti**. Se lo neghi, l'app si chiude comunque e la finestra resta aperta.

## Come si usa

Dalla pagina **Libri** crei un libro: tema, età, lingua, numero di disegni (almeno 10), autore. Claude prepara titolo, stile e scene.
Ogni libro ha **tre schede**, una per fase di lavoro.

### 1. Produzione

- I pannelli **claude** e **openai** lavorano insieme: Claude chiede un disegno, OpenAI lo produce, Claude lo controlla e fa rifare quelli con difetti.
- Chiedi modifiche a Claude nel suo pannello, ad esempio *"rendi la pagina 4 più semplice"*, *"aggiungi una pagina con un drago che legge"*, *"togli dal libro la pagina 7"*.
- **Decidi tu cosa va nel libro**: interruttore **Nel libro** su ogni pagina, **Scarta immagine** per eliminarla, **Seleziona** per agire su più pagine, filtri.
- **Illustrazione copertina**: genera il disegno a colori della copertina.

### 2. Post-produzione

- **Pagine e ritocco**: trascina le pagine per cambiare l'ordine; per ogni pagina regola spessore delle linee, pulizia di puntini e sbavature, dimensione del disegno, soglia bianco/nero, rotazione e specchio, con anteprima e confronto con l'originale. L'originale resta sempre salvato: i ritocchi si possono cambiare o annullare. Puoi applicare le stesse impostazioni a tutte le pagine.
- **Formato e pagine extra**: formato del libro (8,5×11, A4, 8×10, quadrato 8,5×8,5), disegni solo sul fronte, frontespizio, copyright, "Questo libro appartiene a", pagina prova colori, numeri di pagina, pagina finale di ringraziamento.
- **Copertina**: colori, posizione e grandezza del titolo, sottotitolo e autore, testo e colore del retro, titolo sul dorso, con anteprima del PDF.
- **Anteprima e controllo**: anteprima degli interni e **controllo pre-stampa** rispetto ai requisiti KDP (numero di pagine, risoluzione, toni di grigio, disegni che toccano i bordi, troppo nero, limiti della scheda, marchi protetti, prezzo).

### 3. Amazon

- **Scheda prodotto**: Claude la scrive, tu la correggi; contatori dei limiti KDP (titolo + sottotitolo 200, descrizione 4000, 7 parole chiave da 50 caratteri) e anteprima della descrizione.
- **Prezzi e guadagno**: per Amazon.it, .de, .fr, .es, .nl, .co.uk e .com calcola guadagno a copia e prezzo minimo, togliendo l'IVA sui libri nei mercati europei. Il costo di stampa proposto è una **stima**: dopo aver caricato gli interni, KDP mostra quello esatto nella pagina Prezzi; inseriscilo e il calcolo diventa preciso.
- **Caricamento su KDP**: i tre passaggi di KDP voce per voce, con i valori da copiare, i PDF da scaricare e le spunte per tenere il segno.
- **Stato della pubblicazione**: bozza, pronto, caricato, in revisione, pubblicato, sospeso; ASIN, ISBN, data, note. Lo stato compare anche nella pagina Libri.

**Perché il caricamento su KDP lo fai tu**: Amazon KDP non offre un'API pubblica per pubblicare libri e non consente di compilare il suo sito con programmi automatici (rischi l'account). L'app prepara tutto; su KDP copi, incolli e carichi i due PDF.

### Modalità per le immagini (Impostazioni)

- **Codex CLI** (predefinita): automatica, usa l'abbonamento ChatGPT.
- **Manuale**: il pannello OpenAI ti mostra il prompt scritto da Claude con "Copia prompt"; lo incolli in ChatGPT, scarichi l'immagine e la trascini nel pannello. Claude la controlla e passa alla pagina successiva.
- **API OpenAI**: automatica, a consumo con chiave API (se un giorno ti servisse più velocità).

## Prima di pubblicare su Amazon

- **Contenuti AI**: KDP chiede se il libro contiene contenuti generati con l'AI. Per le immagini la risposta è **sì**.
- **Niente personaggi o marchi famosi** (Disney, Pokémon, Bluey, Paw Patrol…): Amazon rimuove i libri e rischi l'account. L'app chiede a Claude di evitarli, ma controlla tu.
- **Copia di prova**: ordina sempre una copia stampata prima di pubblicare.
- **Copertina**: confronta le misure con il calcolatore copertine di KDP; il dorso ha testo solo da 79 pagine in su (regola KDP).
- Le immagini generate dall'AI in genere non sono proteggibili da copyright: altri potrebbero copiarle. Il valore del libro sta nella scelta del tema, nella cura e nella scheda.

## Limiti degli abbonamenti

Gli abbonamenti hanno limiti di utilizzo. Un libro da 30 pagine fa circa 30–60 richieste di immagini e altrettanti controlli di Claude: con un piano base potresti dover completare il libro in più sessioni. Le pagine già fatte restano salvate.

## Dati

Tutto resta sul tuo PC nella cartella `data/` (database, immagini, impostazioni). Per fare un backup copia quella cartella.
