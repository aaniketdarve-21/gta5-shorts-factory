#!/usr/bin/env python3
"""Build and publish one dev-track Short.

Differs from the GTA track in two ways that matter. There is no footage:
every frame is drawn, so nothing is licensed and nothing has to be recorded.
And nothing is invented: the facts come from the GitHub API in this run, and
the model is given those facts and told to write only from them.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import make_short as ms          # voiceover, captions, piper, upload plumbing
import render_dev
import trends

CFG = ms.CFG
DEV = CFG["dev"]
WORK = ms.WORK
STATE = ROOT / "state_dev.json"


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"recent": []}


def remember(key):
    st = load_state()
    recent = [k for k in st.get("recent", []) if k != key]
    recent.append(key)
    st["recent"] = recent[-12:]
    STATE.write_text(json.dumps(st, indent=2) + "\n", encoding="utf-8")


def pick_subject(facts):
    """Choose a repo we have not covered recently."""
    recent = set(load_state().get("recent", []))
    for r in facts.get("repos", []):
        if r["name"] not in recent:
            return r
    return facts["repos"][0] if facts.get("repos") else None


def write_script(api_key, subject, facts, snippet=None):
    """Ask Claude for a lesson, grounded only in the fetched facts."""
    # Exclude repos already covered: the prompt lets the model pick a subject
    # from ALSO TRENDING, so offering a covered repo here let it write a second
    # video about it while remember() recorded the uncovered one.
    seen = set(load_state().get("recent", []))
    others = [r for r in facts.get("repos", [])
              if r["name"] != subject["name"] and r["name"] not in seen][:3]
    context = ["FACTS, fetched from the GitHub API at " + facts["fetched_at"] + ":",
               "MAIN SUBJECT:",
               "- {} ({} stars, created {}, language {})".format(
                   subject["name"], subject["stars"], subject["created"],
                   subject["language"] or "unspecified"),
               "  description: " + subject["desc"]]
    if others:
        context.append("ALSO TRENDING:")
        for o in others:
            context.append("- {} ({} stars): {}".format(o["name"], o["stars"], o["desc"][:110]))
    for rel in facts.get("releases", [])[:3]:
        context.append("- {} current release {} ({})".format(rel["repo"], rel["tag"], rel["published"]))
    if snippet and snippet.get("lines"):
        context.append("THE REAL COMMAND, copied verbatim from this repo README:")
        for line in snippet["lines"]:
            context.append("    " + line)

    prompt = (
        "\n".join(context) + "\n\n"
        "Teach one usable idea to a working developer, using the MAIN SUBJECT\n"
        "as the example. This is a lesson, not news.\n\n"
        "The test: after 20 seconds the viewer knows something they can apply\n"
        "to their own code, not merely that a repo exists. 'X got 16,000 stars'\n"
        "teaches nothing. 'X works by doing Y instead of Z, which is why your\n"
        "builds are slow' teaches something.\n\n"
        "So lead with the technique, the tradeoff or the idea, and let the repo\n"
        "be the evidence for it. Name the thing the viewer currently does, and\n"
        "what to do instead.\n\n"
        "Voice: a senior developer explaining something at a desk. Opinionated\n"
        "and specific. Never a neutral summary, never marketing, never a list.\n"
        "Rules:\n"
        "- 45 to 60 words. It is read aloud in about 18 seconds. Shorter wins.\n"
        "- say 'you' inside the first six words\n"
        "- first sentence is the hook: 9 to 24 words, with a real number from\n"
        "  the facts above, a word of consequence (never, miss, stop, before),\n"
        "  and an open loop (but, almost, nobody). Never write 'because'.\n"
        "- use ONLY the facts above. Invent no number, date, version or name.\n"
        "  If you are unsure of something, leave it out.\n"
        "- the middle must contain the actual lesson: the mechanism, the\n"
        "  tradeoff, or the rule of thumb. Not a description of the project.\n"
        "- end on an open loop that makes them want the longer video. Do not\n"
        "  answer the question you raise. No sign-off, no 'subscribe'.\n"
        "- no emojis, no markdown, no stage directions\n"
        "- NEVER invent a command, a flag or an API. If a real command is\n"
        "  given above, speak only that one and nothing else. If none is\n"
        "  given, teach the idea without pretending to know the syntax.\n\n"
        "Return JSON only: {\"title\": str, \"headline\": str,\n"
        "\"subtitle\": str, \"text\": str}\n"
        "subtitle: the repo name and its star count, under 50 chars.\n"
        "title: under 70 chars, no clickbait punctuation.\n"
        "headline: 3 to 6 words, shown large on screen. Sentence case. It names\n"
        "the lesson, not the repo.\n"
        "If the facts do not support a real lesson, pick a different subject\n"
        "from ALSO TRENDING rather than padding one out.\n"
    )
    body = json.dumps({
        "model": CFG.get("model", "claude-haiku-5-5"),
        "max_tokens": 3000,
        "system": "You reply with a single JSON object and nothing else. "
                  "No preamble, no markdown fences, no commentary.",
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")
    import urllib.error
    import urllib.request
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"content-type": "application/json", "x-api-key": api_key,
                 "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError("API {}: {}".format(exc.code, detail))

    text = "".join(c.get("text", "") for c in out.get("content", [])
                   if c.get("type") == "text")
    if not text.strip():
        raise RuntimeError("empty reply; stop_reason={} content_types={}".format(
            out.get("stop_reason"), [c.get("type") for c in out.get("content", [])]))

    # strip markdown fences if the model used them
    body_text = re.sub(r"^\s*```(?:json)?|```\s*$", "", text.strip(), flags=re.M)
    m = re.search(r"\{.*\}", body_text, re.S)
    if not m:
        raise RuntimeError("no JSON in reply, first 200 chars: " + text.strip()[:200])
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError as exc:
        raise RuntimeError("bad JSON ({}): {}".format(exc, m.group(0)[:200]))
    for k in ("title", "headline", "text"):
        if not str(data.get(k, "")).strip():
            raise RuntimeError("model omitted " + k)
    return data


def fallback(subject):
    """Pick a bank entry that has not run recently.

    Keyed on the same list remember() writes to, so bank titles and repo
    names share one history and the rotation actually advances.
    """
    bank = DEV["scripts"]
    recent = set(load_state().get("recent", []))
    for s in bank:
        if s["title"] not in recent:
            return dict(s)
    print("whole dev bank used recently - starting over", flush=True)
    return dict(bank[0])


def build(script, facts, out_path):
    """Narrate, draw the frames to match, burn the captions."""
    voice = WORK / "dev_voice.mp3"
    words = ms.voiceover(script["text"], voice)
    length = ms.duration_of(voice)
    seconds = max(8, min(30, int(round(length + 1.2))))

    frames = WORK / "devframes"
    if frames.exists():
        subprocess.run(["rm", "-rf", str(frames)], check=False)

    snippet = script.get("_snippet")
    if snippet and snippet.get("lines"):
        render_dev.render_code(
            script["headline"], script.get("subtitle", ""),
            snippet["lines"], frames, seconds,
            footer=script.get("_source_url", ""))
        print("teaching layout: {} lines of real README code".format(
            len(snippet["lines"])), flush=True)
    else:
        rows, stars = [], {}
        for r in facts.get("repos", [])[:4]:
            rows.append((r["name"], r["desc"]))
            stars[r["name"]] = "{:,}".format(r["stars"])
        if not rows:
            rows = [("github.com/trending", "no data this run")]
        render_dev.render(script["headline"], rows, frames, seconds, stars=stars)
        print("list layout: no usable command for this subject", flush=True)

    captions = WORK / "dev.ass"
    ms.write_captions(words, captions)

    ms.sh("ffmpeg", "-y", "-framerate", str(render_dev.FPS),
          "-i", str(frames / "f%05d.png"), "-i", str(voice),
          "-filter_complex",
          "[0:v]fps=30,ass={}:fontsdir=/usr/share/fonts,format=yuv420p[v]".format(captions.name),
          "-map", "[v]", "-map", "1:a",
          "-c:v", "libx264", "-preset", "medium", "-crf", "20",
          "-c:a", "aac", "-b:a", "192k", "-shortest",
          "-movflags", "+faststart", str(out_path))
    return length


def upload(video_path, script, facts):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build as gbuild
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token")
    creds.refresh(Request())
    yt = gbuild("youtube", "v3", credentials=creds)

    tags = DEV["tags"]
    title = script["title"]
    if "#shorts" not in title.lower():
        title = title + " #Shorts"

    srcs = ["Sources, fetched " + facts["fetched_at"][:10] + ":"]
    for r in facts.get("repos", [])[:4]:
        srcs.append("{} - {:,} stars - {}".format(r["name"], r["stars"], r["url"]))

    description = (
        DEV["channel_line"] + "\n\n"
        + "\n".join(srcs) + "\n\n"
        + " ".join("#" + t for t in tags)
    )
    body = {
        "snippet": {"title": title[:95], "description": description[:4900],
                    "categoryId": DEV["category_id"], "tags": tags[:15]},
        "status": {"privacyStatus": CFG.get("privacy", "private"),
                   "selfDeclaredMadeForKids": False},
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video_path),
                                                        chunksize=-1, resumable=True))
    return req.execute()["id"]


def main():
    if not DEV.get("enabled", True):
        print("dev track disabled in config.json - nothing to do", flush=True)
        return
    WORK.mkdir(parents=True, exist_ok=True)
    os.chdir(WORK)

    facts = trends.collect()
    print("facts: {} repos, {} releases".format(
        len(facts.get("repos", [])), len(facts.get("releases", []))), flush=True)
    if facts.get("repos_error"):
        print("repo fetch problem: " + facts["repos_error"], flush=True)

    subject = pick_subject(facts)
    snippet = None
    if subject:
        got = trends.readme_snippet(subject["name"])
        if got.get("error"):
            print("no README command for {}: {}".format(
                subject["name"], got["error"]), flush=True)
        else:
            snippet = got
            print("README command: {} lines ({})".format(
                len(got["lines"]), got["lang"]), flush=True)
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    script = None
    if subject and key:
        try:
            script = write_script(key, subject, facts, snippet)
            print("script written by Claude about " + subject["name"], flush=True)
        except Exception as exc:
            print("generation failed ({}) - using the dev bank".format(exc), flush=True)
    if script is None:
        script = fallback(subject)
        print("using the dev bank", flush=True)

    rating = ms.rate_hook(script["text"])
    if rating:
        print("hook: {} ({}) via {}".format(
            rating["verdict"], rating["band"], rating["formula"]), flush=True)

    if snippet:
        script["_snippet"] = snippet
        script["_source_url"] = subject["url"].replace("https://", "")

    out = Path("dev_short.mp4")
    length = build(script, facts, out)
    print("built {:.1f}s video".format(length), flush=True)

    if os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes"):
        print("DRY_RUN set - built but not uploaded", flush=True)
        print("title:    " + script["title"], flush=True)
        print("headline: " + script["headline"], flush=True)
        print("script:   " + script["text"], flush=True)
        return

    vid = upload(out, script, facts)
    remember(script["title"])
    if subject:
        remember(subject["name"])
    (WORK / "published.txt").write_text(
        "https://youtu.be/" + vid + "\n" + script["title"] + "\n", encoding="utf-8")
    print("https://youtu.be/" + vid, flush=True)
    print("PUBLISHED as " + CFG.get("privacy", "private"), flush=True)


if __name__ == "__main__":
    main()
