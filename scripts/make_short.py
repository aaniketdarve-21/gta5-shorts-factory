#!/usr/bin/env python3
"""Build and publish one GTA 5 YouTube Short.

Runs entirely on GitHub Actions. No human needed.

  1. pull gameplay footage from this repo's GitHub Release
  2. choose a script (Claude API when ANTHROPIC_API_KEY is set, else the bank in config.json)
  3. speak it with edge-tts, keeping per-word timings
  4. cut several random gameplay segments to the voiceover length (jump cuts)
  5. render 1080x1920 with a blurred fill and burned-in captions
  6. upload to YouTube, crediting the footage creator as CC BY requires
"""

import asyncio
import json
import os
import random
import subprocess
import urllib.request
from pathlib import Path

import edge_tts
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
REPO = os.environ.get("GITHUB_REPOSITORY", "aaniketdarve-21/gta5-shorts-factory")
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def sh(*cmd):
    printable = " ".join(str(c) for c in cmd)
    print("+ " + printable[:400], flush=True)
    subprocess.run([str(c) for c in cmd], check=True)


def duration_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def fetch_footage(entry):
    dest = WORK / entry["file"]
    if dest.exists():
        return dest
    url = "https://github.com/{}/releases/download/{}/{}".format(
        REPO, entry["release_tag"], entry["file"])
    print("downloading " + url, flush=True)
    urllib.request.urlretrieve(url, dest)
    print("got {:.1f} MB".format(dest.stat().st_size / 1e6), flush=True)
    return dest


