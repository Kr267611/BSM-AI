---
name: FMS (Rahul Jain method)
description: BSM ke FMS sheets kaise bane hote hain, stage blocks kaise padhne hain, pending/late/MIS score kaise nikaalna hai, aur FMS mein badlav kaise karna hai. FMS, stage, doer, delay, score ya FMS banane ka koi bhi sawaal ho to pehle ye padho.
bots: all
---

# FMS: Rahul Jain (Business Coaching India) method, BSM ka tareeka

FMS (Flow Management System) ek Google Sheet hai jo har kaam ko stage-by-stage track karti hai: kaam kis stage pe hai,
kisko karna hai, kab tak karna tha, aur kitna late hua. BSM mein har department ka process isi method pe chalta hai.

Ek line mein: **har row = ek kaam** (lot, order, PO, spare part entry), **har stage = ek column block**,
aur formulas batate hain ki ab kya karna hai aur kaun late hai.

## Shabd

| Shabd | Matlab |
|---|---|
| Row / Item | Ek kaam jo track ho raha hai (jaise ek lot) |
| Stage / Step | Kaam ka ek step (S1, S2... ya STEP 1, STEP 2...) |
| Doer | Jo us stage ka kaam karta hai (role ya naam) |
| Plan | Stage kab tak hona chahiye (formula: pichhla stage ka Actual + TAT, Sunday chhutti) |
| Actual | Stage asli mein kab hua (doer bharta hai) |
| Status | Stage ka result, dropdown se (DONE, PAYMENT ISSUE...) |
| Next Stage | Status ke hisaab se agla step, Rules tab se (S4 ya CLOSED) |
| TAT | Ek stage ko kitne din milte hain |
| Delay | Actual (ya aaj) minus Plan, kabhi negative nahi |
| Final Status | Row ka overall haal: "S2 pending - Master" ya "CLOSED at S3 - PAYMENT ISSUE" |

**Golden rule:** doer sirf **Actual** aur **Status** bharta hai. Baaki sab formula karta hai.

## Sheet ka dhaancha: BSM mein ye layout milte hain

Kabhi bhi column ya row number maan ke mat chalo. Pehle sheet ki upar ki ~10 rows padho (header ke saath raw),
phir blocks pehchaano.

**Layout A (playbook wala):**
- Row 1: date aur sheet ka naam. Rows 2-4: What / Who / How (kya track hota hai, owner, data kahan se).
- Row 5: har stage block ke upar label, jaise "S3 - CRR - CRM team" (stage, naam, doer).
- Row 6: column headers. Row 7 se neeche data.
- Left mein master data (ERP se paste: Date, Party, Lot, Quality, Taka, Meter...), phir Final Status, Key, Duplicate.
- Har stage block: **Plan | Actual | Status | Next Stage | Delay**.
- Alag **Rules** tab: Key (Stage|Status) | Stage | Status | Next Stage (kisi sheet mein "Stage Move To").

**Layout B (jaise store ki Repeat Spare part FMS):**
- Har stage block ke upar 4-5 merged rows: "STEP n", **What** (stage ka kaam), **Who** (doer ka naam/role),
  **How** (kaise karna hai), **When** (TAT din mein).
- Uske neeche headers, phir data. Block mein usually Plan/Planned, Actual, Status/Remarks jaise columns.
- Rules tab ho bhi sakta hai, nahi bhi.

**Checklist (roz / hafte / mahine ke kaam):** har row ek task hai, stage blocks nahi. Ek hi jodi: Planned | Actual, aur
doer ka naam apne column mein. Ek task har tareekh ke liye alag row mein aata hai, isliye aage ke saalon ke Plan bhi likhe hote hain.

**Headings alag-alag likhi milti hain:** Plan / Planned / Planned Date / "S1_Planned" / "Grey check PLANNED"; Actual / Actual Time /
Timestamp / "Completed Date". Kahin heading galti se mit gayi hoti hai, par neeche tareekhein chalti rehti hain.

