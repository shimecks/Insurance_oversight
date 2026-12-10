"""Builds a strict JSON schema for each document type from `required_documents.yaml`."""

from datetime import date
from decimal import Decimal
from functools import cache
from typing import Annotated, Any

from pydantic import Field, StringConstraints, TypeAdapter, ValidationError, create_model
from pydantic_core import to_json

from claims.knowledge.checklist import load_requirements
from claims.models import Document, Model

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
TYPES = {
    "text": Text,
    "date": date,
    "amount": Annotated[Decimal, Field(ge=0, description="US dollars")],
    "count": Annotated[int, Field(ge=0)],
    "yes_no": bool,
    "list": Annotated[tuple[Text, ...], Field(min_length=1)],
}


class Facts(Model):
    """Details read from a document. Null means the value is not known."""


def field_type(field: str) -> str:
    groups = load_requirements()["field_types"]
    return next((name for name, fields in groups.items() if field in fields), "text")


@cache
def facts_model(kind: str) -> type[Facts]:
    """The schema for one document type. Every field must be present, though it may be null."""
    fields = {name: (TYPES[field_type(name)] | None, ...) for name in load_requirements()["documents"][kind]["fields"]}
    name = kind.title().replace("_", "") + "Facts"
    return create_model(name, __base__=Facts, __doc__=Facts.__doc__, **fields)


def facts_schema(kind: str) -> dict[str, Any]:
    return facts_model(kind).model_json_schema(mode="serialization")


@cache
def _adapter(field: str) -> TypeAdapter:
    return TypeAdapter(TYPES[field_type(field)])


def read_facts(document: Document) -> tuple[Facts, dict[str, str]]:
    """Return the document's valid values, and a problem for each field that is missing or has the wrong type.

    Types are strict: "4" is not a count and "yes" is not true. Nothing is guessed.
    """
    model = facts_model(document.type)
    values, problems = dict.fromkeys(model.model_fields), {}
    for field in model.model_fields:
        extracted = document.fields.get(field)
        if extracted is None or extracted.value is None:
            problems[field] = "is missing"
            continue
        try:
            values[field] = _adapter(field).validate_json(to_json(extracted.value), strict=True)
        except ValidationError:
            problems[field] = f"is not a valid {field_type(field)} value"
    return model(**values), problems
