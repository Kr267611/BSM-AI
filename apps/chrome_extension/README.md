# BSM AI Chrome extension

BSM AI ka chat Chrome ke side panel mein, Claude in Chrome jaisa. Aap jis tab pe ho, BSM AI usi pe kaam karta hai (approval ke baad).

## Lagana (ek baar)

1. BSM AI website → **Connectors** → **Chrome** → "Extension download karo" (zip). Zip ko kisi folder mein kholo.
2. Chrome mein `chrome://extensions` kholo → upar right **Developer mode** on → **Load unpacked** → wo folder chuno.
3. BSM AI website pe normal tab mein ek baar login karo.
4. Toolbar mein **B** icon (ya puzzle icon → BSM AI) dabao: right side mein chat khulega.
5. Panel mein ⚙ → Connectors page se **Chrome jodo** wali key paste karo → **Save karke jodo**. Upar "Juda hua" dikhe to tayyar.
   Admin ka "Chrome control" switch on hona chahiye.

## Chalana

- Kisi bhi page pe panel kholo aur poochho, jaise "is page pe kya likha hai" ya "is form mein party ka naam bharo".
- Approval card pe site dikhegi; approve karne ke baad BSM AI usi khule tab mein kaam karta hai.
- Panel mein login na dikhe to website pe normal tab mein login karke panel ka ⟳ dabao.

Microsoft Edge mein bhi `edge://extensions` se isi tarah lagta hai.

## Suraksha

- AI sirf session ka tab chalata hai: aapka khula tab (jab panel se poocha aur uski site approve ki), warna apna "BSM AI" tab.
- Bank, payment ya account page khula ho to uska address BSM AI ko bheja hi nahi jaata.
- Har sawaal pe pehle approval card (plan + sites); har Send/Submit/Pay/Delete/Save se pehle alag card.
- Password, OTP, PIN, card number ke field mein kabhi type nahi karta.
- BSM AI site, Google account pages, bank aur payment sites pe kaam nahi karta.
- Page pe upar ki neeli patti ya panel ka **Stop** turant rokta hai.

## Tests

`node --test tests/lib.test.js`
