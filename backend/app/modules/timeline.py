"""Farm timeline: subscribes to domain events and records them as FarmEvent rows.

Event payload contract (all modules):
    farm_id, kind, title, actor_id?, field_id?, ref_type?, ref_id?, details?, sensitive?
"""
from app.core import events
from app.models import FarmEvent

TIMELINE_EVENTS = {
    "crop_cycle.created": "crop_planting",
    "crop_cycle.harvested": "harvest",
    "case.created": "disease_case",
    "case.scanned": "disease_scan",
    "case.review_requested": "expert_escalation",
    "case.expert_assessed": "expert_recommendation",
    "irrigation.recorded": "irrigation",
    "irrigation.recommended": "irrigation_advice",
    "soil_test.added": "soil_test",
    "weather.alert": "weather_alert",
    "task.completed": "task_completed",
    "finance.recorded": "finance",
}


def _make_handler(kind: str):
    def handler(db, p: dict):
        db.add(FarmEvent(
            farm_id=p["farm_id"], field_id=p.get("field_id"), kind=kind, title=p["title"][:240],
            details=p.get("details", {}), actor_id=p.get("actor_id"), source_module=p.get("module", kind),
            ref_type=p.get("ref_type"), ref_id=str(p["ref_id"]) if p.get("ref_id") else None,
            sensitive=p.get("sensitive", False),
        ))
    return handler


for _event, _kind in TIMELINE_EVENTS.items():
    events.subscribe(_event)(_make_handler(_kind))
