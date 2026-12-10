#!/usr/bin/env python3
"""Build and publish one GTA 5 YouTube Short.

Runs entirely on GitHub Actions. No human needed.

  1. pull gameplay footage from this repo's GitHub Release
  2. choose a script (Claude API when ANTHROPIC_API_KEY is set, else the bank in config.json)
  3. speak it with Piper, keeping per-word timings
  4. cut several random gameplay segments to the voiceover length (jump cuts)
  5. render 1080x1920 with a blurred fill and burned-in captions
  6. upload to YouTube, crediting the footage creator as CC BY requires
"""

import json
import os
import random
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
REPO = os.environ.get("GITHUB_REPOSITORY", "aaniketdarve-21/gta5-shorts-factory")
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
STATE = ROOT / "state.json"
VENDOR = ROOT / "vendor"
sys.path.insert(0, str(VENDOR))


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"recent_titles": []}


def remember(title):
    """Record a published seed so the next runs pick a different one."""
    state = load_state()
    recent = [t for t in state.get("recent_titles", []) if t != title]
    recent.append(title)
    keep = max(1, len(CFG["scripts"]) - 1)
    state["recent_titles"] = recent[-keep:]
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print("state: " + str(len(state["recent_titles"])) + " recent seeds recorded", flush=True)


def hook_guidance(count=3):
    """A few of the 21 hook formulas, to steer the opening line."""
    try:
        data = json.loads((VENDOR / "hooks.json").read_text(encoding="utf-8"))
    except Exception:
        return ""
    picks = random.sample(data["hooks"], min(count, len(data["hooks"])))
    lines = ["Rules for the opening line:"]
    lines += ["- " + r for r in data.get("rules", [])]
    lines.append("")
    lines.append("Use whichever of these hook shapes fits the fact best:")
    for h in picks:
        lines.append("- " + h["name"] + ": " + h["shape"])
        lines.append("  example: " + h["example"])
    return "\n".join(lines) + "\n\n"


