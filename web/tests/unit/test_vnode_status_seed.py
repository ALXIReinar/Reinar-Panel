import json
from pathlib import Path


def test_registration_status_titles():
    seed = Path(__file__).resolve().parents[2] / "db" / "seed_data.json"
    rows = json.loads(seed.read_text())["vnodes_reg_statuses"]
    assert {row["id"]: row["title"] for row in rows} == {1: "pending", 2: "success", 3: "failed"}
