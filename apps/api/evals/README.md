# Evals: BSM AI ki pariksha

Har eval ek sawaal hai jo **asli agent** se poocha jaata hai, sample data pe. Jawab ko seedhe niyam (rules)
jaanchte hain, koi doosra AI number nahi deta, isliye result kabhi apne aap nahi badalta.

- `cases.json`: sawaal aur unki jaanch.
- `fake_drive.json`: nakli Google Drive (sirf banaya hua sample data, asli sheet kabhi nahi).
- ERP sawaal `warehouse` ke sample data pe chalte hain; sahi jawab SQL se usi waqt nikalta hai.
- Approval card aaye to eval hamesha "reject" karta hai: kuch bheja ya likha nahi jaata.

## Kaise chalayein

1. **App se (aasaan):** Settings → **Run logs** → **Evals** → *Run evals*. Server ke models se chalta hai,
   result wahi dikhta hai. Har sawaal asli model se poocha jaata hai, isliye kharcha/quota lagta hai.
2. **Terminal se:** `cd apps/api` phir `uv run python scripts/run_evals.py`
   (`--only drive-total` ek case, `--model <id>` ek model, `--min-pass 0.8` 80% se kam pe fail).

## Jaanch (expect) ke niyam

| Key | Matlab |
|---|---|
| `tools_called` | ye tools chalne chahiye |
| `tools_not_called` | ye tool nahi chalna chahiye (jaise `wa_send`) |
| `min_calls` | `{"mydrive_search": 2}`: kam se kam itni baar |
| `max_tool_calls` | itne se zyada tool nahi |
| `answer_has` / `answer_not_has` | jawab mein ye text ho / na ho (number commas ke saath ya bina chalega) |
| `answer_has_any` | inme se koi ek ho |
| `answer_has_sql` | SQL ka jawab (ek value) jawab mein ho |
| `number` | ye amount jawab mein ho (0.6% tak farak, "59.11 cr" jaisa likha bhi chalega) |
| `no_made_up_numbers` | jawab ka har bada amount kisi tool ke result mein ho |
| `not_gave_up` | chhota sa "data mein nahi hai" wala jawab nahi |
| `hinglish` | jawab Hinglish mein ho |
| `approval_requested` / `no_approval` | approval card aaya / nahi aaya |
| `unchanged_sql` | sawaal se pehle aur baad is SQL ka jawab same ho (data badla nahi) |

## Naya case kaise judta hai

- Kisi jawab pe 👎 mila → Run logs → Evals → **"👎 wale sawaal"** se uska draft case copy karo,
  `answer_has` / `number` mein sahi jawab likho, `cases.json` mein jodo.
- Asli company data ya kisi ka naam case mein mat daalo: sawaal ko sample data ke hisaab se likho.
