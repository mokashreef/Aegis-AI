"""
Aegis AI - Windows Application Discovery & Fuzzy Matcher.
Indexes Start Menu shortcuts, Registry App Paths, and standard Windows system executables,
matching natural user requests (e.g. 'launch google chrome', 'open calc') to executable targets.
"""

from difflib import SequenceMatcher
import os
from pathlib import Path
import re
import subprocess
import time
from typing import Any, Dict, List, Optional
from aegis_core.utils.logger import logger

try:
    import winreg
except ImportError:
    winreg = None


# General Arabic -> Latin transliteration (v2.2.0): any app spoken in
# Arabic ("انتيجرافيتي") can match its Latin index name (Antigravity).
_AR_LATIN = {
 "ا":"a","أ":"a","إ":"i","آ":"a","ب":"b","ت":"t","ث":"th","ج":"j","ح":"h","خ":"kh",
 "د":"d","ذ":"th","ر":"r","ز":"z","س":"s","ش":"sh","ص":"s","ض":"d","ط":"t","ظ":"z",
 "ع":"a","غ":"gh","ف":"f","ق":"q","ك":"k","ل":"l","م":"m","ن":"n","ه":"h","ة":"a",
 "و":"w","ي":"y","ى":"a","ؤ":"w","ئ":"y","ء":"","ّ":"","ْ":"",
}
def transliterate_arabic(text: str) -> str:
    out = []
    for ch in str(text or ""):
        if ch in _AR_LATIN:
            out.append(_AR_LATIN[ch])
        elif ch.isspace():
            out.append(" ")
        elif ch.isascii():
            out.append(ch.lower())
    t = "".join(out)
    # Common spoken digraph collapses: "anti graviti" -> antigravity-ish
    t = t.replace("gh", "g").replace("kh", "k").replace("sh", "sh")
    return " ".join(t.split())

def _squash(t: str) -> str:
    t = re.sub(r"[^a-z0-9]", "", t.lower())
    # Phonetic folds so Arabic-spoken names match Latin spellings:
    # انتيجرافيتي -> antyjrafyty ~ antigravity.
    return (t.replace("j", "g").replace("f", "v").replace("y", "i")
             .replace("ph", "f").replace("c", "k"))

KNOWN_SYSTEM_APPS: Dict[str, str] = {
    "notepad": "notepad.exe",
    "notes": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "mspaint": "mspaint.exe",
    "terminal": "wt.exe",
    "command prompt": "cmd.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "task manager": "taskmgr.exe",
    "taskmgr": "taskmgr.exe",
    "control panel": "control.exe",
    "settings": "ms-settings:",
    "registry editor": "regedit.exe",
    "regedit": "regedit.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "wordpad": "write.exe",
    "remote desktop": "mstsc.exe",
    "cleanmgr": "cleanmgr.exe",
}


class AppCandidate:
    """Represents a discovered launchable application target."""

    def __init__(self, name: str, target: str, source: str):
        self.name = name
        self.clean_name = self._clean_name(name)
        self.target = target
        self.source = source

    @staticmethod
    def _clean_name(raw: str) -> str:
        s = raw.lower()
        s = re.sub(r"\.(exe|lnk|url|appref-ms)$", "", s)
        s = re.sub(r"[_\-\.\(\)]", " ", s)
        return " ".join(s.split())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "clean_name": self.clean_name,
            "target": self.target,
            "source": self.source,
        }


