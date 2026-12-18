"""Stage new files for Johnny.Decimal review. Only an explicit --file writes to Personal."""
from __future__ import annotations

import argparse
from collections import Counter
import ctypes
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import tempfile
import time

# Use the existing validator and the read-only reviewer's title/ID matching.
ROOT = Path(__file__).resolve().parents[2]
lint = runpy.run_path(str(ROOT / "macos/jdlint.py"))
jd = runpy.run_path(str(ROOT / "run/jd-review.py"))
IMAGE = {".png", ".jpeg", ".jpg", ".heic", ".heif", ".webp", ".tif", ".tiff"}
RAW = {".arw", ".cr2", ".cr3", ".dng", ".raf", ".nef", ".orf", ".rw2", ".pef", ".srw"}
EXTENSIONS = IMAGE | RAW | {".pdf"}
SETTLE = 90
INDEX = "00-09 Index/00 Index/00.00 Dashboard/00.00 JDex.md"


def classify(path):
    """Conservative name rules plus optional, local first-page PDF signals."""
    ext = path.suffix.lower()
    name = path.stem.lower().replace("_", " ")
    if ext in IMAGE and re.search(r"\bscreen[ -]?(shot|capture)\b|\bcleanshot\b", name):
        return "screenshot"
    if ext in IMAGE | {".pdf"} and re.search(
        r"\b(receipts?|invoices?|order confirmation|payment confirmation|proof of payment)\b", name
    ):
        return "receipt"
    if ext in RAW or (ext in IMAGE and re.match(r"^\s*(?:\d{4}-\d\d-\d\d )?(img|dsc[fno]?|pxl|dji|pict|rimg)[ -]?\d{3,}", name)):
        return "camera"
    if ext == ".pdf":
        if re.search(r"\b(paper|preprint|arxiv|doi|journal|proceedings|et al)\b|^\d{4}\.\d{4,5}(v\d+)?$|^10\.\d{4,9}\b", name):
            return "paper"
        tool = next((p for p in ("/opt/homebrew/bin/pdftotext", "/usr/local/bin/pdftotext") if os.path.isfile(p)), None)
        if tool:
            try:
                out = subprocess.run([tool, "-f", "1", "-l", "1", str(path), "-"], stdout=subprocess.PIPE,
                                     stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4)
            except (OSError, subprocess.TimeoutExpired):
                return "document"
            page = " ".join(out.stdout.decode(errors="ignore").lower().split())
            if re.search(r"\babstract\b", page) and re.search(r"\b(introduction|doi|keywords|arxiv)\b", page):
                return "paper"
            if re.search(r"\b(receipt|invoice)\b", page) and re.search(r"\b(total|amount paid|subtotal)\b", page):
                return "receipt"
        return "document"
    return None


def standard(path, kind):
    stem = " ".join(path.stem.split())
    ext = path.suffix.lower()
    if match := re.match(r"^(\d\d\.\d\d)[ _]+(.+)$", stem):
        return match[1] + " " + standard(Path(match[2] + ext), kind)
    if kind == "screenshot":
        match = re.fullmatch(r"Screenshot (\d{4}-\d{2}-\d{2}) at (\d{1,2}\.\d{2}\.\d{2})( AM| PM)?", stem, re.I)
        if match:
            day, hour, period = match.groups()
            try:
                clock = dt.datetime.strptime(hour + (period or ""), "%I.%M.%S %p" if period else "%H.%M.%S")
                return f"{day} Screenshot {clock:%H-%M-%S}{ext}"
            except ValueError:
                pass
    stem = " ".join(stem.replace("_", " ").split())
    if kind == "camera":
        stem = re.sub(r"^(IMG|DSC[FNO]?|PXL|DJI|PICT|RIMG)[ -]?(?=\d{3,})",
                      lambda m: m[1].upper() + " ", stem, flags=re.I)
    date = re.search(r"(?<!\d)(\d{4})[ .-](\d\d)[ .-](\d\d)(?!\d)", stem)
    prefix = ""
    if date and kind in {"receipt", "screenshot", "camera"}:
        try:
            day = dt.date(*map(int, date.groups()))
            prefix = day.isoformat() + " "
            stem = " ".join((stem[:date.start()] + " " + stem[date.end():]).split()).strip(" -")
        except ValueError:
            pass
    title = (prefix + stem[:1].upper() + stem[1:]).strip()
    if not title or title.startswith("."):
        return path.name  # Keep unusual names visible and reversible.
    return title + ext


def checked(path):
    if path.resolve() != path:
        raise ValueError(f"Refusing linked path {path}")
    return path