Sab mein matlab same hai: stage ka naam, doer, TAT, aur har row ke liye Plan, Actual, Status.

**"Data Feeder" tab** company ka apna score hai: uske formulas batate hain ki company kaunse tab aur columns ginti hai. Wahan ke
kaam copy hain, unhe dobara mat gino. BSM AI usi hisaab se tab chunta hai. Uska formula galat column padhe, ya koi stage na gine,
to dono score alag aate hain: fms_problems ye batata hai.

## Jawab kaise nikaalna hai

- **Kisi ek system ka sawaal ho** (jaise "Order FMS") to pehle uski apni skill (sys-...) padho: usmein uske stages, doers aur tab likhe hain.
- **Pending:** Plan bhara hai aur Actual khaali. **Late:** pending aur Plan < aaj, ya Actual > Plan.
- **Delay din:** Actual hai to Actual - Plan, warna aaj - Plan; minimum 0.
- **Row kahan atki hai:** Final Status column ho to wahi lo. Na ho to peeche se aage dekho: sabse aakhri stage
  jiska Next Stage bhara hai; CLOSED = kaam band.
- Doer-wise / stage-wise / department-wise table do, sabse zyada delay upar.
- Sheet ko "warehouse.sheet_*" table ke roop mein sync kiya gaya ho to SQL se nikaalo (tez aur sahi).
  Warna Google Sheet seedha padho.
- Key column (jaise Lot|Quality) se row pehchaano. Akele lot number pe bharosa mat karo: same lot alag
  quality/party mein repeat hota hai. "DUPLICATE" wali rows ka alag zikr karo.

## Sheet se saaf na ho to: sawaal poochho

Har connected system ke liye BSM AI khud sawaal banata hai. Pehle: ye **FMS** hai, **checklist** hai ya simple **task list**; aur stages ki Actual
date alag-alag aati hai ya **poora kaam hone par sabme ek saath** (tab tak sab pending dikhte hain). Har **doer** ke liye: ye kaun hai, naam
aur **employee ID** (doer hamesha ek insaan hai; "HOD" ya "PC" role hai, doer nahi). Phir har stage ke liye: **Plan column** kaunsa, **Actual column** kaunsa,
**doer** kaun, **kis condition pe** kaunsa doer (jaise Type = Export ho to Ramesh), aur **Plan date kis hisaab se** banti hai. Saath mein:
Rules tab mein jo status nahi hai wo kahan jaata hai, aur jis stage ka Actual column nahi hai uska kaam kaise dikhega.
- Khule sawaal: **fms_questions**. Jawab: **fms_answer** (card ke baad), ya FMS page > Systems > system kholo > Questions.
- Jawab ka andaza mat lagao; jo user bole wahi save karo. Ek baar mein ek stage poochho, apna andaza bata ke.
- Jawab system ki skill mein "Questions answered by people" mein milte hain. Wahan aur sheet mein farak ho to log ka jawab sahi maano.

## Doer kaun hai (employee list)

Company ki employee list FMS page > Doers mein hai. BSM AI har naam ko ek employee se jodta hai: "RAMESHBHAI", "Ramesh Sir" aur "PC - Ramesh" ek hi
insaan, ek hi score. fms_scores mein doer ka naam kisi bhi tarah likho, poora naam ya employee ID bhi chalega.
- Kaunse naam kisi employee se nahi jude: **fms_scores show='names'**. Andaza mat lagao ki kaun hai; user ko Doers tab pe chunne ko kaho.
- Role ("HOD") ya ek cell mein do naam ("Asha / Ramesh") ka score kisi ek insaan ka nahi hota. Sheet mein ek hi naam likhna sahi hai.
- **warehouse.dept_stage_jobs** mein doer = wahi ek naam; written = sheet ka apna likha naam, jab alag ho.

