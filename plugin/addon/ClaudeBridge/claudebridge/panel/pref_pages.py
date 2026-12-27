"""What the settings window says: its pages, and per setting a name and what it does. No Qt imports, so a test can
check that every setting has its place. The limits and defaults are in bridge/settings.py."""

from __future__ import annotations

PAGES = [("general", "General", "sidebar"), ("chat", "Chat", "chat"), ("safety", "Saving", "file"),
         ("learning", "Learning", "book"), ("advanced", "Advanced", "tool")]

INTRO = {
    "general": "The chat panel and where your models are kept.",
    "chat": "What the chat shows and how it behaves.",
    "safety": "How your work is protected while Claude changes it.",
    "learning": "What Claude remembers from your feedback. It stays on this computer.",
    "advanced": "Background calculations and technical details. The defaults suit most computers.",
}

# setting: (page, name, what it does, text shown for 0)
ROWS: dict[str, tuple[str, str, str, str]] = {
    "chat.before_after": ("chat", "Before and after pictures",
                          "Shows the model before and after an answer that changed it.", ""),
    "chat.show_sources": ("chat", "Show Claude's sources",
                          "The pictures Claude compares and the web pages it reads.", ""),
    "chat.resume_after_limit": ("chat", "Continue after a usage limit without asking",
                                "When your Claude plan is used up, the chat goes on by itself after the reset. Off: it "
                                "asks first.", ""),
    "chat.compact_at_k": ("chat", "Shorten long chats", "From this length a chat is summed up, which saves usage. "
                                                         "Decisions and dimensions are kept.", "Never"),
    "chat.stall_seconds": ("chat", "Warn when nothing happens", "After this long without a sign of life from Claude.",
                           ""),
    "chat.autosave": ("safety", "Save after every step",
                      "Saves the model whenever Claude changed it. The backup file keeps it as it was before.", ""),
    "safety.snapshot_minutes": ("safety", "Safety copies",
                                "Copies a model with unsaved changes before Claude touches it, at most this often.",
                                "Off"),
    "learning.ask_for_feedback": ("learning", "Ask whether the result matched",
                                  "A short question after each model. Your answers teach Claude your taste.", ""),
    "headless.timeout_s": ("advanced", "Time limit", "A background calculation is stopped after this long.", ""),
    "headless.hard_cap_percent": ("advanced", "Most memory for one calculation", "Share of this computer's memory.",
                                  ""),
    "headless.reserve_percent": ("advanced", "Memory kept free", "Share that always stays free for your other "
                                                                  "programs.", ""),
    "headless.reserve_min_gb": ("advanced", "Kept free at least", "Counts when the share above would be less.", ""),
    "headless.contributor_min_mb": ("advanced", "Spare small calculations",
                                    "When memory runs low, only calculations larger than this are stopped.", ""),
    "chat.redraw_ms": ("advanced", "Refresh FreeCAD while Claude works", "How often the window is drawn during a long "
                                                                       "step.", "Not until done"),
}
BACKGROUND = [k for k in ROWS if k.startswith("headless.")]


def on_page(page: str) -> list[str]:
    return [k for k, row in ROWS.items() if row[0] == page]


def is_switch(spec: tuple) -> bool:
    """A setting that is only on or off."""
    return isinstance(spec[0], int) and (spec[1], spec[2]) == (0, 1)
