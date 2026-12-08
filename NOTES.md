# Operating notes

Hard-won facts. Each of these cost real debugging time. Do not relitigate them.

## Settled

1. **edge-tts does not work on GitHub Actions.** Microsoft blocks datacenter
   IPs. The socket opens, no audio arrives, and no error is raised. Piper
   (offline) is used instead. Do not switch back.

2. **yt-dlp is unreliable on Actions.** YouTube bot-blocks runner IPs. Footage
   is downloaded on the laptop and uploaded to GitHub Releases, then pulled
   from the release by the workflow.

3. **CC BY attribution in the description is mandatory** while third-party
   footage is used. It is the licence condition, not a style choice. The real
   fix is own recordings, which need no credit.

4. **API uploads are not force-locked to private.** Verified Dec 2026.

5. **The stored refresh token has `youtube.upload` scope only.** That scope can
   create new videos but cannot modify existing ones. So:
   - `config.json` -> `privacy` controls **new** uploads. Works.
   - Changing privacy on an **already uploaded** video returns
     `403 insufficientPermissions`. See below.

## Changing privacy on videos already uploaded

`scripts/set_privacy.py` and the "Set privacy on existing videos" workflow are
written and correct, but blocked by item 5. To unblock, re-run the OAuth consent
flow requesting `https://www.googleapis.com/auth/youtube` (instead of, or in
addition to, `youtube.upload`) and replace the `YOUTUBE_REFRESH_TOKEN` secret.
That requires signing in as `darveaniket@gmail.com`, so only the channel owner
can do it.

Until then, flip existing videos by hand in YouTube Studio - it takes seconds
on the mobile app.

## Rate

One footage clip and eight rotating scripts. At 2 posts/day the footage and
narration repeat after about four days. At 5 posts/day they repeat inside two
days, which is the pattern YouTube's inauthentic-content screening looks for.
Raise the rate only after adding footage clips and more scripts.
