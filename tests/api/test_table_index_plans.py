"""Explain an actual transfer search before proposing an additive index."""

import json
import os
from pathlib import Path

import pytest
from app.features.employee_transfers.views import listing
from test_table_performance import mock_db as mongo_fixture
from test_table_performance import partner_replica_db as replica_fixture
from test_table_performance import seed_matrix

mock_db = mongo_fixture
partner_replica_db = replica_fixture


@pytest.mark.skipif(os.environ.get("AFS_TABLE_PERFORMANCE") != "1", reason="Opt-in explain on owned MongoDB")
async def test_transfer_string_reference_index(mock_db, monkeypatch):
    owner, _team = await seed_matrix(mock_db, 1000)
    collection_type = type(mock_db.employee_work_transfers)
    aggregate = collection_type.aggregate
    captured = []

    def capture(collection, pipeline, **kwargs):
        if collection.name == "employee_work_transfers":
            captured.append(pipeline)
        return aggregate(collection, pipeline, **kwargs)

    monkeypatch.setattr(collection_type, "aggregate", capture)
    response = await listing(mock_db, owner, search="Synthetic", active_only=True)
    pipeline = captured[-1]
    result = {}
    for phase in ["before", "after"]:
        if phase == "after":
            await mock_db.daily_follow_ups.create_index("lead_id", name="perf_followup_lead_string")
        plan = await mock_db.command({"explain": {"aggregate": "employee_work_transfers", "pipeline": pipeline, "cursor": {}}, "verbosity": "executionStats"})
        result[phase] = [{"stage": next(iter(stage)), "from": stage.get("$lookup", {}).get("from"), **{key: stage[key] for key in ["executionTimeMillisEstimate", "totalDocsExamined", "totalKeysExamined", "indexesUsed"] if key in stage}} for stage in plan.get("stages", [])]
        assert await listing(mock_db, owner, search="Synthetic", active_only=True) == response
    output = Path("frontend/node_modules/.cache/table-performance/index-plans.json")
    output.write_text(json.dumps(result, indent=2))
