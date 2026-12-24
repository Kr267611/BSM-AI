# Ctrl+M: ask by voice from anywhere

Date: 2026-12-24. Asked by the owner in chat: press Ctrl+M anywhere, a small voice panel opens, answers whatever is
asked, for example who is weak in one particular FMS. Approved in chat. Details marked "call" are the builder's.

## Today

- Voice mode covers the whole screen and opens only from the chat page.
- The Windows app opens it from anywhere with Ctrl+Shift+Space or "Hey BSM", in the big window.
- Asked for the weak doers of one system, the model gets a list that ranks all systems together, or one that does not
  leave out doers with very few jobs.

## What people get

1. **On the website, on every page:** Ctrl+M (or the round button in the corner; there is no Ctrl+M on a phone) opens a
   small panel and listens at once. The answer starts with 2-3 spoken sentences; the list is in the panel. Then it
   listens again. A text box is always there too, and has the cursor on a PC: the first typed
   letter ends the listening, and a typed question gets a written answer. Esc, Ctrl+M or the cross closes it and lets go of the
   microphone.
2. **In the Windows app, from any program:** Ctrl+M opens the same panel as a small window in the corner of the screen,
   above other windows. Ctrl+M belongs to BSM AI while the app runs (in PowerPoint and Word it would do something else),
   so the tray menu can switch it off. Ctrl+Shift+Space and "Hey BSM" stay as they are.
3. **Everything BSM AI knows,** not only FMS: it is the normal chat (default bot, same access, approval cards, budget,
   history). Speaking never approves anything; the card is in the panel.
4. **Weak doers of one system:** `fms_weak_spots` takes a system. Doers with fewer than 5 planned jobs are listed apart,
   not called weak.
5. **Misheard names:** the voice note tells the model that names may be spelt wrong, to use a name only when one clearly
   fits, and to ask "which one?" otherwise.

## Approaches considered

- **The existing chat and voice mode in a small frame (chosen).** One chat engine; every tool, bot rule and card works.
- **A separate voice agent (Fish Audio agents).** Brings its own model and knows nothing of our tools or access rules.
- **Shrinking the app's big window.** Would move the chat a person has open there.

## How

- `lib/talk.ts`: which key press counts, where the round button shows, when a reopened panel starts a new chat.
- `Chat` gets `corner`: the same chat without the page around it. `VoiceMode` gets `strip`: a line at the bottom of that
  chat in place of the question box, instead of the whole screen.
- `components/Talk.tsx`: `TalkPanel` (in the layout, so it stays open from page to page) and `TalkWindow` (page `/talk`,
  the Windows app's small window). The app calls `window.bsmTalk.open()` / `.close()`.
- Windows app: `hotkeys.TalkKey` registers the key with Windows (`RegisterHotKey`), so the program in front does not get
  it too. The small window is made at the first press and hidden afterwards. The microphone must be off while it is
  hidden: if the page does not confirm that it closed, the window is removed.

## Calls

- Closing keeps the chat for 10 minutes; after that the panel starts a new one, so a new question does not pay for an old
  chat. Old chats are in the chat list.
- No round button on the chat page and on Ask FMS (they have a voice button in the same place) or in the Chrome panel.
- With the app signed out, Ctrl+M opens its sign-in page.

## Not included

An "Ask" button on one system's panel (say or type its name), a key other than Ctrl+M, Ctrl+M on other websites without
the Windows app.
