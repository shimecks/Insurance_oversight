from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints

# Five digits or more: 1,500 claims a day passes 99,999 within a year.
ClaimId = Annotated[str, StringConstraints(pattern=r"^CLM-\d{4}-\d{5,}$")]


class Model(BaseModel):
    """Base for every shared model. Frozen, and unknown fields are errors."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    def evolve(self, **changes) -> Self:
        """Return a validated copy with changes. Use this, because `model_copy` skips validation."""
        return type(self).model_validate({**dict(self), **changes})