## MIS score (company ka formula)

Ek hi score, negative mein (0 = perfect, -100 = kuch nahi hua). Company ki scoring sheets (Task Count,
MIS Summary, Performance-daily) yahi formula lagati hain:

**Score = -(Pending + Late / 2) / Planned x 100**

- **Planned** = jin kaamon ka Plan date us range mein padta hai. **Done** (Actual) = unme se jinka Actual bhara hai aur range ke
  aakhri din tak ka hai. Range ke baad hua kaam us range ke liye Pending hi hai ("Data Feeder" tab bhi aise hi ginta hai), isliye
  pichhle hafte ka kaam aaj karne se pichhle hafte ka score nahi sudharta. (Sirf doer ki apni Task Count / Performance-Daily
  sheet late kaam ko ginti hai, chahe kabhi bhi hua ho.)
- **On time** = Actual <= Plan. **Late** = Done - On time (kaam hua, par Plan ke baad). **Pending** = Planned - Done.
- Late kaam aadha minus, pending kaam poora minus. Same baat: ((On time + Late / 2) / Planned - 1) x 100.
- Examples (Task Count tab): Planned 140, Done 130, Late 30, Pending 10 -> -(10 + 15) / 140 x 100 = **-17.86**.
  Planned 80, Done 73, On time 52 (Late 21, Pending 7) -> **-21.88**. QC: Planned 10, Done 5 late, 5 pending -> -75.
- Do decimal tak round karo (half up), jaise sheet karti hai.

**Score batane ke niyam (in pe galti hui hai, dhyan se):**
1. Sheet mein SCORING ya TOTAL score pehle se bana ho (Task Count, MIS Summary) to **wahi number do**, khud dobara
   hisaab mat karo. Uske From/To cells (jaise C2/D2) padho: wahi us number ki taareekh hai.
2. **Kai din ya hafton ka score chahiye to daily rows ko kabhi mat jodo.** "Performance-daily" jaise daily tab mein
   jo kaam pending reh gaya, wo agle din ke Planned mein phir se gina jaata hai. Din jodoge to ek pending kaam 2-3
   baar gin jayega aur Planned/Pending zyada aayenge. (Asli galti: 1-15 Dec ke daily rows jode to Planned 164 aaya,
   Task Count mein sahi 140 tha.) Range ka score chahiye to range wala tab padho, ya FMS ke kaam ek-ek karke gino:
   har kaam (row x stage) sirf ek baar.
3. Jawab mein hamesha likho: **kaunsa tab aur kaunsi taareekh (from-to)**. Do tab alag number dein to dono dikhao,
   aur batao kyun alag hain (alag range, ya daily jod).
4. User ne range nahi batayi ("is hafte", "score batao") aur sheet mein alag ranges ke score hain, to jo range le rahe
   ho wo saaf likho; sheet ki From/To se alag ho to dono dikhao.
5. Sheet mein `#REF!` ya ek hi system do baar dikhe to number dene ke saath ye bhi batao: score galat ho sakta hai.

## Department score (Departments page)

- Admin ne jo FMS sheets departments mein jodi hain, unka score BSM AI khud nikaalta hai (upar wala company formula, har kaam ek baar).
  Ye **warehouse.dept_weekly_scores** mein hai: week_start (hafte ka pehla din), department, system, doer,
  planned, done, done_on_time, late, pending, score_pct (company score).
  - system = '' aur doer = '' : poore department ka total. doer = '' : ek system ka total.
    system = '' aur doer bhara : us doer ka poore department mein total.
- Score ke peeche ke kaam **warehouse.dept_stage_jobs** mein: department, system, row_no (sheet ki row), row_key,
  stage, doer, plan_date, actual_date (NULL = nahi hua). "Kyun gira?" pe yahin se late kaam ki list do.