def rate_hook(text):
    """Score the first sentence with the vendored hook scorer."""
    try:
        import hookscore
    except Exception:
        return None
    first = re.split(r"(?<=[.!?])\s+", text.strip())[0]
    try:
        _parts, verdict, name, _hits = hookscore.score(first)
    except Exception:
        return None
    return {"verdict": verdict, "band": hookscore.band(verdict), "formula": name, "line": first}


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
        hook_guidance() +
        "Write a voiceover script for a YouTube Short about Grand Theft Auto 5.\n"
        "Voice: a mate telling you something over a game, fast and a bit chaotic.\n"
        "Not a documentary narrator. Never formal.\n"
        "Rules:\n"
        "- 80 to 100 words, read aloud in about 35 seconds\n"
        "- short punchy sentences. Fragments are good. Vary the length hard.\n"
        "- talk straight to the viewer as 'you' in the first six words\n"
        "- the first sentence is the hook. Build it to hit all five of these,\n"
        "  because the weakest one decides how good the hook is:\n"
        "  say 'you' inside the first six words; keep it 9 to 24 words; name a\n"
        "  real number or a real in-game place; use a word of consequence such as\n"
        "  never, lose, miss, stop or before; and leave the gap open with but,\n"
        "  almost, nobody or why. Never write 'because' in the hook - it closes\n"
        "  the loop you just opened.\n"
        "- land one surprising thing, not three. Build to it, do not front-load it.\n"
        "- state only things about GTA 5 you are confident are true, and never\n"
        "  invent a number, a date or a name to sound specific\n"
        "- no emojis, no markdown, no stage directions, no 'in this video'\n"
        "- no sign-off, no 'subscribe', no 'let me know in the comments'\n"
        "- choose a different angle from this one: " + seed["title"] + "\n\n"
        "Reply with JSON only, shaped {\"title\": \"...\", \"text\": \"...\"}"
    )
    body = json.dumps({
        "model": CFG.get("model", "claude-haiku-5-5"),
        # Room for a thinking block AND the JSON. At 800 the whole budget
        # went on reasoning, the reply carried no text block at all, and the
        # old payload["content"][0]["text"] raised KeyError: 'text' every run.
        "max_tokens": 3000,
        "system": "You reply with a single JSON object and nothing else. "
                  "No preamble, no markdown fences, no commentary.",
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
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError("API {}: {}".format(exc.code, detail))

    # Join every text block rather than indexing content[0]: the reply can
    # lead with a thinking block, which has no "text" key.
    raw = "".join(c.get("text", "") for c in payload.get("content", [])
                  if c.get("type") == "text").strip()
    if not raw:
        raise RuntimeError("empty reply; stop_reason={} content_types={}".format(
            payload.get("stop_reason"),
            [c.get("type") for c in payload.get("content", [])]))
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    out = json.loads(raw)
    out.setdefault("tags", seed.get("tags", []))
    return out


def pick_seed():
    """Choose a bank entry that has not been used recently."""
    recent = load_state().get("recent_titles", [])
    fresh = [s for s in CFG["scripts"] if s["title"] not in recent]
    if not fresh:
        print("every seed used recently - starting the rotation over", flush=True)
        fresh = CFG["scripts"]
    print("{} of {} seeds unused".format(len(fresh), len(CFG["scripts"])), flush=True)
    return random.choice(fresh)


def pick_script():
    seed = pick_seed()
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        print("no ANTHROPIC_API_KEY set - using the script bank", flush=True)
        rating = rate_hook(seed["text"])
        if rating:
            print("hook: {} ({}) via {}".format(
                rating["verdict"], rating["band"], rating["formula"]), flush=True)
        return seed

    best = None
    for attempt in (1, 2):
        try:
            cand = generate_script(key, seed)
        except Exception as exc:
            print("Claude generation failed ({}: {})".format(
                type(exc).__name__, exc), flush=True)
            break
        rating = rate_hook(cand["text"])
        if rating:
            print("attempt {} hook: {} ({}) via {}".format(
                attempt, rating["verdict"], rating["band"], rating["formula"]), flush=True)
            cand["_hook"] = rating["verdict"]
        if best is None or cand.get("_hook", 0) > best.get("_hook", 0):
            best = cand
        if not rating or rating["band"] != "WEAK":
            break
        print("weak hook - regenerating once", flush=True)

    if best is None:
        print("falling back to the bank", flush=True)
        return seed
    best.pop("_hook", None)
    # Dedup is keyed on the bank seed, not the title Claude invents. Storing
    # the generated title left the seed looking unused, so the same seed came
    # round again and again as near-identical videos.
    best["_seed"] = seed["title"]
    print("script written by Claude", flush=True)
    return best


_PIPER = {}


def piper_setup():
    """Locate the piper CLI and work out this version's flag spellings."""
    if _PIPER:
        return _PIPER
    for base in (["piper"], ["python3", "-m", "piper"]):
        try:
            res = subprocess.run(base + ["--help"], capture_output=True,
                                 text=True, timeout=180)
        except Exception:
            continue
        help_text = (res.stdout or "") + (res.stderr or "")
        if "--model" not in help_text:
            continue
        _PIPER["cmd"] = base
        _PIPER["out"] = "--output-file" if "--output-file" in help_text else "--output_file"
        _PIPER["scale"] = "--length-scale" if "--length-scale" in help_text else "--length_scale"
        print("piper: {} ({})".format(" ".join(base), _PIPER["out"]), flush=True)
        return _PIPER
    raise RuntimeError("piper CLI not found on PATH")


def ensure_voice_model():
    v = CFG["voice"]
    model = WORK / "voice.onnx"
    conf = WORK / "voice.onnx.json"
    if model.exists() and conf.exists():
        return model
    candidates = [(v["model_url"], v["config_url"])]
    if v.get("fallback_model_url"):
        candidates.append((v["fallback_model_url"], v["fallback_config_url"]))
    for model_url, config_url in candidates:
        try:
            print("fetching voice " + model_url.rsplit("/", 1)[-1], flush=True)
            urllib.request.urlretrieve(model_url, model)
            urllib.request.urlretrieve(config_url, conf)
            print("voice model {:.1f} MB".format(model.stat().st_size / 1e6), flush=True)
            return model
        except Exception as exc:
            print("voice download failed: {}".format(exc), flush=True)
    raise RuntimeError("could not download a piper voice")


def piper_say(text, model, out_wav, scale):
    p = piper_setup()
    cmd = p["cmd"] + ["--model", str(model), p["scale"], str(scale),
                      p["out"], str(out_wav)]
    proc = subprocess.run(cmd, input=text, text=True, capture_output=True, timeout=600)
    tail = (proc.stderr or "")[-400:]
    if proc.returncode != 0:
        raise RuntimeError("piper exited {}: {}".format(proc.returncode, tail))
    if not out_wav.exists() or out_wav.stat().st_size < 2000:
        raise RuntimeError("piper wrote no audio: {}".format(tail))


def voiceover(text, out_path):
    """Speak the script locally with piper.

    Piper gives no word timings, so each sentence is synthesised on its own
    and words are spread across that sentence's measured length. Drift is
    bounded inside a sentence instead of accumulating over the whole script.
    """
    model = ensure_voice_model()
    cfg = CFG["voice"]
    scale = float(cfg.get("length_scale", 1.0))
    gap = float(cfg.get("sentence_gap", 0.15))

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    if not sentences:
        raise RuntimeError("script had no sentences")

    pieces = []
    words = []
    clock = 0.0

    for idx, sentence in enumerate(sentences):
        raw = WORK / "say{:02d}.wav".format(idx)
        piper_say(sentence, model, raw, scale)
        speech = duration_of(raw)

        padded = WORK / "pad{:02d}.wav".format(idx)
        sh("ffmpeg", "-y", "-i", raw, "-af", "apad=pad_dur={:.3f}".format(gap), padded)
        pieces.append(padded)

        tokens = sentence.split()
        weights = [len(t) + 1 for t in tokens]
        total = float(sum(weights)) or 1.0
        cursor = clock
        for token, weight in zip(tokens, weights):
            span = speech * weight / total
            words.append({"word": token, "start": cursor, "end": cursor + span})
            cursor += span
        clock += speech + gap

    listing = WORK / "voice_parts.txt"
    listing.write_text("".join("file '{}'\n".format(x.name) for x in pieces),
                       encoding="utf-8")
    sh("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", listing,
       "-c:a", "libmp3lame", "-b:a", "192k", out_path)

    print("voiceover: {} sentences, {} words, {:.1f}s".format(
        len(sentences), len(words), clock), flush=True)
    return words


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

    if os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes"):
        print("DRY_RUN set - built but not uploaded", flush=True)
        print("seed:   " + script.get("_seed", script["title"]), flush=True)
        print("title:  " + script["title"], flush=True)
        print("script: " + script["text"], flush=True)
        return

    video_id = upload(Path("short.mp4"), script, footage)
    remember(script.get("_seed", script["title"]))
    (WORK / "published.txt").write_text(
        "https://youtu.be/" + video_id + "\n" + script["title"] + "\n",
        encoding="utf-8")
    print("")
    print("PUBLISHED as " + CFG.get("privacy", "private"))
    print("https://youtu.be/" + video_id)
    print("https://studio.youtube.com/video/" + video_id + "/edit")


if __name__ == "__main__":
    main()
