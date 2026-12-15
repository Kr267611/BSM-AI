# BSM Connector (office PC ke liye)

Ye chhota program office ke computer pe chalta hai. Isse BSM AI chat me poochh sakte ho:
"Accounts folder me April ki sales file padho", "Dispatch me aaj kaunsi files aayi".

- PC khud BSM AI se judta hai. Router me koi port kholna nahi padta.
- BSM AI sirf wahi folders dekh sakta hai jo `config.toml` me likhe hain, aur unhe sirf padh sakta hai.
- Koi kaam (task) tabhi chalta hai jab wo `config.toml` me likha ho aur chat me approval card pe "Approve" dabaya jaaye.
- Ye sirf Claude model pe chalta hai. Free models pe office PC band rehta hai.
- Har request `connector.log` me likhi jaati hai.

## Lagana (ek baar, 10 minute)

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