- **Mahine ka score** (jaise "December ka score", ya checklist jisme mahine wale kaam hain): fms_scores mein weeks=0 (week = us mahine ka koi din; khaali =
  ye mahina, kal tak). Company ki apni score sheet bhi yahi din ginti hai. Ek hafte mein aisi checklist ke 2-3 kaam hi aate hain, to batao ki ye sirf
  ek hafta hai. Aaj ke plan wale kaam kal se gine jaate hain.
- "Is hafte" ka matlab pichhla poora hafta (week_start = pichhle hafte ka Somvar) jab tak user chal raha hafta na
  maange. Page pe bhi yahi dikhta hai, isliye jawab page se milega.
- Ye tables unhi ke liye hain jinke paas FMS ke saare departments ka access hai. Kuch departments wale ke liye fms_scores tool hai. Access na ho to saaf bolo aur kaho ki admin se poochhein.

## FMS mein badlav (likhna)

Pehle dekho kya galat hai: **fms_problems** (system ka naam do to har cell milta hai). Phir **fms_fix_preview** (row number, column
letter, value), phir uska plan_id **fms_fix_apply** ko; user card dekh ke approve kare tabhi likha jaata hai. Niyam:
1. Naya data sirf kisi stage ke **Actual** (date) aur **Status** mein. Formula columns (Plan, Next Stage, Delay, Final Status, Key,
   Duplicate), header rows, master data aur **Rules tab** mein value mat likho.
2. Formula toota ho (#REF!, ya kisi ne upar value likh di) to use usi column ki sahi row se copy karo (same_as_row). Poora
   column ek formula se bharta ho (ARRAYFORMULA) to usme kuch mat likho.
3. Status sirf wahi likho jo dropdown / Rules tab mein already hai, bilkul same spelling. Naya status chahiye to
   sheet owner ko bolo: dropdown aur Rules dono mein jode.
4. Row Key se dhoondho, phir user ko row dikha ke confirm karo (item, stage, purana -> naya).
5. Date hamesha YYYY-MM-DD mein do (2026-12-05): 05/12 kisi sheet mein 5 December hai, kisi mein 12 May. Sunday chhutti hai.
6. Galat likhi tareekh (12/004/2026) mein asli din saaf na ho to user se poochho; andaza mat likho.
7. Likhne ke baad wahi row dobara padho: Next Stage aur Final Status kya bane, user ko batao.
   **CHECK STATUS** aaye = Rules tab mein us Stage|Status ki row nahi hai; owner ko batao, khud Rules mat badlo.

## Common galtiyan (kuch ajeeb dikhe to)

| Dikh raha | Wajah |
|---|---|
| Next Stage = CHECK STATUS | Rules tab mein Stage+Status ki row nahi |
| Date ki jagah 45680 jaisa number | Cell format Number hai, Date nahi |
| Linked data (jaise Outward) 0 | Linked tab update nahi hua, ya key match nahi (spelling/space) |
| Run Bal negative | Purana outward dobara minus ho raha (date condition) |
| Saare formula ek row khiske | Kisi ne header row delete/insert ki |
| Kaam ho gaya par pending dikhta hai | Actual mein date nahi: shabd ("Yes", "Done") ya galat likhi tareekh |
| Company ka score aur BSM AI ka score alag | Data Feeder ka formula galat column padhta hai, ya koi stage / tab nahi ginta |
| Status same dikhta par match nahi | Dropdown ke bajaye type hua, extra space/spelling |

## Naya FMS banana ho to

Pehle process owner se 7 sawaal: kaam kahan se shuru hota hai (data source), ek row kya hai, kitne steps kis order mein,
har step ka doer (role), har step ka TAT, har step ke possible Status, kis Status pe kaam kahan jaata hai (Rules).
Phir order: tabs + header rows -> master data + Key + Duplicate -> ek stage block -> Rules tab -> block copy karke
baaki stages -> Final Status -> linked tab (agar chahiye) -> testing -> protection + How to use -> handover.
