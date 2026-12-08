import os
import subprocess

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

CLIP = "smoke_test.mp4"


def render_clip():
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=0x1a1a2e:s=1080x1920:d=5",
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-shortest",
        CLIP,
    ], check=True)


def main():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
    )
    creds.refresh(Request())
    print("[1/4] token refresh ok")

    youtube = build("youtube", "v3", credentials=creds)

    me = youtube.channels().list(part="snippet", mine=True).execute()
    print(f"[2/4] authenticated as channel: {me['items'][0]['snippet']['title']}")

    render_clip()
    print("[3/4] clip rendered")

    request = youtube.videos().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": "pipeline smoke test - safe to delete",
                "description": "Automated smoke test. Safe to delete.",
                "categoryId": "20",
            },
            "status": {
                "privacyStatus": "unlisted",
                "selfDeclaredMadeForKids": False,
            },
        },
        media_body=MediaFileUpload(CLIP, chunksize=-1, resumable=True),
    )
    video_id = request.execute()["id"]
    print(f"[4/4] uploaded: {video_id}")

    status = youtube.videos().list(part="status", id=video_id).execute()
    actual = status["items"][0]["status"]["privacyStatus"]

    print("")
    print("requested privacy : unlisted")
    print(f"actual privacy    : {actual}")
    if actual == "unlisted":
        print("RESULT: no private-lock. This project can publish publicly.")
    else:
        print("RESULT: private-lock is ACTIVE. Auto-publishing blocked without an audit.")
    print(f"https://studio.youtube.com/video/{video_id}/edit")


if __name__ == "__main__":
    main()
