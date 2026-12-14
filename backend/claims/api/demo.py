"""The public demo's AI budget, for the dashboard's header. 404 when no budget is set."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from claims.agent.llm import spend_meter

router = APIRouter()


class DemoBudget(BaseModel):
    spent_usd: float
    limit_usd: float
    agent_on: bool


@router.get("/demo")
def read_demo_budget() -> DemoBudget:
    if (meter := spend_meter()) is None:
        raise HTTPException(404, "Not a public demo")
    spent = meter.spent()
    return DemoBudget(spent_usd=round(spent, 4), limit_usd=meter.limit_usd, agent_on=spent < meter.limit_usd)
