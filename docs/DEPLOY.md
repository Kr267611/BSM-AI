# Deploy: company ke Render + Vercel account pe

Backend (agent) **Render** pe, frontend **Vercel** pe. Dono company ke account mein banao, aur GitHub repo `Kr267611/BSM-AI` dono se jodo. Iske baad `main` branch pe har push apne aap deploy hota hai.

Order zaroori hai: pehle Render (backend ka URL chahiye), phir Vercel, phir Render mein Vercel ka URL.

## 1. Render (backend)

1. Company ke account se https://dashboard.render.com mein login karo.
2. **New → Blueprint**, GitHub repo `BSM-AI` chuno. Render repo ki `render.yaml` padh ke do cheezein banayega:
   - **`bsm-db`**: Postgres 16 database (Singapore, sabse chhota plan, 1 GB). Chats, kharche ka hisaab, memory, documents (pgvector) aur warehouse data sab isi mein. Ye internet se band hai; sirf Render ki service isse jud sakti hai.
   - **`bsm-ai-api`**: backend (Starter plan, Singapore). Database ka URL (`DATABASE_URL`) Render khud jod deta hai.
3. Render ye values maangega. Yahin bharo, kabhi GitHub mein nahi:

   | Naam | Kya daalna hai |
   |---|---|
   | `APP_PASSWORD` | Setup password: works only until `ADMIN_EMAILS` is set (section 6) |
   | `CORS_ORIGINS` | Abhi `https://example.com` daal do; step 3 mein Vercel ka URL daalenge |
   | `ANTHROPIC_API_KEY` | Claude Console se (Opus 5.6 main model) |
   | `XAI_API_KEY` | xAI console se (Grok) |
   | `GEMINI_API_KEY` | Google AI Studio se. Documents ki "meaning wali" search (pgvector) ke liye; khaali chhodo to sirf keyword search chalegi |

   `APP_SECRET` Render khud bana deta hai.
4. Deploy hone do. Service ka URL milega, jaise `https://bsm-ai-api.onrender.com`. Browser mein `.../api/health` kholo: `"ok": true` aur `"auth_required": true` dikhna chahiye.

## 2. Vercel (frontend)

1. Company ke account se https://vercel.com mein login karo.
2. **Add New → Project**, GitHub repo `BSM-AI` import karo.
3. **Root Directory**: `apps/web` (zaroori). Framework Next.js apne aap aayega.
4. **Environment Variables** mein:
   - `NEXT_PUBLIC_API_URL` = Render ka URL (step 1.4), bina aakhri `/` ke.
5. Deploy karo. URL milega, jaise `https://bsm-ai.vercel.app`.

Note: Vercel ka free Hobby plan sirf personal kaam ke liye hai; company ke liye Pro plan lena hoga.

## 3. Dono ko jodo

1. Render → `bsm-ai-api` → **Environment** → `CORS_ORIGINS` = Vercel ka URL (jaise `https://bsm-ai.vercel.app`). Custom domain bhi ho to comma se dono: `https://bsm-ai.vercel.app,https://ai.bhaskarsilk.com`.
2. Save karo; Render dobara deploy karega.
3. Vercel URL kholo, login screen aayegi, `APP_PASSWORD` daalo.

## 4. Google Drive jodna (FMS sheets aur documents)

Agent sirf ek shared folder dekhta hai, poori Drive nahi. Ek baar ka kaam, kisi Google account se jo company ka ho:

