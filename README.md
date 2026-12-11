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

## Installazione (una volta sola)

1. **Python 3.11 o più recente** — https://www.python.org/downloads/ (su Windows spunta "Add Python to PATH").
2. **Node.js 20 o più recente** — https://nodejs.org (serve per installare Claude Code e Codex).
3. **Claude Code** e login con l'abbonamento Claude:
   ```bash
   npm install -g @anthropic-ai/claude-code
   ```
   ```bash
   claude
   ```
   Al primo avvio scegli l'accesso con l'account Claude (abbonamento), completa il login nel browser, poi esci con `/exit`.
4. **Codex CLI** e login con l'abbonamento ChatGPT:
   ```bash
   npm install -g @openai/codex
   ```
   ```bash
   codex login
   ```
   Scegli "Sign in with ChatGPT".
5. Scarica questo progetto (pulsante **Code → Download ZIP** su GitHub, oppure `git clone`).

## Avvio

- **Windows**: doppio clic su `avvia.bat`
- **macOS / Linux**: `./avvia.sh`

Si apre il browser su http://127.0.0.1:8000. Al primo avvio crei username e password per entrare nell'app.
L'app è raggiungibile **solo da questo PC**.

In **Impostazioni** premi "Verifica collegamento" per Claude e per OpenAI.

## Come si usa

1. **Libri → Nuovo libro**: tema, età, lingua, numero di disegni (almeno 10), autore. Claude prepara titolo, stile e scene.
2. Nell'area di lavoro controlla le scene a destra. Chiedi modifiche a Claude nel suo pannello, ad esempio:
   - *"rendi la pagina 4 più semplice, è per bambini piccoli"*
   - *"aggiungi una pagina con un drago che legge un libro"*
   - *"cambia il sottotitolo in …"*
3. **Genera pagine**: guarda i due pannelli lavorare. Le pagine che Claude scarta vengono riprovate in automatico (numero di tentativi nelle Impostazioni).
4. **Decidi tu cosa va nel libro.** Claude dà solo un parere: le pagine che approva vengono proposte "Nel libro", quelle che scarta restano fuori. Poi:
   - il pulsante **Nel libro** su ogni pagina la mette o la toglie dal PDF (le pagine fuori dal libro appaiono sbiadite);
   - **Scarta immagine** (nel dettaglio della pagina) elimina il disegno dal disco: la pagina torna "da fare" e puoi rigenerarla oppure eliminarla;
   - **Seleziona** permette di agire su più pagine insieme: metti nel libro, togli dal libro, scarta immagini, elimina pagine;
   - i filtri mostrano Tutte, Nel libro, Escluse, Da rivedere, Senza immagine;
   - puoi anche chiederlo a Claude in chat: *"togli dal libro la pagina 7"*, *"scarta l'immagine della pagina 3"*.

   Nel PDF finiscono **solo** le pagine con "Nel libro" attivo.
5. **Copertina** e **Scheda Amazon**.
6. **Scarica PDF interni** e **Scarica PDF copertina**, poi caricali su https://kdp.amazon.com.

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
