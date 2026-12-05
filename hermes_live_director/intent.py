"""Natural-language intent router for voice-first OBS control.

Users never type tool names.  Hermes Desktop transcribes their speech,
hands the raw text to `live_say`, and this module decides which tool
to call.

Design:

- Deterministic phrase bank (not an LLM): one intent = many English
  phrasings, matched against a normalised utterance.  Easy to extend,
  easy to test, zero network hop per call.
- Normalisation handles the usual speech-to-text noise: smart quotes,
  stray punctuation, extra spaces, common homophone errors, filler
  words ("please", "could you", "i want you to", "hey hermes").
- Confidence scoring + ambiguity detection: when two intents tie or
  nothing hits with real signal, the caller gets a clarification hint
  instead of a wrong action.
- Destructive / public actions (start / stop stream) are TAGGED so the
  live_say tool can refuse to execute them on vague utterances and
  route through the existing `/live confirm` box.

Slash commands (`/live gaming_go_brb` etc.) still work: `live_say`
is the natural-language fallback layer, never the only path.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable


# -- normalisation --------------------------------------------------------
_FILLER = (
    r"\b(hey|hi|ok|okay|please|pls|could you|can you|would you|"
    r"will you|i want (you )?to|i'?d like (you )?to|let'?s|"
    r"go ahead and|just|now|right now|hermes|live director|"
    r"the director)\b"
)
_FILLER_RE = re.compile(_FILLER, re.IGNORECASE)

# Common speech-to-text quirks and gamer slang normalised into one form.
_PHONETIC = [
    (re.compile(r"\bweb\s*cam\b", re.IGNORECASE), "webcam"),
    (re.compile(r"\bmike\b", re.IGNORECASE), "mic"),
    (re.compile(r"\bmicrofone\b", re.IGNORECASE), "microphone"),
    (re.compile(r"\bmicro\s*phone\b", re.IGNORECASE), "microphone"),
    (re.compile(r"\boh\s?b\s?s\b", re.IGNORECASE), "obs"),
    (re.compile(r"\bdesk\s*top\b", re.IGNORECASE), "desktop"),
    (re.compile(r"\bbe right back\b", re.IGNORECASE), "brb"),
    (re.compile(r"\bbrite ?ness\b", re.IGNORECASE), "brightness"),   # STT drop
    (re.compile(r"\bcontr ?ast\b", re.IGNORECASE), "contrast"),
    (re.compile(r"\bsat ?uration\b", re.IGNORECASE), "saturation"),
    (re.compile(r"\bre ?play\b", re.IGNORECASE), "replay"),
    (re.compile(r"\bre ?cord ?ing\b", re.IGNORECASE), "recording"),
    (re.compile(r"\bgameplay\b", re.IGNORECASE), "gaming"),
    (re.compile(r"\bgamer\s*mode\b", re.IGNORECASE), "gaming"),
    # Gamer shorthand
    (re.compile(r"\bcam\b", re.IGNORECASE), "webcam"),
    (re.compile(r"\binter mission\b", re.IGNORECASE), "intermission"),
    (re.compile(r"\bgo ?live\b", re.IGNORECASE), "go live"),
    # Numeric words -> digits for pattern reuse
    (re.compile(r"\btwo\b", re.IGNORECASE), "2"),
    (re.compile(r"\bthree\b", re.IGNORECASE), "3"),
]


def normalise(text: str) -> str:
    """Lower-case, strip diacritics, collapse whitespace and filler words.

    Idempotent: ``normalise(normalise(x)) == normalise(x)``.
    """
    if text is None:
        return ""
    # Drop diacritics (é → e) and smart quotes.
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    # Apply phonetic fixups first so the filler regex sees the clean form.
    for rx, repl in _PHONETIC:
        text = rx.sub(repl, text)
    text = _FILLER_RE.sub(" ", text)
    text = text.lower()
    # Collapse remaining punctuation + whitespace.
    text = re.sub(r"[^\w\s%+\-]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# -- intent model ---------------------------------------------------------
@dataclass
class Intent:
    """One mapping from a phrasing to a tool call."""
    name: str
    triggers: list[str]           # compiled lazily
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    # If True, the caller MUST route through the confirm box before firing.
    destructive: bool = False
    # Freeform notes useful in the audit trail.
    notes: str = ""
    # argument extractor: takes the normalised utterance and returns a dict
    # merged onto args (optional, used for e.g. "resize webcam to 25%").
    extractor: Callable[[str], dict[str, Any]] | None = None
    # Specificity boost: higher wins over generic fallbacks when scores tie.
    specificity: int = 10

    _compiled: list[re.Pattern] | None = None

    def compiled(self) -> list[re.Pattern]:
        if self._compiled is None:
            # Each trigger is treated as a loose phrase: whole-word match on
            # all tokens, in any order unless the trigger uses regex syntax.
            self._compiled = [re.compile(t) for t in self.triggers]
        return self._compiled


# -- extractors used by a few intents -----------------------------------
_NUM = re.compile(r"(\d+(?:\.\d+)?)")
_PCT = re.compile(r"(\d+)\s*(?:%|percent|per cent)")


def _resize_args(text: str) -> dict:
    out: dict = {}
    pct = _PCT.search(text)
    if pct:
        out["scale"] = int(pct.group(1)) / 100.0
        return out
    # Loose keywords
    if any(w in text for w in ("tiny", "very small")):
        out["scale"] = 0.15
    elif any(w in text for w in ("small", "smaller", "shrink", "minimize")):
        out["scale"] = 0.3
    elif any(w in text for w in ("big", "bigger", "large", "larger", "enlarge")):
        out["scale"] = 0.6
    elif "full" in text or "fullscreen" in text:
        out["scale"] = 1.0
    return out


def _position_args(text: str) -> dict:
    """"top right" / "bottom left" / "center" → preset name."""
    for key in ("top left", "top right", "bottom left", "bottom right",
                "upper left", "upper right", "lower left", "lower right",
                "center", "centre"):
        if key in text:
            canon = (key.replace("upper", "top").replace("lower", "bottom")
                        .replace("centre", "center").replace(" ", "-"))
            return {"position": canon}
    return {}


def _volume_args(text: str) -> dict:
    out: dict = {}
    db = re.search(r"(?:to|at)?\s*(-?\d+)\s*d\s*b", text)
    if db:
        out["volume_db"] = int(db.group(1))
    elif any(w in text for w in ("louder", "turn up", "boost", "up the")):
        out["delta_db"] = 3
    elif any(w in text for w in ("quieter", "softer", "turn down", "lower")):
        out["delta_db"] = -3
    return out


def _filter_args(text: str) -> dict:
    """"turn up brightness" → brightness delta.  "fix colors" → saturation."""
    out: dict = {}
    if "brightness" in text or "brighter" in text:
        out["setting"] = "brightness"
    elif "contrast" in text:
        out["setting"] = "contrast"
    elif "saturation" in text or "color" in text or "colour" in text or "colors" in text:
        out["setting"] = "saturation"
    elif "hue" in text or "tint" in text:
        out["setting"] = "hue_shift"
    elif "gamma" in text:
        out["setting"] = "gamma"
    if any(w in text for w in ("up", "boost", "more", "higher", "brighter",
                                 "stronger", "pop")):
        out["delta"] = 0.15
    elif any(w in text for w in ("down", "less", "lower", "dimmer", "weaker")):
        out["delta"] = -0.15
    elif "reset" in text or "default" in text:
        out["reset"] = True
    return out


def _replay_seconds(text: str) -> dict:
    m = _NUM.search(text)
    if m:
        return {"hint_seconds": int(float(m.group(1)))}
    return {}


# -- source resolution --------------------------------------------------
# Natural phrases mapped to the OBS source we expect to find in the user's
# scene.  Falls back to "webcam" when the utterance mentions a camera.
_SOURCE_PHRASES = [
    (re.compile(r"\b(webcam|camera|cam)\b"),       "Webcam"),
    (re.compile(r"\b(mic|microphone|my mic)\b"),   "Mic/Aux"),
    (re.compile(r"\bdesktop audio\b"),             "Desktop Audio"),
    (re.compile(r"\bgame audio\b"),                "Game Audio"),
    (re.compile(r"\bmusic\b"),                     "Music"),
    (re.compile(r"\blogo\b"),                      "Logo"),
    (re.compile(r"\bchat\b"),                      "Chat"),
    (re.compile(r"\bgame\b"),                      "Game"),
    (re.compile(r"\balert\b"),                     "Alert"),
    (re.compile(r"\bsponsor\b"),                   "Sponsor"),
    (re.compile(r"\bbackground\b"),                "Background"),
]


def _source_from(text: str) -> str | None:
    for rx, canonical in _SOURCE_PHRASES:
        if rx.search(text):
            return canonical
    return None


# -- phrase bank --------------------------------------------------------
# Each trigger is matched against the NORMALISED utterance with
# ``re.search``.  Use \b word boundaries liberally so "live" doesn't match
# "alive" or "deliver".  Triggers inside one intent are ORed.
INTENTS: list[Intent] = [
    # ------------------------------------------------------------------
    # SCENE SWITCHING
    # ------------------------------------------------------------------
    Intent("scene_gaming_live", [
        r"\b(switch|change|flip|take me|move) .* gaming live\b",
        r"\bgaming live\b",
        r"\bgo live\b.*\bgaming\b",
        r"\bstart (the )?gameplay\b",
        r"\bshow (the )?gameplay\b",
        r"\bgaming scene\b",
    ], tool="live_gaming_go_live", notes="Gaming -> Live"),

    Intent("scene_gaming_brb", [
        r"\bbrb\b",
        r"\bbe right back\b",
        r"\b(go|switch) (to )?brb\b",
        r"\bgo (on )?break\b",
        r"\bpause (the|my)? ?stream\b",
    ], tool="live_gaming_go_brb"),

    Intent("scene_gaming_starting_soon", [
        r"\bstarting soon\b",
        r"\bshow (the )?starting (soon )?scene\b",
        r"\b(switch|go) to starting\b",
        r"\bwelcome scene\b",
    ], tool="live_gaming_start_stream"),

    Intent("scene_gaming_intermission", [
        r"\bintermission\b",
        r"\bshow (the )?intermission\b",
    ], tool="live_gaming_go_intermission"),

    Intent("scene_gaming_ending", [
        r"\bending scene\b",
        r"\bshow (the )?ending\b",
        r"\bgo to (the )?outro\b",
        r"\bwrap up\b",
    ], tool="live_gaming_end_stream"),

    # Podcast scenes
    Intent("scene_podcast_host_only", [
        r"\b(host only|just the host|solo host)\b",
        r"\bshow (the )?host\b",
    ], tool="live_podcast_show_host"),

    Intent("scene_podcast_host_guest", [
        r"\b(host and guest|me and (the )?guest|host guest|interview)\b",
        r"\bshow (the )?guest\b",
    ], tool="live_podcast_show_guest"),

    Intent("scene_podcast_two_guests", [
        r"\b2 guests\b",
        r"\btwo guests\b",
        r"\bboth guests\b",
    ], tool="live_podcast_show_two_guests"),

    # Sport scenes
    Intent("scene_sport_live", [
        r"\b(sport|match) live\b",
        r"\bback to (the )?match\b",
        r"\breturn to live\b",
    ], tool="live_sport_return_to_live"),

    Intent("scene_sport_break", [
        r"\b(break|time ?out|half ?time)\b",
    ], tool="live_sport_break_scene"),

    Intent("scene_sport_sponsor", [
        r"\b(show|switch to) (the )?sponsor\b",
        r"\badvert break\b",
    ], tool="live_sport_show_sponsor"),

    Intent("scene_sport_full_time", [
        r"\b(full ?time|end of (the )?match|final whistle)\b",
    ], tool="live_sport_full_time"),

    # Generic switch (used when the user names a scene directly).
    # Specificity 1 so any named-scene intent wins the tie.
    Intent("scene_switch_named", [
        r"\b(switch|change|flip|go) to (the )?\w+\b",
        r"\bshow (the )?\w+ scene\b",
    ], tool="live_switch_scene", specificity=1),

    # ------------------------------------------------------------------
    # AUDIO
    # ------------------------------------------------------------------
    Intent("mic_mute", [
        r"\b(mute|silence|kill|cut) (the |my )?(mic|microphone)\b",
        r"\b(turn off|shut off|quiet) (the |my )?(mic|microphone)\b",
    ], tool="live_gaming_mute_mic"),

    Intent("mic_unmute", [
        r"\b(unmute|un-?silence|bring back) (the |my )?(mic|microphone)\b",
        r"\b(turn on|back on) (the |my )?(mic|microphone)\b",
    ], tool="live_gaming_unmute_mic"),

    Intent("desktop_mute", [
        r"\bmute desktop( audio)?\b",
        r"\bturn off desktop( audio)?\b",
    ], tool="live_gaming_mute_desktop"),

    Intent("desktop_unmute", [
        r"\bunmute desktop( audio)?\b",
        r"\bturn on desktop( audio)?\b",
    ], tool="live_gaming_unmute_desktop"),

    Intent("music_off", [
        r"\b(mute|stop|turn off|kill) (the )?music\b",
    ], tool="live_podcast_music_off"),

    Intent("music_on", [
        r"\b(play|turn on|start|unmute) (the )?music\b",
    ], tool="live_podcast_music_on"),

    Intent("mute_commentator", [
        r"\bmute (the )?commentator\b",
        r"\b(silence|kill) (the )?commentator\b",
    ], tool="live_sport_mute_commentator"),

    Intent("unmute_commentator", [
        r"\bunmute (the )?commentator\b",
        r"\bcommentator back on\b",
    ], tool="live_sport_unmute_commentator"),

    # Mic volume (uses live_audio_volume primitive added in this feature)
    Intent("mic_louder", [
        r"\b(turn up|boost|louder|raise|increase) (the |my )?(mic|microphone)\b",
    ], tool="live_audio_volume",
       args={"input": "Mic/Aux"}, extractor=_volume_args),
    Intent("mic_quieter", [
        r"\b(turn down|lower|quieter|reduce) (the |my )?(mic|microphone)\b",
    ], tool="live_audio_volume",
       args={"input": "Mic/Aux"}, extractor=_volume_args),

    # ------------------------------------------------------------------
    # CAMERA / SOURCES
    # ------------------------------------------------------------------
    Intent("source_resize", [
        r"\b(make|resize|shrink|enlarge|scale)\b.*?\b(webcam|camera|cam|logo|chat|game)\b",
        r"\b(webcam|camera|cam|logo|chat|game)\b.*?\b(smaller|bigger|larger|tiny|huge|fullscreen)\b",
        r"\b(smaller|bigger|enlarge|shrink)\b.*?\b(webcam|camera|cam|logo|chat)\b",
    ], tool="live_source_resize", extractor=_resize_args),

    Intent("source_move", [
        r"\b(move|put|place|drag) .* (webcam|camera|cam|logo|chat|sponsor|alert) .*\b"
        r"(top left|top right|bottom left|bottom right|upper left|upper right|"
        r"lower left|lower right|center|centre)\b",
        r"\b(top left|top right|bottom left|bottom right|center) .* "
        r"(webcam|camera|cam|logo|chat|sponsor)\b",
    ], tool="live_source_move", extractor=_position_args),

    Intent("source_brighter", [
        r"\b(turn up|boost|raise|increase|more)\b.*?\bbrightness\b",
        r"\bmake\b.*?\b(brighter|lighter)\b",
        r"\bbrighten\b.*?\b(webcam|camera|image)\b",
        r"\bbrighten\b",
    ], tool="live_source_filter", extractor=_filter_args),

    Intent("source_darker", [
        r"\b(turn down|lower|less)\b.*?\bbrightness\b",
        r"\bmake\b.*?\b(darker|dimmer)\b",
    ], tool="live_source_filter", extractor=_filter_args),

    Intent("source_fix_colors", [
        r"\bfix (the )?(colors|colour|saturation|look)\b",
        r"\b(adjust|boost|more) (the )?(colors|colour|saturation)\b",
        r"\bmake colors pop\b",
    ], tool="live_source_filter", extractor=_filter_args),

    Intent("source_reset_filters", [
        r"\breset (the )?(filters|color correction|look)\b",
        r"\bback to default (filters|colors|look)\b",
    ], tool="live_source_filter", extractor=_filter_args),

    # ------------------------------------------------------------------
    # REPLAY / RECORDING
    # ------------------------------------------------------------------
    Intent("save_replay", [
        r"\bsave (that |the )?replay\b",
        r"\b(save|clip) .* (last|past) \d+ seconds\b",
        r"\bthat was .* clip (that|it)\b",
        r"\bgrab that moment\b",
    ], tool="live_gaming_save_replay", extractor=_replay_seconds),

    Intent("replay_status", [
        r"\b(is the )?replay (buffer )?(on|running|status)\b",
        r"\bshow replay status\b",
    ], tool="live_replay", args={"action": "status"}),

    Intent("record_start", [
        r"\b(start|begin) (local )?recording\b",
        r"\brecord (this|the stream)\b",
        r"\broll (the )?tape\b",
        r"\bhit record\b",
    ], tool="live_record", args={"action": "start"}),

    Intent("record_stop", [
        r"\b(stop|end|quit) (the )?recording\b",
        r"\bstop recording\b",
    ], tool="live_record", args={"action": "stop"}),

    Intent("record_status", [
        r"\b(are we|am i) recording\b",
        r"\brecording status\b",
        r"\bshow recording status\b",
    ], tool="live_record", args={"action": "status"}),

    # ------------------------------------------------------------------
    # STREAM (destructive — confirm required)
    # ------------------------------------------------------------------
    Intent("stream_start", [
        r"\b(start|begin|kick off) (the )?stream\b",
        r"\bgo live\b",
        r"\bwe'?re live now\b",
        r"\bpush .* live\b",
    ], tool="live_stream_start", destructive=True,
       notes="Destructive; requires /live confirm."),

    Intent("stream_stop", [
        r"\b(stop|end|kill|finish) (the )?stream\b",
        r"\bwrap (up|the) stream\b",
        r"\bwe'?re done streaming\b",
    ], tool="live_stream_stop", destructive=True),

    Intent("confirm", [
        r"\b(confirm|potvrdjujem|yes do it|do it|go ahead|yes start|start it)\b",
        r"\byes (start|stop) (the )?stream\b",
    ], tool="__confirm__", notes="Only active when a confirm is armed."),

    Intent("cancel", [
        r"\b(cancel|abort|nevermind|never mind|stop|dont do it|hold on)\b",
    ], tool="__cancel__"),

    # ------------------------------------------------------------------
    # TEMPLATE / OVERLAY
    # ------------------------------------------------------------------
    Intent("template_preview", [
        r"\bpreview\b .* (template|overlay|setup)\b",
        r"\bshow me (the )?plan\b",
        r"\bshow me what you'?ll build\b",
        r"\bdry run\b",
    ], tool="live_template_preview"),

    Intent("template_apply", [
        r"\bapply (the |that )?(template|overlay|preview|plan)\b",
        r"\bbuild (it|the setup) now\b",
        r"\blets go (with )?that\b",
        r"\b(ok|yes) (build|apply) (it|that)\b",
    ], tool="live_template_apply"),

    Intent("template_restore", [
        r"\b(restore|revert|undo) (the )?(setup|template|collection)\b",
        r"\bgo back to (the )?(previous|old) (setup|scene|collection)\b",
        r"\bundo that\b",
    ], tool="live_template_restore"),

    Intent("template_import_url", [
        r"\b(make|build) .*look like\b .*\b(http|url|this)\b",
        r"\buse (this )?(screenshot|link|url) (as )?(a )?template\b",
        r"\bimport (this )?overlay\b",
    ], tool="live_template_import",
       notes="Needs the URL / path as argument from the agent."),

    # ------------------------------------------------------------------
    # STATUS
    # ------------------------------------------------------------------
    Intent("status", [
        r"\b(what'?s|whats) (going on|the status)\b",
        r"\b(status|snapshot)\b",
        r"\bobs status\b",
        r"\bwhat'?s the live scene\b",
    ], tool="live_status"),

    Intent("list_scenes", [
        r"\b(list|show) (the )?scenes\b",
        r"\bwhat scenes do i have\b",
    ], tool="live_list_scenes"),

    Intent("audit_tail", [
        r"\b(show|print) (the )?(audit|log|history)\b",
        r"\blast actions\b",
        r"\bwhat did you do\b",
    ], tool="live_audit"),
]


# -- dispatcher ----------------------------------------------------------
@dataclass
class Resolution:
    utterance: str
    normalised: str
    intent: Intent | None
    tool: str | None
    args: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    needs_confirmation: bool = False
    hint: str = ""
    candidates: list[tuple[str, float]] = field(default_factory=list)


def _score(intent: Intent, text: str) -> float:
    score = 0.0
    for pattern in intent.compiled():
        if pattern.search(text):
            score += 1.0
    return score


# Pairs of intents where picking either is safe (both are non-destructive
# primitives).  When both tie, the first wins and the agent can follow up
# with the second.  Keeps 'make camera smaller and brighter' flowing.
_SAFE_COMPANIONS = {
    frozenset({"source_resize", "source_brighter"}),
    frozenset({"source_resize", "source_fix_colors"}),
    frozenset({"source_brighter", "source_fix_colors"}),
    frozenset({"source_resize", "source_move"}),
}


def resolve(utterance: str) -> Resolution:
    """Map an utterance to a single tool call, or report ambiguity.

    The resolver is PURE: no OBS calls, no filesystem.  Consumers
    (live_say) are free to execute, confirm or ask a clarifying
    question based on the Resolution.
    """
    text = normalise(utterance)
    if not text:
        return Resolution(utterance=utterance, normalised="",
                          intent=None, tool=None,
                          hint="empty utterance")
    scored: list[tuple[Intent, float]] = []
    for it in INTENTS:
        s = _score(it, text)
        if s > 0:
            scored.append((it, s))
    if not scored:
        return Resolution(utterance=utterance, normalised=text,
                          intent=None, tool=None,
                          hint="no intent matched; try '/live help' for the slash form")
    # Rank by score first, then by specificity so a specific intent
    # beats a generic one (e.g. "switch to sponsor" picks scene_sport_sponsor
    # over scene_switch_named).
    scored.sort(key=lambda p: (-p[1], -p[0].specificity))
    top_intent, top_score = scored[0]
    equal_top = [p for p in scored if p[1] == top_score and p[0].specificity == top_intent.specificity]
    if len(equal_top) > 1 and not _is_disambiguated(equal_top, text):
        names = frozenset(i.name for i, _ in equal_top)
        # Safe companion pair: pick the first, no clarification needed.
        if names in _SAFE_COMPANIONS or (len(names) <= 2 and
                                           all(not i.destructive for i, _ in equal_top)):
            pass  # fall through to the top-scored
        else:
            candidates = [(i.name, s) for i, s in equal_top[:4]]
            return Resolution(utterance=utterance, normalised=text,
                              intent=None, tool=None,
                              confidence=top_score,
                              hint=f"ambiguous between {[c[0] for c in candidates]}",
                              candidates=candidates)
    args = dict(top_intent.args)
    if top_intent.extractor is not None:
        args.update(top_intent.extractor(text))
    # Infer source name when a resize/move/filter did not state one.
    if top_intent.tool in ("live_source_resize", "live_source_move",
                            "live_source_filter") and "source" not in args:
        src = _source_from(text) or "Webcam"
        args.setdefault("source", src)
    return Resolution(utterance=utterance, normalised=text,
                      intent=top_intent, tool=top_intent.tool,
                      args=args, confidence=top_score,
                      needs_confirmation=top_intent.destructive,
                      candidates=[(i.name, s) for i, s in scored[:4]])


def _is_disambiguated(equal_top: list[tuple[Intent, float]], text: str) -> bool:
    """Even when two intents share the top score, pick the destructive one
    only if the utterance is absolutely explicit."""
    names = {i.name for i, _ in equal_top}
    if "stream_start" in names and "go live" in text and "gaming" not in text:
        return True
    return False
