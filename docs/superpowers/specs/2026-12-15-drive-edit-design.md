# Drive edit: AI changes files in the user's own Google Drive (short design)

Approved in chat on 2026-12-15 ("Haan, shuru karo").

## Why
The owner wants the AI to create, edit and remove files in Drive, not only read them. Sheets made by the AI
(drive.file) already exist; this adds changes to files the person already has.

## What the AI can do (on files the signed-in person can edit in Google)
- Rename a file, move it to another folder, put it in Trash, bring it back from Trash. Any file type.
- Change cells of a Google Sheet in their own Drive, with the existing sheet-edit flow
  (preview -> one approval card -> write -> read back -> Undo).
- Google Doc: replace a piece of text everywhere it appears, or add text at the end.

## Rules
- Every change waits for an approval card that shows each file and what changes (before -> after).
- Never a permanent delete: "delete" means Trash (recoverable for 30 days). The code never calls files.delete.
- No sharing or permission changes (outward-facing).
- Undo: rename / move / Trash / restore and sheet cells undo with one click. Doc text cannot be undone by the
  API; the record links to the Doc and says to use Google Docs Version history.
- Every change is logged; the "Sheet changes" page becomes "Drive changes" and shows both.
- A "Drive edit" switch on the Connectors page turns the tools off.
- PDF, Excel and other files: only rename / move / Trash / restore, never content.
- Needs the full Drive scope (`.../auth/drive`); people signed in before must sign in once more.
  Doc edits need the Google Docs API enabled in the Cloud project.

## Approaches
1. **Plan -> card -> apply (chosen):** like sheet edits: a preview tool saves exact actions with the file's state,
   the apply tool takes only the plan id, re-checks the files and does exactly what the card showed.
2. One tool per action with approval on raw arguments: simpler, but the card could show a name while the
   model passes another id, and nothing checks the file didn't change in between.
3. Copy-before-edit backups for Docs: real undo for Docs, but fills Drive with copies. Rejected; Docs keep
   their own version history.

## Non-goals
Sharing, permanent delete, editing Office/PDF content, folders created by the AI, editing shared-drive
permissions.
