"""Quick smoke-test for music-related command parsing fixes."""
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from core.command_parser import CommandParser

p = CommandParser()

tests = [
    # Should be media.play_song (open YouTube and play the song)
    ("play despacito",                  "media.play_song"),
    ("play shape of you",               "media.play_song"),
    ("play lo-fi music on youtube",     "media.play_song"),
    ("play something on youtube",       "media.play_song"),
    ("play believer by imagine dragons","media.play_song"),
    # Should be media.play (bare play/resume key press)
    ("play",                            "media.play"),
    ("resume",                          "media.play"),
    # Should be media.pause
    ("pause",                           "media.pause"),
    ("hold on",                         "media.pause"),
    # Should be media.mute / unmute
    ("mute",                            "media.mute"),
    ("unmute",                          "media.unmute"),
    # Should be media.next_track
    ("next song",                       "media.next_track"),
    ("next track",                      "media.next_track"),
    ("skip",                            "media.next_track"),
    ("skip song",                       "media.next_track"),
    # Should be media.previous_track
    ("previous song",                   "media.previous_track"),
    ("prev track",                      "media.previous_track"),
    ("back track",                      "media.previous_track"),
    # Should be browser.open_site
    ("open youtube",                    "browser.open_site"),
    ("open google",                     "browser.open_site"),
    # Should be media.volume_up / down
    ("volume up",                       "media.volume_up"),
    ("volume down",                     "media.volume_down"),
    ("increase volume",                 "media.volume_up"),
    ("decrease volume",                 "media.volume_down"),
]

all_pass = True
for cmd, expected in tests:
    intent = p.parse(cmd)
    status = "PASS" if intent.name == expected else "FAIL"
    if status == "FAIL":
        all_pass = False
    print(f"  [{status}] \"{cmd}\"  =>  {intent.name}  (expected: {expected})")

print()
if all_pass:
    print("All tests passed!")
else:
    print("SOME TESTS FAILED!")
    sys.exit(1)
