# Vendored files

`hooks.json` and `hookscore.py` are copied unchanged from
[Jakeschincariol/youtube-agent-skill](https://github.com/Jakeschincariol/youtube-agent-skill)
at commit `a2feb21`, under the MIT licence reproduced in `LICENSE-hookscore`.

They are vendored rather than installed because that project is a set of
interactive Claude skills meant to run on a laptop. This pipeline runs
unattended on GitHub Actions, where nothing interactive can run. Both files
are plain Python 3 and JSON with no dependencies, so they work offline inside
a workflow run.

How they are used, in `scripts/make_short.py`:

- `hooks.json` supplies the opening-line rules and three of its 21 hook shapes
  to the prompt sent to Claude, so generated scripts open with a hook rather
  than a summary.
- `hookscore.py` scores the first sentence of the result. A script scoring
  WEAK is regenerated once, and the better of the two attempts is published.

Worth knowing what the score is and is not. Its author states it was
calibrated on 74 real short-form hooks, and that while it separates
deliberately bad hooks from real ones well, it separates a given creator's
hits from their own misses barely at all. Treat a low score as a reason to
look again, never a high score as a promise.
