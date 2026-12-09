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

## Seed rotation

`random.choice` over the script bank has no memory, and script 1 of 8 went out
twice in the first four videos. Seeds are now tracked in `state.json`, which
the publish workflow commits back after each successful upload. `pick_seed()`
only considers entries absent from that list, so all eight are used before any
repeat. Verified over a simulated ten runs: eight distinct, then the cycle
restarts.

If `state.json` is ever deleted the rotation simply starts over - it is a
convenience, not a source of truth.

## Hook scoring

`vendor/` holds two MIT-licensed files from Jakeschincariol/youtube-agent-skill.
See `vendor/README.md` for what they do and for the author's own caveat about
what the score means. Scored against the existing bank, all eight entries come
out WEAK (32-41), which is a fair reading: they open with a summary sentence
rather than a hook. That is what the Claude-generated path is meant to fix, and
it stays dormant until ANTHROPIC_API_KEY is set.

## Running it from a phone

Issue #2 is the control panel. Commenting `/short`, `/status`, `/pause`,
`/resume`, `/public`, `/private` or `/rate <n>` there drives the channel from
the GitHub mobile app. `scripts/control.py` applies the command, commits
`config.json` when it changed, and replies on the issue.

Both comment-driven workflows check `github.event.comment.user.login ==
github.repository_owner`. Before that check existed, any stranger could have
commented `/short` on this public repo and published to the channel.

## GitHub's scheduler is not reliable here

Neither cron fired on 2026-12-09, while workflow_dispatch and issue_comment ran
fine all day. An external backstop now dispatches the workflow about 40 minutes
after each slot with `scheduled=true`, and the `gate` job skips the slot when a
run already succeeded in the previous 5 hours, so the two schedulers cannot
double-post.
