"""An in-memory Google Drive + Docs for drive-edit tests (sample files only)."""
import re

from app import drive_edit

FOLDER = "application/vnd.google-apps.folder"
GDOC = "application/vnd.google-apps.document"
GSHEET = "application/vnd.google-apps.spreadsheet"
PDF = "application/pdf"
ALL = {"canRename": True, "canTrash": True, "canUntrash": True, "canEdit": True, "canAddChildren": True}


class FakeDrive:
    def __init__(self):
        self.files: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.deny: set[str] = set()  # Google answers 403 when these are changed
        self.add("fRoot00001", "My Drive", FOLDER, parents=[])
        self.add("fReport001", "Dec Report", GSHEET)
        self.add("fArchive01", "Archive", FOLDER)
        self.add("fPdf000001", "Rate list.pdf", PDF)
        self.add("fDoc000001", "Rate note", GDOC, text="Rate 100 per metre. Rate 100 final.")

    def add(self, fid, name, mime, parents=None, trashed=False, text="", caps=None):
        self.files[fid] = {"id": fid, "name": name, "mimeType": mime,
                           "parents": ["fRoot00001"] if parents is None else parents, "trashed": trashed,
                           "modifiedTime": "2026-12-01T10:00:00Z", "capabilities": dict(caps or ALL),
                           "webViewLink": f"https://drive.google.com/file/d/{fid}/view", "text": text, "rev": "r1"}
        return self.files[fid]

    def _meta(self, f):
        return {k: v for k, v in f.items() if k not in ("text", "rev")}

    def __call__(self, email, method, url, *, params=None, json=None, raw=False):
        params = params or {}
        self.calls.append((method, url, dict(params), json))
        if method == "DELETE":
            raise AssertionError("files.delete must never be called")
        m = re.match(rf"{re.escape(drive_edit.DRIVE)}/files/([^/]+)(/export)?$", url)
        if url == f"{drive_edit.DRIVE}/files":
            return {"files": [self._meta(f) for f in self.files.values() if self._match(f, params.get("q", ""))]}
        if m:
            f = self.files.get(m.group(1))
            if f is None:
                raise drive_edit.HttpError(404, "not found")
            if m.group(2):
                return f["text"]
            if method == "GET":
                return self._meta(f)
            if f["id"] in self.deny:
                raise drive_edit.HttpError(403, "insufficientFilePermissions")
            body = json or {}
            if "name" in body:
                f["name"] = body["name"]
            if "trashed" in body:
                f["trashed"] = body["trashed"]
            add = [p for p in params.get("addParents", "").split(",") if p]
            drop = [p for p in params.get("removeParents", "").split(",") if p]
            f["parents"] = [p for p in f["parents"] if p not in drop] + add
            return self._meta(f)
        m = re.match(rf"{re.escape(drive_edit.DOCS)}/documents/([^/:]+)(:batchUpdate)?$", url)
        if m:
            f = self.files[m.group(1)]
            if not m.group(2):
                return {"documentId": f["id"], "title": f["name"], "revisionId": f["rev"]}
            if f["id"] in self.deny:
                raise drive_edit.HttpError(403, "PERMISSION_DENIED")
            if (json.get("writeControl") or {}).get("requiredRevisionId") != f["rev"]:
                raise drive_edit.HttpError(400, "The required revision ID does not match the latest revision.")
            replies = []
            for req in json["requests"]:
                if "replaceAllText" in req:
                    r = req["replaceAllText"]
                    find = r["containsText"]["text"]
                    replies.append({"replaceAllText": {"occurrencesChanged": f["text"].count(find)}})
                    f["text"] = f["text"].replace(find, r["replaceText"])
                elif "insertText" in req:
                    f["text"] += req["insertText"]["text"]
                    replies.append({})
            f["rev"] = f["rev"] + "x"
            return {"replies": replies, "writeControl": {"requiredRevisionId": f["rev"]}}
        raise AssertionError(f"unexpected call {method} {url}")

    @staticmethod
    def _match(f, q: str) -> bool:
        def val(key):
            m = re.search(rf"{key} (=|contains) '((?:[^'\\]|\\.)*)'", q)
            return (m.group(1), m.group(2).replace("\\'", "'")) if m else None
        ok = True
        if (n := val("name")):
            ok &= f["name"] == n[1] if n[0] == "=" else n[1].lower() in f["name"].lower()
        if (mt := re.search(r"mimeType (=|!=) '([^']+)'", q)):
            ok &= (f["mimeType"] == mt.group(2)) == (mt.group(1) == "=")
        if "trashed = true" in q:
            ok &= f["trashed"]
        if "trashed = false" in q:
            ok &= not f["trashed"]
        return ok
