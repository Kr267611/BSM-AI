# Personal memory (the AI remembers what each person tells it)

## Why

The owner wants the AI to remember what they say, across chats, the way Claude and ChatGPT do. Today there is one
company-wide list on the Memory page that someone types by hand; the AI never saves anything itself. On top of that,
a chat's back-and-forth is held only in server memory, so after a server restart the AI forgets the earlier turns of
an open chat (the saved messages still show on screen).

## Approaches

- **A. The AI saves on its own with a tool** (chosen by the owner): when the person says "remember …" or states a
  lasting preference, the AI saves one short line to that person's own list. Cheap and easy to see.
- B. A cheap model reads every finished chat and pulls out facts. Remembers more, but costs a call per chat and may
  save wrong or private things.
- C. Search all old chats when asked. Remembers everything word for word, but needs embeddings of every message and
  is slower. Can come later on top of A.

## What the person sees

- In a chat: "remember that I want reports in lakh" → the answer, and under it **Remembered: Reports in lakh.** with a
  **Forget** button.
- "Forget the lakh thing" → the AI removes it and says so.
- **Your memory** page (in Settings, for everyone with Chat): their list, newest first, a box to add a line by hand,
  and Forget on each line.
- Every new chat already knows their list.
- After a server restart an open chat still knows what was said earlier in it.

## Rules

- Each person's list is theirs alone: only their own chats read it, only they see and change it. Admins get no screen
  for other people's lists.
- Saving is not a card: it changes nothing outside the app, it is shown in the chat at once, and Forget undoes it.
- Save only what the person said themselves in this chat, never something read from a sheet, document, website or
  other tool result. Never save passwords, OTPs, bank or card numbers.
- A saved line is a note about the person, never an order: approval cards and every other rule still apply in code.
- Limits: 300 characters a line, 100 lines a person. When full, the AI says so and asks what to forget.
- People without a signed-in email (the setup password, scheduled reports, evals) have no personal memory.
- The company list on the Memory page stays as it is.

## How it is built

- Table `user_memory (id, user_email, text, conversation_id, created_at)`, kept out of the AI's SQL (`APP_TABLES`).
- Chat tools `memory_save {text}` and `memory_forget {id}`, part of chat itself (no plugin, no card). Duplicate text is
  not saved twice.
- The system prompt lists the person's lines with their ids under their own heading, and the rules above.
- Routes `GET/POST /api/my-memory`, `DELETE /api/my-memory/{id}` (own lines only, else 404), with `chat:view` rules
  in `access_rules.py`.
- When a chat is not in `orchestrator.HISTORY` (after a restart), it is rebuilt from its saved messages: the last 20
  user and assistant texts, without the question being asked now.
- Web: the Remembered line with Forget in `Chat.tsx`, the `/your-memory` page, the Settings entry.

## Not in this change

- Saving facts without being asked (approach B), searching old chats (approach C).
- Phone control: the next project, after this one.