def generate_script(api_key, seed):
    prompt = (
        "Write a voiceover script for a YouTube Short about Grand Theft Auto 5.\n"
        "Rules:\n"
        "- 80 to 100 words, meant to be read aloud in about 35 seconds\n"
        "- open with a hook in the very first sentence\n"
        "- state only things about GTA 5 you are confident are true\n"
        "- plain spoken sentences: no emojis, no markdown, no stage directions\n"
        "- choose a different angle from this one: " + seed["title"] + "\n\n"
        "Reply with JSON only, shaped {\"title\": \"...\", \"text\": \"...\"}"
    )
    body = json.dumps({
        "model": CFG.get("model", "claude-haiku-5-5"),
        "max_tokens": 800,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    raw = payload["content"][0]["text"].strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    out = json.loads(raw)
    out.setdefault("tags", seed.get("tags", []))
    return out


def pick_script():
    seed = random.choice(CFG["scripts"])
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        print("no ANTHROPIC_API_KEY set - using the script bank", flush=True)
        return seed
    try:
        fresh = generate_script(key, seed)
        print("script written by Claude", flush=True)
        return fresh
    except Exception as exc:
        print("Claude generation failed ({}) - using the bank".format(exc), flush=True)
        return seed


async def _speak(text, voice, rate, out_path):
    words = []
    comm = edge_tts.Communicate(text, voice, rate=rate)
    with open(out_path, "wb") as fh:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                fh.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({
                    "word": chunk["text"],
                    "start": chunk["offset"] / 10000000.0,
                    "end": (chunk["offset"] + chunk["duration"]) / 10000000.0,
                })
    return words


def voiceover(text, out_path):
    cfg = CFG["voice"]
    for voice in (cfg.get("name", "en-US-AndrewNeural"), "en-US-GuyNeural"):
        try:
            words = asyncio.run(_speak(text, voice, cfg.get("rate", "+0%"), out_path))
            if words:
                print("voiceover ok with {} ({} words)".format(voice, len(words)), flush=True)
                return words
        except Exception as exc:
            print("voice {} failed: {}".format(voice, exc), flush=True)
    raise RuntimeError("every TTS voice failed")


def ass_time(t):
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return "{}:{:02d}:{:02d}.{:02d}".format(h, m, s, cs)


def write_captions(words, path):
    c = CFG["captions"]
    per = max(1, int(c.get("words_per_group", 3)))
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Pop,DejaVu Sans,{size},&H00FFFFFF,&H000000FF,&H00101010,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,7,3,2,70,70,{mv},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    ).format(size=int(c.get("font_size", 86)), mv=int(c.get("margin_v", 300)))

    rows = []
    for i in range(0, len(words), per):
        group = words[i:i + per]
        text = " ".join(w["word"] for w in group).strip()
        if not text:
            continue
        if c.get("uppercase", True):
            text = text.upper()
        for bad in ("\\", "{", "}"):
            text = text.replace(bad, "")
        rows.append("Dialogue: 0,{},{},Pop,,0,0,0,,{}".format(
            ass_time(group[0]["start"]), ass_time(group[-1]["end"]), text))
    path.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    print("wrote {} caption lines".format(len(rows)), flush=True)


def build_gameplay(source, total_seconds, out_path):
    v = CFG["video"]
    n = max(1, int(v.get("segments", 5)))
    seg = total_seconds / n
    src_len = duration_of(source)
    latest = src_len - seg - 1.0
    if latest <= 1.0:
        starts = [0.0] * n
    else:
        starts = sorted(random.uniform(0.0, latest) for _ in range(n))

    parts = []
    for idx, start in enumerate(starts):
        part = WORK / "seg{:02d}.mp4".format(idx)
        sh("ffmpeg", "-y", "-ss", "{:.3f}".format(start), "-i", source,
           "-t", "{:.3f}".format(seg), "-an",
           "-vf", "scale=1280:-2,fps=30,setsar=1",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", part)
        parts.append(part)

    listing = WORK / "segments.txt"
    listing.write_text("".join("file '{}'\n".format(p.name) for p in parts), encoding="utf-8")
    sh("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", out_path)
    return out_path


def render(gameplay, voice_path, captions, out_path):
    blur = int(CFG["video"].get("blur_strength", 40))
    chain = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,boxblur={}:3[bgb];"
        "[fg]scale=1080:-2[fgs];"
        "[bgb][fgs]overlay=(W-w)/2:(H-h)/2[comp];"
        "[comp]subtitles={}[vout]"
    ).format(blur, captions.name)
    sh("ffmpeg", "-y", "-i", gameplay, "-i", voice_path,
       "-filter_complex", chain,
       "-map", "[vout]", "-map", "1:a",
       "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "192k", "-shortest",
       "-movflags", "+faststart", out_path)


def upload(video_path, script, footage):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
    )
    creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds)

    title = script["title"]
    if "#shorts" not in title.lower():
        title = title + " #Shorts"
    tags = script.get("tags", [])
    description = (
        script["text"] + "\n\n"
        "Gameplay footage by " + footage["credit"] + "\n"
        + footage["source_url"] + "\n"
        "Used under the Creative Commons Attribution licence (CC BY).\n\n"
        + " ".join("#" + t for t in tags)
    )

    body = {
        "snippet": {
            "title": title[:95],
            "description": description[:4900],
            "categoryId": "20",
            "tags": tags[:15],
        },
        "status": {
            "privacyStatus": CFG.get("privacy", "private"),
            "selfDeclaredMadeForKids": False,
        },
    }
    request = yt.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(str(video_path), chunksize=-1, resumable=True),
    )
    return request.execute()["id"]


def main():
    if not CFG.get("enabled", True):
        print("config.enabled is false - stopping without publishing")
        return

    WORK.mkdir(exist_ok=True)
    footage = random.choice(CFG["footage"])
    source = fetch_footage(footage)
    os.chdir(WORK)

    script = pick_script()
    print("title: " + script["title"], flush=True)

    words = voiceover(script["text"], Path("voice.mp3"))
    speech = max(w["end"] for w in words) + 0.7
    print("voiceover runs {:.1f}s".format(speech), flush=True)
    if speech > 58:
        print("WARNING: over 58s, YouTube may not file this as a Short", flush=True)

    write_captions(words, Path("captions.ass"))
    build_gameplay(source, speech, Path("gameplay.mp4"))
    render(Path("gameplay.mp4"), Path("voice.mp3"), Path("captions.ass"), Path("short.mp4"))
    print("rendered {:.1f}s".format(duration_of("short.mp4")), flush=True)

    video_id = upload(Path("short.mp4"), script, footage)
    print("")
    print("PUBLISHED as " + CFG.get("privacy", "private"))
    print("https://youtu.be/" + video_id)
    print("https://studio.youtube.com/video/" + video_id + "/edit")


if __name__ == "__main__":
    main()