def catalog(root):
    """Skip links, headers, structural zeros and duplicate or conflicting assignments."""
    checked(root)
    index = root / INDEX
    ids, issues, _ = jd["review"](root, [], index if index.resolve() == index else None)
    registered = {}
    if index.resolve() == index and index.is_file():
        for line in index.read_text().splitlines():
            if m := re.match(r"^#{1,6}\s+(\d\d\.\d\d)\s+(.+)$", line):
                registered.setdefault(m[1], []).append(m[2].strip())
    valid = {}
    for code, paths in ids.items():
        if len(paths) != 1 or code[3] == "0" or code.endswith("0"):
            continue
        path = paths[0]
        area = path.parent.parent
        if (area.parent == root and lint["valid_area_re"].fullmatch(area.name)
                and path.parent.name.startswith(code[:2] + " ")
                and lint["_valid_category_re"](code[0]).fullmatch(path.parent.name)
                and area.name[0] == code[0] and lint["_valid_id_re"](code[:2]).fullmatch(path.name)
                and (code not in registered or registered[code] == [path.name[6:]])):
            valid[code] = [path]
    return valid, registered, [msg for issue, msg in issues if issue == "UNAVAILABLE"]


def suggestions(path, kind, ids):
    matches = dict(jd["destinations"](path, ids))
    if kind != "document" and not jd["REFERENCE"].search(path.name):
        title = {"receipt": "receipts", "paper": "research library",
                 "camera": "camera imports", "screenshot": "screenshots"}[kind]
        for (folder,) in ids.values():
            if folder.name[6:].casefold() == title:
                matches[folder] = f"{kind} • check retrieval purpose"
    return matches


