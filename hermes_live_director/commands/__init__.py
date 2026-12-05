"""High-level, profile-aware commands.

Every ``run_*`` function returns a small result dict with ``ok`` / ``error``
plus whatever context the caller might want to show the user (scene names,
file paths, timestamps).  The functions never raise for user-caused errors;
they do raise :class:`~hermes_live_director.obs.client.OBSConnectionError`
for connection failures, which the tool wrapper turns into a dry report.
"""

from .common import CommandError, run_switch_to_logical, run_audio_action
from . import gaming, podcast, sport

__all__ = [
    "CommandError", "run_switch_to_logical", "run_audio_action",
    "gaming", "podcast", "sport",
]
