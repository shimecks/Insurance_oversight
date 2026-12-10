"""The whole API on the demo dataset, with scripted LLM answers."""

from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from claims.api.app import app, get_path, get_swarm, open_store
from claims.data import TEAM_ID
from claims.swarm.service import Swarm


@pytest.fixture
def llm(context):
    return context.llm


@pytest.fixture
def desk_api(context, policies, tmp_path):
    path = tmp_path / "claims.db"
    swarm = Swarm(open_store(path), TEAM_ID, tmp_path / "runs.db", llm=lambda: context.llm, policies=lambda: policies)
    app.dependency_overrides |= {get_path: lambda: path, get_swarm: lambda: swarm}
    yield TestClient(app)
    give_up_at = monotonic() + 20
    while swarm.is_busy() and monotonic() < give_up_at:
        sleep(0.02)
    app.dependency_overrides.clear()
    swarm.close()
    open_store(path).close()
    open_store.cache_clear()