1. [console.cloud.google.com](https://console.cloud.google.com) → naya project (jaise `bsm-ai`).
2. **APIs & Services → Library** → "Google Drive API" Enable, phir "Google Sheets API" Enable.
3. **IAM & Admin → Service Accounts → Create service account** → naam `bsm-ai-agent` → koi role nahi chahiye → Done.
4. Us service account pe click → **Keys → Add key → Create new key → JSON**. Ek `.json` file download hogi. Ye password jaisi hai: chat, email ya git mein mat daalo.
5. Google Drive mein folder banao `BSM AI`. FMS sheet, policies, rate list wagaira isme rakho (ya shortcut daalo).
6. Folder → **Share** → service account ka email (`...@...iam.gserviceaccount.com`, JSON file mein `client_email`) → **Editor** (agar agent se sheet mein likhwana hai; sirf padhwana ho to Viewer).
7. Render → `bsm-ai-api` → **Environment**:
   - `GOOGLE_SERVICE_ACCOUNT_JSON` = JSON file ka poora text (Notepad mein kholo, sab copy karo)
   - `GDRIVE_FOLDER_ID` = folder ke URL ka aakhri hissa: `drive.google.com/drive/folders/`**`yahi-wala-id`**
8. Save → Render dobara deploy karega.
9. App → **Plugins** → Google Drive "juda hai" dikhega. Neeche "Sheet jodo" se FMS sheet aur uska tab chuno, table naam `fms` do. Ab FMS Bot us sheet se jawab dega.

Kaise kaam karta hai:
- Docs, PDF aur text files har 15 minute (`DRIVE_SYNC_MINUTES`) mein document search mein judti hain.
- Chuni hui sheets SQL table `warehouse.sheet_<naam>` banti hain, isliye "kaun late hai" jaise sawaal tez aur sahi aate hain.
- Sheet mein likhna (cell update, nayi row) hamesha approval card ke baad hota hai, phir wo sheet turant dobara sync hoti hai.
- Folder ke bahar ki koi file agent nahi padh sakta, chahe uski ID pata ho.

## 5. Sign in with Google (har insaan ki apni Drive)

Isse har employee apne company Google account se login karta hai, aur AI **sirf wahi files padh sakta hai jo us insaan ko Drive mein khulti hain**. Badlaav (naam, folder, Trash, Sheet/Doc ka content) sirf user ke approval card ke baad, aur file kabhi pakki delete nahi hoti. Har insaan ko sirf apni chats dikhti hain. Password wala login backup ke liye rehta hai.

Google Cloud mein usi project mein (`bsm-ai`), company ke Google Workspace admin wale account se:

1. **APIs & Services → OAuth consent screen** (ya "Google Auth Platform → Branding"):
   - User type: **Internal** (sirf `@bhaskarsilkmills.in` wale log; Google verification ki zarurat nahi).
   - App name `BSM AI`, support email company ka. Save.
2. **Data access → Add or remove scopes** → filter box mein ye teeno scopes tick karo (ya neeche "Manually add scopes" mein poori line paste karke **Add to table**) → Update → Save:
   - `https://www.googleapis.com/auth/drive.readonly`: files padhna.
   - `https://www.googleapis.com/auth/drive.file`: AI nayi Google Sheet banaye.
   - `https://www.googleapis.com/auth/drive`: **Drive edit**: AI user ki files ka naam, folder, Trash aur apni Sheet/Doc ka content badle. Har badlaav se pehle chat mein approval card aata hai; pakka delete aur sharing kabhi nahi. Band karna ho to Connectors page pe "Drive edit" switch off karo.
   - **APIs & Services → Library** mein **Google Sheets API**, **Google Drive API** aur **Google Docs API** teeno "Enabled" hone chahiye (Docs API ke bina Doc ka text nahi badlega).
   - `drive.file` se AI user ki Drive mein **nayi** Google Sheet bana sakta hai (reports, "Google Sheet" button, Claude ki Excel ko Sheet mein kholna). Is permission se app sirf apni banayi files chhu sakti hai, baaki Drive nahi.
   - Ye scopes baad mein jode hain, isliye jo log pehle se login hain unhe ek baar dobara "Sign in with Google" karna hoga. Sheet banate waqt chat khud "Google se login karo" ka button dikhata hai.
3. **Clients** (ya **Credentials → Create credentials → OAuth client ID**):
   - Application type: **Web application**, naam `BSM AI web`.
   - **Authorized redirect URIs** mein ye daalo:
     - `https://bsm-ai.onrender.com/api/auth/google/callback`
     - (apne computer pe test ke liye) `http://localhost:8000/api/auth/google/callback`
   - Create. Client ID aur Client secret dikhega. Secret password jaisa hai: chat, email ya git mein mat daalo.
4. Render → backend service → **Environment** (khud daalo):
   - `GOOGLE_CLIENT_ID` = Client ID
   - `GOOGLE_CLIENT_SECRET` = Client secret
   - `ADMIN_EMAILS` = your own Google email (several: separated by commas). Admins add everyone else on the **Access** page.
   - `PUBLIC_API_URL` = `https://bsm-ai.onrender.com`
   - `PUBLIC_WEB_URL` = `https://bsm-ai-rho.vercel.app`
   - `APP_SECRET` = lamba random text (agar pehle se nahi hai). **Ek baar daal ke kabhi mat badlo**, warna sabko dobara login karna padega.
5. Save → Render dobara deploy karega. Login page pe "Sign in with Google" button aa jayega.

Kaise kaam karta hai:
- Login ke waqt Google poochta hai "BSM AI ko apni Drive dekhne do?" → Allow.
- Chat mein "Nigeria Sales V1 sheet ka total batao" jaisa poochho: AI pehle Drive mein file dhoondhta hai, phir padhta hai. Total/sum Python ginta hai, AI andaza nahi lagata.
- Google ki access database mein encrypt karke rakhi jaati hai. Account menu se Log out karo; Drive access hatani ho to [myaccount.google.com/permissions](https://myaccount.google.com/permissions) se BSM AI hata do.
- `bsm-ai` robot folder (section 4) sabki common sheets ke liye waise hi chalta rahega.
- **Dhyan:** jab tak model free (Groq wagaira) hai, asli data un companies ke paas jaata hai. Employees ko Claude lagne ke baad hi do.

## People and access (admins)

Everyone signs in with their own Google account; nobody gets a BSM AI password.

1. Render → BSM-AI → **Environment** → `ADMIN_EMAILS` = the admins' Google emails, separated by commas.
2. In the app: account menu at the bottom left → **Access** → **Add person**: name, Google email, and what they may open.
   For FMS also pick the departments.
3. Send them the link. **Copy message** has the text ready.

- With the Google consent screen set to **Internal** (section 5), only company accounts can sign in. For someone with a
  private Google account it must be **External**.
- A change or **Disable** works from the person's next click.
- "Company data in chat" opens ERP numbers, documents and the shared Drive folder. "Run logs & evals" shows everyone's
  questions: give it to very few people.

## 6. Run logs aur evals (sirf admin)

Har sawaal ka record banta hai: kaunse tools chale, kitna time aur kharcha laga, kya galti aayi.
Jawab ki apne aap jaanch bhi hoti hai: aisa number jo data mein nahi tha, chhota "nahi mila" jawab, English jawab.
Render ke **Logs** mein bhi har sawaal ki ek `RUN {...}` line aati hai (sawaal aur jawab ka text usme nahi hota).
Server mein galti aaye to chat mein "(ref: abc123)" dikhta hai: wahi id Run logs mein dhoondho.

1. Sign in as an admin, or give someone **Run logs & evals** on the Access page.
2. App mein neeche account menu → **Run logs & evals**.
3. **Evals** tab → **Run evals**: 16 tay sawaal sample data pe (nakli Drive + sample ERP) chalte hain,
   har jawab niyam se jaancha jaata hai. Prompt, model ya tool badalne ke baad chalao: score gira to kuch toota.
   Har sawaal asli model se jaata hai, isliye thoda kharcha/quota lagta hai.
4. Users ne 👎 diya ho to **"👎 wale sawaal"** se unka draft case lo, sahi jawab likho, `apps/api/evals/cases.json` mein jodo.
   Details: `apps/api/evals/README.md`.

GitHub pe har push pe **CI** (`.github/workflows/ci.yml`) tests chalata hai: backend tests ek khaali Postgres ke saath,
aur web ka type/lint check. Isme koi secret ya paid model nahi lagta.

### Natural voice for Voice mode (optional)

Without a key, Voice mode reads answers with the browser's own voice.

1. Make an account on fish.audio and create an API key there.
2. Pick a Hindi voice in its Voice Library and copy the voice's id.
3. Render → BSM-AI → **Environment**: `FISH_API_KEY` and `FISH_VOICE_ID`. Never put keys in chat or git.
4. `FISH_MODEL` is `s3-pro-free` unless set: free, but meant for testing (fair use). Set `s3-pro` (paid) for daily work.

The spoken sentences of each answer are sent to Fish Audio, company numbers included. For ElevenLabs set
`ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` instead; it is used when both keys are set.

### Langfuse (zaroorat ho to)

Langfuse har sawaal ko ek timeline mein dikhata hai: har model call (tokens, kharcha, time) aur har tool alag step.
👍/👎 aur hamari automatic jaanch bhi wahan "score" bankar jaati hai. Trace ka `run_id` wahi hai jo Run logs mein hai.

1. langfuse.com pe company ka account banao (Cloud, EU region), ek project banao, **Settings → API keys** se keys lo.
2. Render → BSM-AI → **Environment**: `LANGFUSE_SECRET_KEY`, aur `LANGFUSE_PROJECT_ID` (ya `LANGFUSE_PUBLIC_KEY`).
   US region ho to `LANGFUSE_HOST=https://us.cloud.langfuse.com`. Keys chat ya git mein kabhi mat daalo.
3. `LANGFUSE_SEND_TEXT` default band hai: sawaal, jawab aur sheet ka data Langfuse nahi jaata, sirf step ke naam,
   time, tokens aur kharcha. Testing ke liye `1` karo (email/phone chhupa ke text jaata hai); asli staff ke time band rakho.
4. Ek sawaal puchho, 1-2 minute mein Langfuse → **Tracing** mein dikhna chahiye. Na dikhe to Render Logs mein
   `LANGFUSE-FAIL` dhoondho (galat key ya region).

## 7. Claude ki skills (Excel/Word/PDF, code, internet)

Render mein `ANTHROPIC_API_KEY` lagte hi, jab Claude jawab de raha ho, ye teen cheezein chalu ho jaati hain:

- **File banana:** Excel, Word, PowerPoint, PDF. Jawab ke neeche download button aata hai; file sirf usi
  chat wala login download kar sakta hai.
- **Code chalana:** bade hisaab, data ki safai, chart (Anthropic ke sandbox mein Python).
- **Internet search aur web page padhna:** bazaar rate, khabar. Search mein company ke numbers ya party ke
  naam nahi bheje jaate (Claude ko ye niyam diya gaya hai).

Band karna ho to Render mein: `CLAUDE_CODE_EXEC=0` (file + code band) ya `CLAUDE_WEB_SEARCH=0` (internet band).
Gemini/Groq jawab de rahe hon to ye teeno nahi chalte.

Kharcha: tokens pehle jaisa; har internet search ka alag (`WEB_SEARCH_USD`, default $0.01) Usage page mein
judta hai; code chalane ke har mahine kaafi ghante free milte hain.

## 8. Sheet mein badlaav (AI se Google Sheet badalna)

Chat mein bolo, jaise "Master Scoring mein Asha ka score 82 kar do". AI pehle sheet padhta hai, upar steps
dikhte hain (kaunsi sheet, kaunse column, kaunsi rows), phir ek card aata hai: har cell ka **pehle** aur
**baad**. "Haan, badlo" dabane par hi sheet mein likha jaata hai.

- **Kaun badal sakta hai:** sirf wo jo "Sign in with Google" se aaya hai **aur** Connectors page pe apni
  Google Drive jod chuka hai. Password login wale ko card nahi aata, sirf "Sheet badalne ke liye Google se
  login karo" dikhta hai.
- **Dhyan:** likhne ka kaam robot (service) account karta hai, us insaan ka apna account nahi. Isliye
  Google mein kisi sheet pe "sirf View" sharing ho tab bhi wo badal sakta hai. **Shared folder mein sirf
  wahi sheets rakho jinhe app ke log badal sakte hain.**
- Ek baar mein zyada se zyada 50 rows. Card 15 minute tak chalta hai; tab tak sheet kisi ne badal di to
  kuch nahi likha jaata, naya card banta hai.
- **Undo:** jawab ke neeche "Undo" button, aur sidebar mein **Sheet changes** page (apne badlaav; admin ko
  sabke). Undo tabhi hota hai jab beech mein kisi ne wahi cell na badla ho.
- Reports aur scheduled runs kabhi sheet nahi badalte.

## 9. Chrome control (BSM AI aapke Chrome mein)

Koi naya Render/Vercel setting nahi chahiye. Push ke baad:

1. Admin: Connectors page → **Chrome** card → **Chrome control** switch on. (Default band hai.)
2. Har insaan (Google se login karke): card pe **Extension download karo** → zip kholo → Chrome mein
   `chrome://extensions` → **Developer mode** on → **Load unpacked** → wo folder.
3. **Chrome jodo** → key copy → extension popup (puzzle icon → BSM AI) mein paste → **Save karke jodo**.
   Popup mein "Juda hua" aaye to tayyar. Server badla ho to popup mein Server ka address badlo.
4. Chat mein Claude model chuno aur bolo, jaise "IndiaMART pe aaj ki leads padh ke batao".
   Pehle approval card aata hai (plan + sites), aur har Send/Submit/Pay/Delete/Save se pehle alag card.

Rokna: chalte tab ki upar wali neeli patti ka **Stop**, ya popup ka Stop. Key hatani ho to card pe **Remove**.

Extension badlo to `apps/chrome_extension` mein `node make-zip.js` chalao (website ki zip naya banti hai);
CI ka test purani zip pakad leta hai.

## Check list

- [ ] Login ke bina koi page data nahi dikhata (seedha URL kholo, login pe bhejna chahiye).
- [ ] Ek sawaal puchho; steps mein model "Claude Opus 5.6" dikhe, "Demo" nahi.
- [ ] Usage & budget page pe kharcha aata hai.
- [ ] Render restart ke baad bhi purani chats dikhti hain (database sahi juda hai).
- [ ] "Purchase policy mein approval limit kya hai?" puchho; steps mein documents search ke result aayein.
- [ ] Plugins page pe Google Drive "juda hai"; FMS sheet jodne ke baad FMS Bot se "kaunse tasks pending hain?" puchho.
- [ ] "Sign in with Google" se login; neeche account menu mein apna email dikhe. Apni Drive ki ek sheet ka naam leke total poochho.
- [ ] Gmail (bahar wale) account se login try karo: "not allowed" aana chahiye.
- [ ] Google login + Drive jod ke ek test sheet mein ek cell badlwao: card mein pehle/baad dikhe, "Haan, badlo" ke baad sheet mein value aaye, phir Sheet changes page se Undo karo.
- [ ] `/api/health` shows `"sql_guard": "login"`.
- [ ] Sign in as someone who has only Chat: FMS and Connectors are not in the menu, and a question about company numbers is refused.

## Dhyan rakho

- **Data:** warehouse abhi sample data hai. Asli ERP data aane tak ye demo hi hai.
- **WhatsApp:** abhi sach mein message nahi jaata, sirf outbox table mein save hota hai.
- **Ek hi instance:** approvals ka intezaar server ki memory mein hota hai, isliye Render pe instances 1 hi rakho (auto-scaling band).
- **Taking someone out:** Access page → **Disable**. They are signed out at once. To sign everyone out, change `APP_SECRET` (everyone then signs in with Google again).
- **Backup:** Render dashboard → bsm-db mein backup/recovery ki setting dekh ke on rakho.
- **Kharcha:** Render Starter (backend) + Postgres aur Vercel Pro, LLM ke ₹2 lakh se alag hai. Current price dono ki site pe dekh lo.
