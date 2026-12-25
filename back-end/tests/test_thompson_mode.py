"""The "Auto" variant chooser learns from reply events (Phase 5)."""
from collections import Counter
from datetime import datetime

from app.api.email_hub import select_template_variant, variant_stats


def _events(db, variant, sent, replied):
    for i in range(sent):
        lid = f"{variant}{i}"
        db.events.insert_one({"org_id": "o", "campaign_id": "c", "type": "sent", "variant": variant,
                              "lead_id": lid, "at": datetime.utcnow()})
        if i < replied:
            db.events.insert_one({"org_id": "o", "campaign_id": "c", "type": "replied", "variant": variant,
                                  "lead_id": lid, "at": datetime.utcnow()})


def test_stats_come_from_events(db):
    _events(db, "A", 10, 4)
    _events(db, "B", 5, 0)
    stats = {s["template_variant"]: s for s in variant_stats("o", "c")}
    assert stats["A"] == {"template_variant": "A", "sent": 10, "positive_replies": 4}
    assert stats["B"]["sent"] == 5 and stats["C"]["sent"] == 0


def test_chooser_favours_the_variant_that_gets_replies(db):
    _events(db, "A", 60, 18)
    _events(db, "B", 60, 1)
    _events(db, "C", 60, 2)
    picks = Counter(select_template_variant("o", "c") for _ in range(200))
    assert picks["A"] > 180


def test_no_data_means_every_variant_gets_tried(db):
    picks = Counter(select_template_variant("o", "c") for _ in range(300))
    assert set(picks) == {"A", "B", "C"}
