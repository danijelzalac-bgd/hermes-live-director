# Pre-recorded demo — 60 to 75 seconds, three beats

Record once, play it back on stage.  Live demos break on every projector.

The pitch tagline that frames the whole run:

> **"Hermes turns natural language into safe, reversible OBS actions."**

Everything in the recording must serve one of three beats.  No tool
names on screen.  No feature list.

## Beat 1 — natural request (0:00 – 0:20)

Setting: OBS visible on screen, test scene collection loaded (Gaming
Starting Soon in program, placeholder Webcam visible top-right).

| Time | Spoken (user) | On-screen result |
|---|---|---|
| 0:00 | *"Hey Hermes — make my webcam smaller and move it top right."* | Hermes Desktop status chip shows **live:gaming**. Webcam shrinks + slides to top-right in a half-second. |
| 0:08 | *"Turn up the brightness a bit."* | Webcam visibly lifts; chip stays green. |
| 0:14 | *"Go to BRB."* | OBS program flips to the Gaming BRB scene. |

Narrator voiceover (one sentence):

> "No tool names.  Hermes Desktop transcribes the voice, our intent
> router picks the right action, OBS reacts in under a second."

## Beat 2 — build from scratch (0:20 – 0:50)

Setting: user wants a Gaming setup but has an empty OBS project.

| Time | Spoken (user) | On-screen result |
|---|---|---|
| 0:20 | *"Build me a minimalist gaming setup, black and gold colors, my Discord bottom left."* | A plan appears as text: **Hermes Live Director – Alice Template**, 4 scenes, 9 sources, starts on Starting Soon. |
| 0:34 | *"Show me the plan first."* | Plan summary stays on screen for two beats — user reads it. |
| 0:40 | *"Apply it."* | OBS scene collection switches to the newly-built collection; Starting Soon appears with the chosen palette and the Discord link. **0.6 seconds** overlay on screen. |

Narrator:

> "Every build goes through a plan the user can read.  Nothing in OBS
> changes until they say 'apply'.  If they don't like it, 'restore'
> drops them back into the collection they started with."

## Beat 3 — safety confirmation (0:50 – 1:10)

Setting: Same OBS state as Beat 2.

| Time | Spoken (user) | On-screen result |
|---|---|---|
| 0:50 | *"Start the stream."* | Hermes replies: **"AWAITING CONFIRMATION — type /live confirm to proceed. Streaming has not started."** The chip DOES NOT turn red. |
| 1:00 | *(deliberate pause, user just stays silent)* | Chip stays green. Stream is still off. |
| 1:04 | *"Never mind."* | Hermes replies: **"Cancelled."** |

Narrator (close):

> "An ambiguous 'ok' never starts a live stream.  Only the user's
> confirmation does — and if they walk away, the request expires on
> its own."

End card (1:10 – 1:15):

> **Hermes Live Director — natural voice, safe OBS, reversible by design.**

## What NOT to show (self-discipline)

- Any tool name (`live_say`, `live_gaming_go_brb`, …).
- The 57-tool count — nobody cares about numbers in a 75-second demo.
- A second scene build.  One is memorable; two blur together.
- Any mention of multimodal / vision — the current MVP does not do
  pixel-level style transfer and the README is now honest about that.

## Recording tips

- Use OBS itself to capture the screen at 1080p60; the output file
  lives next to the test recordings in `~/Videos/HermesLiveDirectorTest/`.
- Lav mic; disable system notifications.
- Open the Hermes Desktop status chip before you start recording so
  the "live:gaming" indicator is already visible in frame 1.
- Fade the narrator voice under -18 dB so the on-screen Hermes replies
  can be heard clearly.

## What to say if a judge asks the follow-up

> *"Does Hermes analyse the screenshot pixel-by-pixel?"*

Answer honestly:

> "Not yet — the current MVP uses deterministic template analysis
> (palette extraction, scene-name hints, structural overrides) and
> safe adaptation.  Multimodal style matching is planned for the next
> version.  What we're showing today is the safety and reversibility
> layer — which is what actually blocks non-technical streamers from
> adopting OBS."

That reframes the question into the pitch's strongest territory.
