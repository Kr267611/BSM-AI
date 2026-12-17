# BSM Connector (office PC ke liye)

Ye chhota program office ke computer pe chalta hai. Isse BSM AI chat me poochh sakte ho:
"Accounts folder me April ki sales file padho", "Dispatch me aaj kaunsi files aayi".

- PC khud BSM AI se judta hai. Router me koi port kholna nahi padta.
- BSM AI sirf wahi folders dekh sakta hai jo `config.toml` me likhe hain, aur unhe sirf padh sakta hai.
- Koi kaam (task) tabhi chalta hai jab wo `config.toml` me likha ho aur chat me approval card pe "Approve" dabaya jaaye.
- Ye sirf Claude model pe chalta hai. Free models pe office PC band rehta hai.
- Har request `connector.log` me likhi jaati hai.

## Apna PC jodo (har staff member, 5 minute)

**Sabse aasaan: BSM AI app.** Connectors page pe **BSM AI app download karo** dabao, install karo, **Is PC ko jodo**
dabao. Python ya key ki zaroorat nahi. Details: `apps/desktop/README.md`. Neeche wala tareeka bina app ke hai.

Isse BSM AI aapke chat se **sirf aapke** PC ki screen dekh aur chala sakta hai (har sawaal pe approval card ke baad).
Admin ko pehle Connectors page pe **Computer control** on karna hota hai.

1. **Python 3.11 ya naya** install karo: https://www.python.org/downloads/ . Install ke time "Add python.exe to PATH" tick karo.
2. BSM AI mein apne Google login se **Connectors** page kholo, **Computer control** card mein **Mera PC jodo** dabao.
   Ek key dikhegi (`bsmpc_...`). Ye **sirf ek baar** dikhti hai: copy kar lo.
3. Wahin se **connector zip** download karo aur unzip karo, jaise `C:\BSM\bsm-pc-connector`.
4. `start-connector.bat` pe double-click karo. Pehli baar wo zaroori cheezein install karega, phir key maangega:
   key paste karo (right-click = paste) aur Enter. "BSM AI se jud gaye" dikhe to ho gaya.
5. Chat mein poochho, jaise "Mere PC pe Notepad kholo aur 'test' likho". Approval card pe Approve dabao.
   Mouse hilate hi BSM AI ruk jaata hai. Password ya OTP wo kabhi type nahi karta.

Folders padhwane hon to `config.toml` mein `[folders]` ke neeche likho (neeche wala tareeka dekho).

## Company PC lagana (admin, ek baar, 10 minute)

1. **Python 3.11 ya naya** install karo: https://www.python.org/downloads/ . Install ke time "Add python.exe to PATH" tick karo.
2. Ye poora `pc_connector` folder PC pe copy karo, jaise `C:\BSM\pc_connector`.
3. BSM AI me admin login se **Connectors** page kholo, **Add office PC** dabao, naam do (jaise "Accounts PC").
   Ek key dikhegi (`bsmpc_...`). Ye **sirf ek baar** dikhti hai: copy kar lo.
4. `config.example.toml` ko copy karke naam `config.toml` rakho. Notepad me kholo:
   - `key = "..."` me wo key daalo.
   - `[folders]` me wo folders likho jo AI dekh sake.
5. `start-connector.bat` pe double-click karo. Pehli baar wo zaroori cheezein install karega.
   "BSM AI se jud gaye" dikhe to ho gaya. Connectors page pe PC **Online** dikhega.

## PC on hote hi apne aap chalu (Task Scheduler)

1. Start me "Task Scheduler" kholo, **Create Task** dabao.
2. **General:** naam "BSM Connector". "Run whether user is logged on or not" chuno.
3. **Triggers:** New, "At startup".
4. **Actions:** New, "Start a program", Program: `C:\BSM\pc_connector\start-connector.bat`,
   "Start in": `C:\BSM\pc_connector`.
5. **Settings:** "If the task fails, restart every 1 minute" on karo. OK dabao.

## Screen control (mouse aur keyboard): shuru me band

Chalu karne pe BSM AI is PC ki screen dekh sakta hai aur mouse/keyboard chala sakta hai, jaise ERP kholna,
report nikaalna, Excel me export karna. Do switch dono chalu hone chahiye:

1. Is PC ki `config.toml` me ye jodo, phir BSM Connector band karke dobara chalu karo:
   ```toml
   [screen]
   enabled = true
   ```
2. Connectors page pe is PC ke card me admin **Screen control** switch chalu kare.

Chat me kaise chalta hai:
- Sirf Claude model pe. AI pehle plan batata hai, aur **ek approval** ke baad us sawaal ke liye screen chalata hai.
- Chat me screen ki taaza photo dikhti hai. **Stop** dabao to ruk jaata hai.
- PC pe baitha koi bhi mouse hilaye to AI us sawaal ke liye ruk jaata hai (sirf dekh sakta hai, chala nahi sakta).
- Ek sawaal me 50 kadam, 15 minute aur ₹150 tak (har kadam me screenshot jaata hai, isliye kharcha zyada hai).

Niyam (AI ko bataye gaye hain, par ye taala nahi hai, isliye chalte waqt nazar rakho):
- Password, OTP ya PIN AI type nahi karega: login aap khud karo.
- Save, Submit, Delete ya koi entry se pehle AI ruk ke poochhega. Abhi ka kaam: dekhna, report kholna, export.
- Is PC pe alag Windows user rakho jisme sirf zaroori programs hon, aur koi password save na ho.

Sirf main screen chalti hai (doosri monitor nahi).

## Band ya hatana

- Thodi der ke liye: Connectors page pe us PC ka switch band karo.
- Hamesha ke liye: Connectors page pe **Remove**. Key turant bekaar ho jaati hai aur connector band ho jaata hai.
- Key kho gayi ya leak ho gayi: Remove karo, phir naya "Add office PC" karke nayi key lo.

## Dikkat aaye to

| Dikhe | Matlab |
|---|---|
| "key nahi maani" | Key galat hai ya PC hata diya gaya. Nayi key lo. |
| "tak nahi pahunche" | Internet nahi hai. Connector khud dobara koshish karta rahega. |
| "doosra connector jud gaya" | Ek hi key do PC pe lagi hai. Har PC ki alag key lo. |
| Chat me "Office PC offline hai" | Is PC pe connector band hai. `start-connector.bat` chalao. |

## Developers ke liye

Tests: `uv run --no-project --with websockets --with openpyxl --with pypdf --with pytest pytest -q tests`
(Is folder se.) Server side: `apps/api/app/office_pc.py`.