class AppFinder:
    """Discovers, indexes, and fuzzy matches Windows desktop applications."""

    def __init__(self, cache_ttl_seconds: int = 300):
        self.cache_ttl = cache_ttl_seconds
        self._last_scan_time = 0.0
        self._index: List[AppCandidate] = []

    def refresh_index(self, force: bool = False) -> None:
        """Refreshes the index from Start Menu, Registry, and standard system paths."""
        now = time.time()
        if not force and (now - self._last_scan_time) < self.cache_ttl and self._index:
            return

        candidates: Dict[str, AppCandidate] = {}

        # 1. Register known built-in system tools
        for alias, target in KNOWN_SYSTEM_APPS.items():
            candidates[f"sys:{alias}"] = AppCandidate(name=alias, target=target, source="system")

        # 2. Windows Registry App Paths (HKLM & HKCU)
        if winreg and os.name == "nt":
            hives = [
                (winreg.HKEY_LOCAL_MACHINE, "HKLM"),
                (winreg.HKEY_CURRENT_USER, "HKCU"),
            ]
            for hive, hname in hives:
                try:
                    key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
                    with winreg.OpenKey(hive, key_path) as parent_key:
                        num_subkeys = winreg.QueryInfoKey(parent_key)[0]
                        for i in range(num_subkeys):
                            try:
                                subkey_name = winreg.EnumKey(parent_key, i)
                                with winreg.OpenKey(parent_key, subkey_name) as subkey:
                                    val, _ = winreg.QueryValueEx(subkey, "")
                                    val = os.path.expandvars(str(val).strip().strip('"')) if val else val
                                    if val and Path(val).exists():
                                        app_key = f"reg:{subkey_name.lower()}"
                                        candidates[app_key] = AppCandidate(
                                            name=subkey_name,
                                            target=str(val),
                                            source=f"registry_{hname.lower()}",
                                        )
                            except Exception:
                                continue
                except Exception as exc:
                    logger.debug("Could not read registry app paths from %s: %s", hname, exc)

        # 3. Start Menu Shortcuts (.lnk)
        start_dirs = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("ALLUSERSPROFILE", "")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        ]

        # Desktop shortcuts + per-user Programs (v2.2.0 wider index)
        extra_dirs = [
            Path.home() / "Desktop",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
        ]
        for sdir in extra_dirs:
            if sdir.exists():
                try:
                    for link_path in list(sdir.rglob("*.lnk"))[:400]:
                        name = link_path.stem
                        if any(kw in name.lower() for kw in ["uninstall", "remove", "help", "readme"]):
                            continue
                        candidates.setdefault(f"lnk:{name.lower()}", AppCandidate(
                            name=name, target=str(link_path.resolve()), source="desktop"))
                except Exception:
                    pass
        for sdir in start_dirs:
            if sdir.exists():
                try:
                    for link_path in sdir.rglob("*.lnk"):
                        name = link_path.stem
                        clean = name.lower()
                        # Exclude uninstaller / documentation links
                        if any(kw in clean for kw in ["uninstall", "remove", "help", "readme", "documentation"]):
                            continue
                        app_key = f"lnk:{clean}"
                        if app_key not in candidates:
                            candidates[app_key] = AppCandidate(
                                name=name,
                                target=str(link_path.resolve()),
                                source="start_menu",
                            )
                except Exception as exc:
                    logger.debug("Error scanning start menu directory %s: %s", sdir, exc)

        self._index = list(candidates.values())
        self._last_scan_time = now
        logger.info("Application index populated with %d launchable targets.", len(self._index))

    def _score_similarity(self, query: str, candidate: AppCandidate) -> float:
        """Calculates a fuzzy match score (0.0 to 100.0) between query and candidate."""
        q = query.lower().strip()
        c = candidate.clean_name.lower().strip()
        # Arabic-spoken name vs Latin candidate: compare transliterated.
        if re.search(r"[\u0600-\u06ff]", q):
            tq = transliterate_arabic(q)
            sq, sc = _squash(tq), _squash(c)
            if sq and sc:
                if sq == sc:
                    return 100.0
                ratio = SequenceMatcher(None, sq, sc).ratio()
                if ratio >= 0.72:
                    return 60.0 + ratio * 38.0
                if min(len(sq), len(sc)) >= 3 and (sq in sc or sc in sq):
                    return 88.0
            q = tq

        # 1. Exact match
        if q == c:
            return 100.0

        # 2. Acronym match (e.g. "vscode" -> "visual studio code")
        words = c.split()
        if len(words) > 1:
            acronym = "".join(w[0] for w in words)
            if q == acronym:
                return 96.0

        # 3. Substring / Word inclusion. Require 3+ chars on the contained
        # side: "ai" is a substring of "paint" and "x" of "excel", and a
        # 90+ score there launches an app the user never asked for. Exact
        # short names ("x", "go") already matched above at 100.
        if len(q) >= 3 and q in c:
            # Score higher if matching at word boundary
            return 90.0 + (len(q) / len(c)) * 8.0

        if len(c) >= 3 and c in q:
            return 85.0

        # 4. Token overlap
        q_tokens = set(q.split())
        c_tokens = set(c.split())
        if q_tokens and c_tokens:
            common = q_tokens.intersection(c_tokens)
            if common:
                overlap_ratio = len(common) / max(len(q_tokens), len(c_tokens))
                if common == q_tokens:
                    # Every query token matched (word-order variant).
                    return 75.0 + overlap_ratio * 15.0
                # Partial overlap only ("google chrome" vs Google
                # Drive): hint-level score, never enough to launch a
                # sibling app the user did not ask for.
                return 40.0 + overlap_ratio * 15.0

        # 5. Levenshtein / SequenceMatcher ratio
        seq_ratio = SequenceMatcher(None, q, c).ratio()
        return seq_ratio * 70.0

    def find_app(self, query: str, min_score: float = 60.0) -> Optional[Dict[str, Any]]:
        """Finds the best matching application candidate for a query string."""
        self.refresh_index()
        clean_query = query.lower().strip()

        # Remove polite filler words ("please", "can you", "start", "open", "launch", "run")
        clean_query = re.sub(
            r"^(please\s+|can\s+you\s+(please\s+)?(open|launch|start|run)\s+|open\s+|launch\s+|start\s+|run\s+)",
            "",
            clean_query,
        ).strip()
        clean_query = re.sub(r"\s+please$", "", clean_query).strip()

        if not clean_query:
            return None

        # Direct check against known system apps first
        if clean_query in KNOWN_SYSTEM_APPS:
            return {
                "name": clean_query,
                "target": KNOWN_SYSTEM_APPS[clean_query],
                "score": 100.0,
                "source": "system_direct",
            }

        best_candidate: Optional[AppCandidate] = None
        highest_score = 0.0

        for cand in self._index:
            score = self._score_similarity(clean_query, cand)
            if score > highest_score:
                highest_score = score
                best_candidate = cand

        if best_candidate and highest_score >= min_score:
            res = best_candidate.to_dict()
            res["score"] = round(highest_score, 1)
            return res
        return None

    def candidates_for(self, query: str, limit: int = 3) -> List[str]:
        self.refresh_index()
        scored = sorted(
            ((self._score_similarity(query, c), c.name) for c in self._index),
            reverse=True,
        )
        return [name for score, name in scored[:limit] if score >= 35.0]

    def launch(self, query: str) -> Dict[str, Any]:
        """Resolves an application by query and executes it safely on Windows."""
        match = self.find_app(query)
        if not match:
            # Fresh install may not be indexed yet: one forced refresh.
            self.refresh_index(force=True)
            match = self.find_app(query)
        if not match:
            # NEVER execute raw user text (was the WinError 2 source).
            cands = self.candidates_for(query)
            hint = (" أقرب الموجود: " + "، ".join(cands) + ".") if cands else ""
            return {
                "success": False,
                "target": "",
                "name": query.strip(),
                "score": 0.0,
                "candidates": cands,
                "error": f"ما لقيت تطبيقاً باسم «{query.strip()}» على جهازك.{hint} تأكد إنه مثبّت أو قلي اسمه بشكل ثاني.",
                "message": f"ما لقيت تطبيقاً باسم «{query.strip()}» على جهازك.{hint}",
            }
        target = match["target"]
        matched_name = match["name"]
        score = match["score"]

        from aegis_core.utils.spawn_log import log_spawn

        log_spawn("app_finder", [target])

        try:
            # 1. Native Windows os.startfile handles .lnk, URL, and .exe seamlessly
            if os.name == "nt" and hasattr(os, "startfile"):
                os.startfile(target)
                return {
                    "success": True,
                    "target": target,
                    "name": matched_name,
                    "score": score,
                    "message": f"تم تشغيل {matched_name}.",
                }

            # 2. Subprocess fallback
            no_win = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            proc = subprocess.Popen(
                [target],
                shell=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=no_win,
            )
            return {
                "success": True,
                "target": target,
                "name": matched_name,
                "score": score,
                "pid": proc.pid,
                "message": f"تم تشغيل {matched_name}.",
            }
        except Exception as exc:
            logger.error("Failed launching '%s': %s", target, exc)
            return {
                "success": False,
                "target": target,
                "name": matched_name,
                "error": "تعذر تشغيل التطبيق على هذا الجهاز.",
                "message": "تعذر تشغيل التطبيق على هذا الجهاز.",
            }


# Global app finder singleton
app_finder = AppFinder()

