#!/usr/bin/env python3
"""Pull real, current facts for the dev track.

Everything a dev Short says has to come from here. Nothing is written from
the model's memory, because a wrong version number or an invented star count
is exactly what makes an automated channel look automated.
"""
import base64
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.github.com"


def _get(path, params=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "shorts-factory",
    })
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def rising_repos(days=30, min_stars=500, limit=6):
    """Repos created recently that already have serious traction."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    data = _get("/search/repositories", {
        "q": "created:>{} stars:>{}".format(since, min_stars),
        "sort": "stars", "order": "desc", "per_page": limit,
    })
    out = []
    for it in data.get("items", []):
        desc = (it.get("description") or "").strip()
        if not desc:
            continue
        out.append({
            "name": it["full_name"],
            "desc": desc,
            "stars": it["stargazers_count"],
            "language": it.get("language") or "",
            "url": it["html_url"],
            "created": it["created_at"][:10],
        })
    return out


def latest_release(repo):
    """The current release of a well-known project, for version facts."""
    try:
        r = _get("/repos/{}/releases/latest".format(repo))
    except urllib.error.HTTPError:
        return None
    return {
        "repo": repo,
        "tag": r.get("tag_name", ""),
        "name": (r.get("name") or "").strip(),
        "published": (r.get("published_at") or "")[:10],
        "url": r.get("html_url", ""),
    }


WATCH = [
    "microsoft/vscode", "denoland/deno", "oven-sh/bun", "vercel/next.js",
    "rust-lang/rust", "python/cpython", "godotengine/godot",
]


def collect():
    facts = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        facts["repos"] = rising_repos()
    except Exception as exc:
        facts["repos"] = []
        facts["repos_error"] = str(exc)
    rels = []
    for repo in WATCH:
        r = latest_release(repo)
        if r and r["tag"]:
            rels.append(r)
    facts["releases"] = rels
    return facts


if __name__ == "__main__":
    f = collect()
    print(json.dumps(f, indent=2)[:1400])
    print("\nrepos:", len(f.get("repos", [])), " releases:", len(f.get("releases", [])))


CODE_FENCE = None  # set lazily to avoid a module-level re import cost


def readme_snippet(repo):
    """The repo's own install or usage code, straight from its README.

    Teaching content has to show a real command. Writing one from the
    model's memory is how you publish a command that does not exist, so the
    snippet is taken from the source and never generated.
    """
    import re
    try:
        r = _get("/repos/{}/readme".format(repo))
        md = base64.b64decode(r["content"]).decode("utf-8", "replace")
    except Exception as exc:
        return {"error": str(exc)}

    blocks = re.findall(r"```([a-zA-Z0-9+#.-]*)\n(.*?)```", md, re.S)
    if not blocks:
        return {"error": "no fenced code in README"}

    # Prefer whatever sits under an install/usage/quickstart heading.
    lowered = md.lower()
    preferred = []
    for word in ("install", "quick start", "quickstart", "getting started", "usage"):
        idx = lowered.find("\n#" + " " * 0)
        pos = lowered.find(word)
        if pos != -1:
            preferred.append(pos)
    cut = min(preferred) if preferred else -1

    def score(item):
        lang, body = item
        lines = [l for l in body.strip().split("\n") if l.strip()]
        s = 0
        if lang.lower() in ("bash", "sh", "shell", "console", "zsh"):
            s += 40
        if any(l.strip().startswith(("npm ", "pip ", "cargo ", "go ", "brew ", "curl ", "uv ", "npx ", "$"))
               for l in lines):
            s += 50
        if 1 <= len(lines) <= 8:
            s += 25
        if len(lines) > 14:
            s -= 40
        if max((len(l) for l in lines), default=0) > 86:
            s -= 30
        return s

    best = max(blocks, key=score)
    lines = [l.rstrip() for l in best[1].strip().split("\n") if l.strip()][:8]
    return {
        "lang": (best[0] or "text").lower(),
        "lines": lines,
        "blocks_found": len(blocks),
    }
