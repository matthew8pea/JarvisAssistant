"""Shares memory, routines and rules between devices through a private GitHub repo."""
import base64
import json
import threading

import requests

_lock = threading.Lock()


def merge(base: str, local: str, remote: str) -> str:
    """Line-by-line three-way merge, so additions and deletions both carry over."""
    base_lines, mine, theirs = ([x.strip() for x in t.splitlines() if x.strip()] for t in (base, local, remote))
    kept = [x for x in theirs if not (x in base_lines and x not in mine)]
    added = [x for x in mine if x not in base_lines and x not in theirs]
    return "".join(x + "\n" for x in dict.fromkeys(kept + added))


def sync(repo: str, token: str, files: dict, state) -> None:
    """files maps a name to its local Path. state is the Path holding the last synced copy."""
    with _lock:
        api = f"https://api.github.com/repos/{repo}"
        head = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        info = requests.get(api, headers=head, timeout=15)
        if info.status_code != 200:
            raise RuntimeError("can't open that repo. Check the name and token.")
        if not info.json().get("private"):
            raise RuntimeError("that repo is public. Use a private one.")
        saved = json.loads(state.read_text(encoding="utf-8")) if state.is_file() else {}
        if saved.get("repo") != repo:
            saved = {"repo": repo}
        for name, path in files.items():
            url = f"{api}/contents/{name}.txt"
            got = requests.get(url, headers=head, timeout=15)
            if got.status_code not in (200, 404):
                got.raise_for_status()
            found = got.json() if got.status_code == 200 else {}
            remote = base64.b64decode(found.get("content", "")).decode("utf-8")
            local = path.read_text(encoding="utf-8") if path.is_file() else ""
            merged = merge(saved.get(name, ""), local, remote)
            if merged != remote:
                body = {"message": f"Sync {name}", "content": base64.b64encode(merged.encode()).decode()}
                if found:
                    body["sha"] = found["sha"]
                put = requests.put(url, headers=head, json=body, timeout=15)
                if put.status_code not in (200, 201):
                    raise RuntimeError("couldn't save. The token needs Contents: Read and write.")
            now = path.read_text(encoding="utf-8") if path.is_file() else ""
            if now != local:
                continue  # edited while we were syncing; the next pass picks it up
            if merged != local:
                path.write_text(merged, encoding="utf-8")
            saved[name] = merged
            state.write_text(json.dumps(saved), encoding="utf-8")
