from datetime import date
from pathlib import Path
from typing import Annotated, Self
from zoneinfo import ZoneInfo

import yaml
from pydantic import Field, PositiveInt, field_validator, model_validator

from claims.models import EmailType, Model, Stage

CONFIG_FILE = Path(__file__).parent / "config.yaml"
AUTOMATIC_TYPES = frozenset({EmailType.RECEIPT, EmailType.DOCUMENT_REMINDER, EmailType.FOLLOW_UP})

Fraction = Annotated[float, Field(gt=0, le=1)]


class RulesConfig(Model):
    """Every limit the rules use. Pass it in, so the simulator can change limits with `evolve`."""

    timezone: str
    stage_limits_business_days: dict[Stage, PositiveInt]
    due_soon_fraction: Fraction
    manager_alert_business_days: PositiveInt
    max_automatic_follow_ups: PositiveInt
    appeal_filing_days: PositiveInt
    appeal_resolution_days: PositiveInt
    appeal_warning_days: tuple[PositiveInt, ...]
    decision_notice_days: PositiveInt
    delay_notice_repeat_days: PositiveInt
    decision_notice_warning_days: tuple[PositiveInt, ...]
    minimum_move_confidence: Fraction
    minimum_extraction_confidence: Fraction
    automatic_templates: dict[EmailType, frozenset[str]]
    holidays: frozenset[date]

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, name: str) -> str:
        try:
            ZoneInfo(name)
        except (KeyError, ValueError, OSError) as error:
            raise ValueError(f"Unknown time zone: {name}") from error
        return name

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if set(self.stage_limits_business_days) != set(Stage) - {Stage.APPEAL_FILING}:
            raise ValueError("Every stage except appeal_filing needs a limit")
        if not set(self.automatic_templates) <= AUTOMATIC_TYPES:
            raise ValueError(f"Only these email types can send automatically: {sorted(AUTOMATIC_TYPES)}")
        return self


def load_config(path: Path = CONFIG_FILE) -> RulesConfig:
    return RulesConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
