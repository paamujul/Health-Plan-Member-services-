"""Backends. MockBackend runs everything offline for demos and CI.
GraphBackend is the real Microsoft Graph implementation (see graph_backend.py)."""
from __future__ import annotations

import uuid
from typing import Protocol

from .rag import Chunk, LocalRetriever


class Backend(Protocol):
    retriever: LocalRetriever
    def list_messages(self, query: str, top: int) -> list[dict]: ...
    def get_message(self, message_id: str) -> dict: ...
    def tag_message(self, message_id: str, tag: str) -> None: ...
    def post_card(self, card: dict) -> str: ...
    def send_mail(self, message_id: str, to: str, body: str) -> None: ...
    def save_file(self, path: str, content: str) -> str: ...


class MockBackend:
    def __init__(self):
        self.messages = {
            "m1": {"id": "m1", "from": "alex@example.com", "subject": "PT coverage",
                   "body": "Is physical therapy covered under my Silver PPO plan?"},
            "m2": {"id": "m2", "from": "sam@example.com", "subject": "Unacceptable",
                   "body": "This is unacceptable, I want to file a grievance about my denied claim."},
            "m3": {"id": "m3", "from": "jo@example.com", "subject": "Card",
                   "body": "I lost my ID card, can I get a new card?"},
        }
        self.retriever = LocalRetriever([
            Chunk("Silver-PPO-SBC.pdf", 2, "Physical therapy is covered: $30 copay per visit, up to 30 visits per year, in-network."),
            Chunk("Silver-PPO-SBC.pdf", 1, "Annual deductible is $1,500 individual. Out-of-pocket maximum is $6,000."),
            # A second plan with different numbers, so the demo shows why plans must be kept apart.
            Chunk("Gold-HMO-SBC.pdf", 2, "Physical therapy is covered: $50 copay per visit, up to 20 visits per year, referral required."),
            Chunk("Gold-HMO-SBC.pdf", 1, "Annual deductible is $500 individual. Out-of-pocket maximum is $4,000."),
        ])
        self.tags: dict[str, str] = {}
        self.cards: dict[str, dict] = {}
        self.sent: list[dict] = []
        self.files: dict[str, str] = {}

    def list_messages(self, query, top):
        q = query.lower()
        return [m for m in self.messages.values()
                if q in m["subject"].lower() or q in m["body"].lower()][:top]

    def list_received(self, start, end):
        # Demo fixtures carry no "received" time, so they count for any day.
        return [m for m in self.messages.values() if start <= m.get("received", start) < end]

    def get_message(self, message_id):
        return self.messages[message_id]

    def tag_message(self, message_id, tag):
        self.tags[message_id] = tag

    def post_card(self, card):
        card_id = str(uuid.uuid4())
        self.cards[card_id] = card
        return card_id

    def send_mail(self, message_id, to, body):
        self.sent.append({"in_reply_to": message_id, "to": to, "body": body})

    def save_file(self, path, content):
        self.files[path] = content
        return path
