import pytest

from claims.data import TEAM_ID
from claims.swarm.service import Swarm


@pytest.fixture
def swarm(context, tmp_path):
    swarm = Swarm(context.store, TEAM_ID, tmp_path / "runs.db", llm=lambda: context.llm, policies=lambda: context.policies)
    yield swarm
    swarm.close()
