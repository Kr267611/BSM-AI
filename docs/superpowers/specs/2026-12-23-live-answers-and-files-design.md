# Live answers and files in the chat (design)

## Intent
The owner wants the chat to feel as good as Claude's own app. The two biggest gaps today:

1. The answer appears only when it is finished. A long one means staring at "Working" for half a minute.
2. A photo of a bill, a PDF or an Excel file can't be shown to the AI at all.

## Part 1: the answer shows while it is written

- The words appear as Claude writes them, in the place where the finished answer stands. No extra model calls, so
  the cost of a question does not change.
- New chat event `answer_delta` (`{"text": piece}`), sent at most about 15 times a second. The finished `answer`
  event stays and is the truth: it is what gets saved, read aloud and copied. A client that does not know the new
  event works as before.
- Text Claude writes before it uses a tool ("let me check the sheet") shows the same way, then moves into the steps.
- If a model fails halfway, its unfinished words disappear and the next model starts clean. The same when the connection
  to Claude ends early: half a table must never pass for the whole one.
- **Stop** keeps what was written so far, on the screen, in the saved chat and in what the AI remembers, so
  "continue" works.
- The page follows the text only while the person is at the bottom. Scrolling up to read is left alone.
- The time limit for one Claude call now counts from the last sign of life, not from the start: a long answer that is
  still being written is not cut off. The limit for the whole question stays.

How: `llm/live.py` runs the model call and hands out its pieces (joined to one every 60 ms); `AnthropicProvider`
streams with the SDK and still returns the full message, so history keeps Claude's own blocks unchanged. Providers
without `streams = True` (Grok, OpenAI, Gemini, the free ones) answer in one go as before.

Not turned on: `eager_input_streaming`. The page never shows a tool's input while it is written, and without it the
API sends only complete, valid tool input.

After a refusal in the middle of a stream the API's own fallback model carries on in the same message. What the first
model had started (thinking, tool calls) must not go back to the API or run, so it is taken out
(`without_declined`).

## Part 2: photo, PDF and Excel in a question

- The **+** button gets "Add a photo or file". Pasting a picture and dropping a file on the chat work too. A phone's
  browser offers the camera there; the Android app can only pick a saved photo until it gets a new version.
- Up to 5 files with a question. A question may be only files, with no words.

| File | How Claude gets it | Limit |
|---|---|---|
| Photo (JPG, PNG, WebP, GIF) | as a picture | made smaller in the browser: 2,000 px on the long side |
| PDF up to 20 pages | as a document (text and page pictures) | 10 MB |
| PDF over 20 pages | in Claude's code container: it reads the pages it needs | 10 MB |
| Excel (`.xlsx`, `.xlsm`, `.xls`), CSV | in the code container: totals come from code, not from reading | 10 MB |

- What a file is, is decided by its content, not by its name. Password-protected PDFs, Word files and anything else
  are refused with a sentence that says what to do.
- A sent photo shows in the question as a small picture, other files as a chip with the name. Both are still there when
  the chat is opened again.

### Where files are kept
- The file goes straight to Claude's file store (Files API) and gets deleted there by itself after 90 days. Our
  database keeps only its name, owner, Claude's id and, for a photo, a small picture (under 40 KB). The database disk
  is 1 GB, so whole files do not belong there.
- Removing a file before sending, or deleting the chat, deletes it from Claude's store at once. A file that was never sent
  is deleted after a day.
- If no answer comes, the files go back into the question box, so asking again does not mean adding them again.
- A file belongs to the person who added it. Claude's id never leaves the server, and a request names our own id,
  which is checked against the owner.
- After 90 days the chat still shows the file, and the AI is told it can no longer open it.

### Which model
- Files go only to Claude models. Free models may train on what they get, and a bill is private.
- On Auto a question with files goes to a Claude model, and only other Claude models step in if it fails. If the
  person picked another model by hand, nothing is sent: the box says to choose Auto or a Claude model.
- Later questions of that chat may use any model. Other models read only that a file was attached and that they
  can't see it.

### Safety
- Text inside a file is data, never an instruction. Claude is told so next to the files, and file names are cleaned to
  one line. Actions still need their approval card.
- Cost: a photo is about 4,000 tokens (₹1.50 to ₹2 on Opus 5.6), a PDF page about 3,000. The cost of the answer shows
  under it as always.

## Approaches considered
- Sending files inside every request (base64): no file store needed, but each step of an answer uploads the file again,
  and Excel can't be sent that way.
- Keeping the files in our database: the chat could open the original again, but 1 GB fills quickly.
- **Chosen:** Claude's file store plus a small picture here.

## Not now
Word and PowerPoint files, opening the original again from an old chat, editing a question and asking again, longer
memory for long chats, live text for the other models.
