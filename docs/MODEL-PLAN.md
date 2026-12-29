# Multi-model plan aur ₹2 lakh LLM budget

## Idea

Har sawaal ek hi orchestrator se guzarta hai. Orchestrator pehle **router** chalata hai (sawaal ka type pehchanna), phir us type ke **tier** ka pehla chalu model jawab deta hai. Model badalne ke liye agent ka code nahi badalta: har provider ek chhoti file hai (`apps/api/app/llm/*_provider.py`) jo ek hi neutral format bolti hai.

```
sawaal ──> router (sasta model ya rules) ──> tier ──> model ──> tools (SQL, docs, WhatsApp) ──> jawab
```

## Tiers

| Tier | Kaam | Pehli pasand | Backup |
|---|---|---|---|
| fast | Routing, normal baat-cheet | Claude Haiku 5.5 | Gemini Flash, Claude Sonnet 5.6 |
| main | Data (SQL), documents, actions | **Claude Opus 5.6** | Claude Sonnet 5.6, Claude Opus 5.5, Claude Sonnet 5.5, xAI Grok, OpenAI GPT, Gemini |
| power | Mushkil analysis, verify/compare | **Claude Opus 5.6** (high effort) | Claude Opus 5.5, xAI Grok, Claude Sonnet 5.6, Claude Sonnet 5.5, OpenAI, Gemini |

Default routing: chat → fast, data/docs/action → main, mushkil → power. Models page se badal sakte ho. Chat screen pe koi model khud chuno to us chat ke liye router skip hota hai, isse ek hi sawaal alag models pe chala ke jawab compare kar sakte ho.

## Prices (USD per 1M tokens)

| Model | Input | Output | Cache read |
|---|---|---|---|
| Claude Opus 5.6 / 5.5 | 4.00 | 20.00 | 0.20 |
| Claude Sonnet 5.6 / 5.5 | 2.00 | 10.00 | 0.10 |
| Claude Haiku 5.5 | 0.10 | 0.50 | — |
| xAI Grok (`grok-4.7`) | 2.00 | 6.00 | 0.50 |
| OpenAI / Gemini | `.env` mein bharo | | |

Claude ke price Anthropic ki list price hain. Grok ka price xAI ki docs se (11 Dec 2026, 200k tokens se chhote prompt). OpenAI aur Gemini ke model ID aur price jaldi badalte hain, isliye `.env` mein rakhe hain: provider ki pricing page dekh ke bharo.

## Budget ka hisaab

- ₹2,00,000 / 12 mahine ≈ **₹16,000 har mahine** (≈ $180 @ ₹88).
- Ek data sawaal (4 steps, **Opus 5.6**, caching ke saath) ≈ **₹6–12**. Sonnet 5.6 pe ≈ ₹3–6. Router call (Haiku) ≈ ₹0.01.
- 50 sawaal roz × 30 = 1,500 sawaal/mahina, Opus 5.6 main pe ≈ **₹9,000–18,000/mahina**. Ye ₹16,000 ke mahine ke plan ke kareeb hai.
- Agar Usage page pe kharcha plan se zyada dikhe: Models page pe "Data ke sawaal" ko Sonnet pe karne ke liye dono Opus (5.6 aur 5.5) ko band karo (ya main tier ka order badlo). Isse kharcha lagbhag aadha ho jaata hai.

Ye andaza hai. Asli number **Usage & budget** page pe dikhta hai, kyunki har model call ka token aur kharcha `usage` table mein likha jaata hai.

## Kharcha kam rakhne ke tareeke (code mein already hain)

1. **Prompt caching** (Claude): tools + system prompt + history cache hote hain; dobara padhne pe input ka ~5% price. Cache
   tabhi chalta hai jab request ki shuruaat pichli request jaisi hi ho, isliye sync ka time, khula Chrome tab aur attached
   sheets system prompt mein nahi, sawaal ya result ke saath jaate hain (ARCHITECTURE.md, section 7). Andaza (code ka
   simulation, asli bill nahi): 15 synced sheets, ek ghante mein 8 data sawaal Opus 5.6 pe pehle ₹125, ab ₹62.
2. **Model ko capped data**: SQL result ki sirf 40 rows model ko jaati hain; poori table UI ko. Totals ke liye SQL mein SUM/COUNT.
3. **Router**: chhote sawaal aur routing Haiku pe; baaki Opus 5.6 pe.
4. **Effort**: chat pe `low`, normal pe `medium`, mushkil pe `high`.
   **Purani baatein chhoti**: break ke baad (cache khatam hone par), ya bahut lambi chat mein, purane tool results chhote ho jaate hain.
   Naye topic ke liye nayi chat sabse sasti hai.
5. **Paise ki koi rok nahi** (company ka faisla, 29 Dec 2026): `MONTHLY_BUDGET_INR` sirf Usage page pe tulna ke liye hai, uske paar
   bhi AI jawab deta rehta hai. Ek sawaal 40 steps ya 30 minute pe ruk ke poochta hai ("continue" likho to aage badhta hai),
   taaki AI gol-gol na ghoomta rahe.

## Safety

- SQL read-only connection pe chalti hai (SELECT/WITH only, row limit).
- WhatsApp aur sheet write se pehle approval card. Scheduled reports kabhi write action nahi karte.
- Opus/Sonnet 5.6 aur 5.5 pe server-side fallback chalu hai: agar model kisi request ko mana kare to API khud backup model pe chala deta hai, aur step trace mein dikhta hai.
