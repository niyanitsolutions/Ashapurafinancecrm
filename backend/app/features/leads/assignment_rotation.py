"""Destination/order policy and recovery compatibility, without an allocation engine."""

from typing import Any

STREAMS = {"fresh_leads": "sequence", "document_collection": "document_collection_sequence"}


def stream_for(collection: str, row: dict[str, Any]) -> str:
    """The destination chooses the cursor; product access is checked separately."""
    return (
        "document_collection"
        if collection == "applications" or row.get("stage") == "document_collection"
        else "fresh_leads"
    )


def normalized_order(state: dict[str, Any], pool: list[str]) -> list[str]:
    """Keep next identity on reorder; if removed, walk its old successors first."""
    anchor = state.get("next_employee_id")
    old = state.get("order", [])
    if anchor not in pool:
        if anchor in old:
            index = old.index(anchor)
            anchor = next((eid for eid in old[index + 1 :] + old[:index] if eid in pool), None)
        if anchor not in pool:
            anchor = pool[0] if pool else None
    index = pool.index(anchor) if anchor in pool else 0
    return pool[index:] + pool[:index]


class Rotation:
    """Compatibility entry for old recovery callers; no reservation executor remains."""

    def __init__(self, service):
        self.service = service

    async def recover(self):
        return await self.service.recover()
