# Pitch card — three slides, one page

## Slide 1 — one line, one tagline

> ### Hermes Live Director
>
> **Hermes turns natural language into safe, reversible OBS actions.**

## Slide 2 — safety card (three bullets, in this order)

> ### Safety by design
>
> - **No accidental live start.**
>   `/live start` only *arms* the public broadcast.  The user types
>   `/live confirm` (or says "yes do it") within five minutes, or the
>   request quietly expires.  Fifty-seven tools, exactly one path to
>   on-air.
>
> - **Dry-run before apply.**
>   Every mutating command accepts `dry_run: true` and returns the
>   exact before → after diff.  Every scene build, template apply, and
>   overlay install prints a plan the user confirms before anything
>   changes in OBS.
>
> - **Rollback available.**
>   The user's previous scene collection is remembered automatically.
>   `/live template restore` (or just "undo that") puts them back where
>   they started.  Stream keys never reach the model or the audit log.

## Slide 3 — honest what-and-what-not (optional, if the deck allows)

> ### What's actually in the MVP
>
> | Done today | Future work |
> |---|---|
> | Natural-language intent router (English) | Multimodal screenshot analysis |
> | Scene build engine (plan / apply / restore) | Site-specific adapters (Hexeum, Own3D) |
> | Overlay-pack fetch + license gate | Full Desktop control deck (polished UI) |
> | Voice-first OBS actions | Multi-language (SR / HR / etc.) |
> | 170 tests, zero stream-key leaks | LLM-powered style matching ("anime", "retro") |
>
> Transparent about scope.  Shipped the safety and reversibility rails
> first.  The rest is roadmap, not pitch slack.

---

## Why these three slides

Judges see thirty of these a day.  The second half of every slot is
them deciding which project to remember.  The three things worth
remembering about this one:

1. **The problem it names.**  OBS is the single hardest piece of
   software a non-technical streamer ever has to configure.  Saying
   "I want a gaming setup" into a mic is a wildly better UX than the
   OBS scene collection UI.
2. **The one word nobody else is saying.**  "Safe."  Every hackathon
   project auto-does something.  Almost none auto-*rolls-back*.
3. **The one claim we don't make.**  We don't say the model understands
   every pixel of a screenshot.  We say it understands intent and
   turns it into a plan the user can read.  That claim is true and
   proveable in the demo.

## Pitfalls to avoid in Q&A

- Don't list features.  List capabilities.  ("It can build a scene
  collection from a URL" → "It can take a reference and make yours
  look like it, reversibly.")
- Don't quote test counts unless asked.  170 is nice; nobody cares in
  a 75-second room.
- Don't promise multimodal if asked.  Say "next version" and pivot to
  the reversibility story.
- Don't demo live.  The pre-recorded video beats a projector every
  time.

## Contact / repo footer

> Source: `C:\Users\AI\Desktop\Hermes OBS\` (local git, 11 commits,
> HEAD `ba14c7d`).  Submission archive: `hermes-live-director-final.zip`,
> SHA-256 `30dcafa7…280ab706f`.
