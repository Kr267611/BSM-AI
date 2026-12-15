# BSM AI Chrome extension

BSM AI ko aapke apne Chrome mein site kholne, padhne, click aur type karne deta hai.

## Lagana (ek baar)

1. BSM AI website → **Connectors** → **Chrome** → "Extension download karo" (zip). Zip ko kisi folder mein kholo.
2. Chrome mein `chrome://extensions` kholo → upar right **Developer mode** on → **Load unpacked** → wo folder chuno.
3. Connectors page pe **Chrome jodo** → key copy karo → extension ka popup kholo (puzzle icon → BSM AI) → key paste → **Save karke jodo**.
4. Popup mein "Juda hua" dikhe to tayyar. Admin ka "Chrome control" switch on hona chahiye.

Microsoft Edge mein bhi `edge://extensions` se isi tarah lagta hai.

## Suraksha

- AI sirf apne "BSM AI" tab group ke tab chalata hai; aapke baaki tabs nahi chhuta.
- Har sawaal pe pehle approval card (plan + sites); har Send/Submit/Pay/Delete/Save se pehle alag card.
- Password, OTP, PIN, card number ke field mein kabhi type nahi karta.
- BSM AI site, Google account pages, bank aur payment sites pe kaam nahi karta.
- Upar ki neeli patti ya popup ka **Stop** turant rokta hai.

## Tests

`node --test tests/lib.test.js`
