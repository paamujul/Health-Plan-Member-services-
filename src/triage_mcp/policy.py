"""Hard rules that no configuration or prompt can relax."""
from __future__ import annotations


class PolicyError(Exception):
    pass


def _addr(a: str) -> str:
    return a.strip().lower()


def check_reply_recipient(original_sender: str, to: str) -> None:
    """Replies go only to the person who wrote in. No other address, ever."""
    if _addr(original_sender) != _addr(to):
        raise PolicyError("replies may only go to the original sender")


def check_draftable(category: str, no_draft_categories: tuple) -> None:
    if category in no_draft_categories:
        raise PolicyError(f"category '{category}' is never auto-drafted; route to a supervisor")
