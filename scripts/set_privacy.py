"""One-off: set the privacyStatus of specific existing uploads.

Reads video IDs from the VIDEO_IDS env var (comma separated) and the target
state from PRIVACY. Fetches each video's current status first and sends it
back whole, so fields we are not changing are preserved rather than reset.
"""
import os
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

TARGET = os.environ.get("PRIVACY", "public")
IDS = [v.strip() for v in os.environ.get("VIDEO_IDS", "").split(",") if v.strip()]

if not IDS:
    sys.exit("VIDEO_IDS is empty - nothing to do")

creds = Credentials(
    None,
    refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
    client_id=os.environ["YOUTUBE_CLIENT_ID"],
    client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
    token_uri="https://oauth2.googleapis.com/token",
)
creds.refresh(Request())
yt = build("youtube", "v3", credentials=creds)

found = yt.videos().list(part="status,snippet", id=",".join(IDS)).execute()
items = {i["id"]: i for i in found.get("items", [])}

for vid in IDS:
    item = items.get(vid)
    if not item:
        print("SKIP " + vid + " - not found on this channel")
        continue
    status = dict(item["status"])
    was = status.get("privacyStatus")
    if was == TARGET:
        print("OK   " + vid + " - already " + TARGET)
        continue
    status["privacyStatus"] = TARGET
    status.pop("publishAt", None)
    try:
        yt.videos().update(part="status", body={"id": vid, "status": status}).execute()
    except HttpError as exc:
        if exc.resp.status == 403 and b"insufficientPermissions" in exc.content:
            sys.exit(
                "403 insufficient scopes.\n"
                "The stored refresh token carries youtube.upload, which can create\n"
                "videos but cannot modify ones that already exist. Changing privacy\n"
                "needs https://www.googleapis.com/auth/youtube.\n"
                "Fix: re-run the OAuth consent flow requesting that scope and replace\n"
                "the YOUTUBE_REFRESH_TOKEN secret. Until then, change privacy on\n"
                "existing videos by hand in YouTube Studio.\n"
                "New uploads are unaffected - they use config.json privacy."
            )
        raise
    print("DONE " + vid + " - " + str(was) + " -> " + TARGET)
    print("     https://youtu.be/" + vid)