def signature(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size
            or getattr(info, "st_flags", 0) & 0x40000000):  # macOS UF_DATALESS
        return None
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def digest(path):
    with os.fdopen(os.open(checked(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def no_replace(src, dst):
    """Move on one volume with atomic no-clobber semantics on macOS."""
    checked(src)
    checked(dst.parent)
    if sys.platform == "darwin":
        rename = ctypes.CDLL(None, use_errno=True).renamex_np
        if rename(os.fsencode(src), os.fsencode(dst), 0x4):  # RENAME_EXCL
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), str(dst))
    else:
        os.link(src, dst, follow_symlinks=False)
        src.unlink()


def duplicate(path, checksum, folders):
    """Compare only local regular files of the same size. Never walk subfolders."""
    size = path.lstat().st_size
    for folder in dict.fromkeys(folders):
        if not checked(folder).is_dir():
            continue
        for other in folder.iterdir():
            if other != path and not other.name.startswith(".") and other.suffix.lower() in EXTENSIONS:
                sig = signature(other)
                if sig and sig[2] == size and digest(other) == checksum:
                    return other
    return None


class Organizer:
    def __init__(self, home):
        self.home = home.resolve()
        self.root = self.home / "Personal"
        self.review = self.home / "CleanupStaging/JD Review"
        self.inboxes = [self.home / "Downloads", self.home / "Desktop"]
        self.store = self.home / "Library/Application Support/mac-tools/organizer.json"
        self.state = {"baseline": {}, "waiting": {}, "moves": []}

    def load(self):
        if checked(self.store).exists():
            self.state = json.loads(self.store.read_text())

    def save(self):
        with tempfile.NamedTemporaryFile("w", dir=self.store.parent, delete=False) as out:
            json.dump(self.state, out, ensure_ascii=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name, self.store)

    def record(self):
        event = self.state.pop("moving")
        if "undo" in event:
            self.state["moves"][event["undo"]]["undone"] = event["at"]
            dst = Path(event["dst"])
            if dst.parent in self.inboxes:
                self.state["baseline"].setdefault(str(dst.parent), {})[dst.name] = signature(dst)
        else:
            self.state["moves"].append(event)
        self.save()
        print(f'{event["step"]} {event["src"]} → {event["dst"]}')

    def recover(self):
        # A power loss or kill between the rename and second write must not lose undo.
        if event := self.state.get("moving"):
            src = Path(event["src"])
            dst = Path(event["dst"])
            if src.exists():
                self.state.pop("moving")
                self.save()
            elif signature(dst) and digest(dst) == event["sha256"]:
                self.record()
            else:
                raise ValueError(f"Check interrupted move {src} → {dst}")

    def move(self, src, dst, step, kind, checksum, sig, **extra):
        if not sig or signature(checked(src)) != sig:
            raise ValueError(f"Source changed, skipped {src}")
        event = dict(src=str(src), dst=str(dst), kind=kind, sha256=checksum, step=step,
                     at=dt.datetime.now().astimezone().isoformat(timespec="seconds"), **extra)
        self.state["moving"] = event
        self.save()
        try:
            no_replace(src, dst)
        except OSError:
            self.state.pop("moving")
            self.save()
            raise
        self.record()

    def undo(self):
        moves = self.state["moves"]
        for i in reversed(range(len(moves))):
            event = moves[i]
            if "undone" in event:
                continue
            src, dst = Path(event["dst"]), Path(event["src"])
            sig = signature(checked(src))
            if not sig or digest(src) != event["sha256"]:
                raise ValueError(f"File changed, undo paused for {src}")
            self.move(src, dst, "Restored", event["kind"], event["sha256"], sig, undo=i)
            return
        print("No moves to undo.")

    def file(self, name, code):
        path = self.review / name
        if path.parent != self.review or path.name.startswith(".") or path.suffix.lower() not in EXTENSIONS:
            raise ValueError("Choose a reviewed filename directly inside JD Review.")
        ids, _, errors = catalog(self.root)
        if errors or code not in ids:
            raise ValueError(f"Cannot verify a single usable local destination for {code}. " + " ".join(errors))
        sig = signature(checked(path))
        if not sig:
            raise ValueError(f"Not a local regular file {path}")
        checksum = digest(path)
        kind = classify(path)
        if not kind:
            raise ValueError("Unrecognized review file, file it manually.")
        folder = ids[code][0]
        if other := duplicate(path, checksum, [folder]):
            raise ValueError(f"Duplicate already exists at {other}. Left in review.")
        dst = folder / self.final_name(folder, standard(path, kind))
        self.move(path, dst, "Filed", kind, checksum, sig)

    def previous_copy(self, checksum):
        """A prior approval can put a document outside the current candidate folders."""
        for event in reversed(self.state["moves"]):
            if event["step"] == "Filed" and "undone" not in event and event["sha256"] == checksum:
                path = Path(event["dst"])
                if path.resolve() == path and path.is_file() and signature(path) and digest(path) == checksum:
                    return path
        return None

    @staticmethod
    def final_name(folder, name):
        # Local inventory receipts use an ID prefix. Research papers retain their citation.
        if folder.name == "21.12 Receipts" and not name.startswith("21.12 "):
            return "21.12 " + name
        return name

    def inputs(self, args):
        baseline, waiting = self.state["baseline"], self.state["waiting"]
        ready, errors = {}, []
        for folder in self.inboxes:
            key = str(folder)
            try:
                entries = sorted(checked(folder).iterdir())
                files = {p.name: sig for p in entries
                         if not p.name.startswith(".") and p.suffix.lower() in EXTENSIONS and (sig := signature(p))}
            except OSError as e:
                errors.append(str(e))
                continue  # No baseline change on a partial or denied listing.
            if args.init or (args.watch and key not in baseline):
                if key not in baseline:
                    baseline[key] = files
                    print(f"Protected {len(files)} existing items in {folder}")
                continue
            prior = waiting.get(key, {})
            if args.watch:
                baseline[key] = {n: s for n, s in baseline[key].items() if n in files and s[:2] == files[n][:2]}
                waiting[key] = {n: s for n, s in files.items() if n not in baseline[key]}
                files = {n: s for n, s in waiting[key].items() if prior.get(n) == s}
            # Do not separate paired camera originals, live photos or edits.
            stems = Counter(p.stem.casefold() for p in entries
                            if p.suffix.lower() in IMAGE | RAW | {".xmp", ".aae", ".mov"})
            for name, sig in files.items():
                path = folder / name
                if path.suffix.lower() in IMAGE | RAW and stems[path.stem.casefold()] > 1:
                    if not args.watch:
                        print(f"Kept with companion files • {path}")
                    continue
                if (args.watch or args.apply) and time.time() - sig[3] / 1e9 < SETTLE:
                    if args.apply:
                        print(f"Waiting for changes to settle • {path}")
                    continue
                ready[path] = sig
        return ready, errors

    def scan(self, args):
        before = json.dumps(self.state)
        ready, errors = self.inputs(args)
        if args.watch or args.init:
            if json.dumps(self.state) != before:
                self.save()
        preview = not (args.watch or args.apply or args.init)
        if preview and checked(self.review).is_dir():
            for path in sorted(self.review.iterdir()):
                if not path.name.startswith(".") and path.suffix.lower() in EXTENSIONS and (sig := signature(path)):
                    ready[path] = sig
        if ready:
            ids, registered, issues = catalog(self.root)
            errors.extend(issues)
        reserved = set()
        count = 0
        for path, sig in ready.items():
            try:
                kind = classify(path)
                if not kind:
                    if args.watch:
                        self.state["baseline"][str(path.parent)][path.name] = sig
                    continue
                count += 1
                name = standard(path, kind)
                checksum = digest(path)
                candidates = suggestions(path, kind, ids)
                other = self.previous_copy(checksum) or duplicate(path, checksum, [self.review, *self.inboxes, *candidates])
                dest = self.review / name
                pending = path.parent == self.review
                if not pending:
                    n = 1
                    while os.path.lexists(dest) or dest.name.casefold() in reserved:
                        n += 1
                        dest = self.review / f"{Path(name).stem} [{checksum[:8]}-{n}]{Path(name).suffix}"
                    reserved.add(dest.name.casefold())
                print(f"[{kind}] " + (f"Review {path}" if pending else f"{path} → {dest}"))
                if preview and not pending:
                    old = self.state["baseline"].get(str(path.parent), {}).get(path.name)
                    if old and old[:2] == sig[:2]:
                        print("  Protected from automatic staging.")
                    if time.time() - sig[3] / 1e9 < SETTLE:
                        print("  Waiting for changes to settle.")
                if other:
                    print(f"  DUPLICATE • SHA-256 matches {other}")
                for folder, reason in candidates.items():
                    note = "" if folder.name[:5] in registered else " • unverified in partial JDex"
                    print(f"  Suggest {folder / self.final_name(folder, dest.name)} ({reason}{note})")
                if not candidates:
                    media = next((p[0].parent for p in ids.values() if p[0].parent.name == "41 Images"), None)
                    hint = f" Consider a project under {media}." if media and kind in {"screenshot", "camera"} else ""
                    print(f"  No clear ID. Review purpose.{hint}")
                if not preview:
                    checked(self.review).mkdir(mode=0o700, parents=True, exist_ok=True)
                    self.move(path, dest, "Staged", kind, checksum, sig, duplicate=str(other) if other else None)
            except OSError as e:
                errors.append(str(e))
        if args.watch and ready:
            self.save()
        if preview:
            print(f"Preview only • {count} recognized files. Review folder {self.review}")
        for error in errors:
            print(f"Organizer unavailable • {error}", file=sys.stderr)
        return int(bool(errors))

    def run(self, args):
        if args.history or not any((args.file, args.undo, args.watch, args.init, args.apply)):
            self.load()
            if args.history:
                for m in self.state["moves"]:
                    print(f'{m["at"]} {m["step"]} {m["src"]} → {m["dst"]}' +
                          (f' • duplicate of {m["duplicate"]}' if m.get("duplicate") else "") +
                          (f' • restored {m["undone"]}' if "undone" in m else ""))
                return 0
            return self.scan(args)
        checked(self.store.parent).mkdir(mode=0o700, parents=True, exist_ok=True)
        with checked(self.store.with_suffix(".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.load()
            self.recover()
            if args.file:
                self.file(*args.file)
            elif args.undo:
                self.undo()
            else:
                return self.scan(args)
            return 0


def stats():
    org = Organizer(Path.home())
    org.load()
    pending = 0
    if checked(org.review).is_dir():
        pending = sum(1 for p in org.review.iterdir() if not p.name.startswith(".") and not p.is_symlink() and p.is_file())
    camera = sum(1 for m in org.state["moves"]
                 if m["step"] == "Staged" and m["kind"] == "camera" and "undone" not in m)
    return {"pending": pending, "camera": camera, "watch": len(org.state["baseline"]) == len(org.inboxes)}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mac organize", description=__doc__ + " Default is a read-only preview.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--init", action="store_true", help="Protect items already in Downloads and Desktop on first use")
    mode.add_argument("--watch", action="store_true", help="Run one background pass for new, settled items")
    mode.add_argument("--apply", action="store_true", help="Stage recognized files over 90 seconds old, including existing items")
    mode.add_argument("--file", nargs=2, metavar=("NAME", "ID"), help="Approve a reviewed filename for an existing Johnny.Decimal ID")
    mode.add_argument("--history", action="store_true", help="Show move and restore history")
    mode.add_argument("--undo", action="store_true", help="Reverse the last active move if unchanged")
    args = ap.parse_args(argv)
    try:
        return Organizer(Path.home()).run(args)
    except (OSError, ValueError) as e:
        print(f"mac organize • {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
