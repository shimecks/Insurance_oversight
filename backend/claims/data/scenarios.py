"""The format of the hand-written files in `data/`. See `data/README.md`."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import AwareDatetime, BeforeValidator, Field, TypeAdapter, model_validator

from claims.models import Circumstance, Claim, ClaimStatus, Contact, EmailType, Model, Stage, Team, User, WaitingOn

DATA_DIR = Path(__file__).parents[3] / "data"
TEAM_ID = "team-1"  # the demo has one team
YEAR = 2026
ZONE = ZoneInfo("America/New_York")


def parse_moment(value: Any) -> Any:
    """Read "11-20 10:15" as New York time in 2026."""
    if not isinstance(value, str):
        return value
    return datetime.strptime(f"{YEAR}-{value}", "%Y-%m-%d %H:%M").replace(tzinfo=ZONE).astimezone(UTC)


Moment = Annotated[AwareDatetime, BeforeValidator(parse_moment)]
START = parse_moment("12-09 09:00")  # when the simulated clock starts


class DocumentSpec(Model):
    """A document to generate. With no changes it is complete and correct."""

    type: str
    fields: dict[str, Any] = {}  # a value, or {value, confidence}. Null removes the field.
    rejected: str | None = None  # why the handler rejected it
    by_handler: bool = False  # verified by the handler, not by the automatic check


def _document_spec(value: Any) -> Any:
    return {"type": value} if isinstance(value, str) else value


# "required" stands for every required document not received yet.
DocumentSpecs = tuple[Annotated[DocumentSpec, BeforeValidator(_document_spec)], ...]


class Step(Model):
    """One thing that happened on a claim: exactly one of received, sent, note, move or closed."""

    at: Moment
    received: str | None = None  # body of an incoming email
    sent: str | None = None  # body of an email from the handler
    note: str | None = None
    move: Stage | None = None
    closed: bool = False

    subject: str | None = None
    sender: WaitingOn = WaitingOn.CLAIMANT
    documents: DocumentSpecs = ()
    automated: bool = False
    routine: bool | None = None  # the agent's receipt was enough. True by default if documents came with it.
    type: EmailType = EmailType.OTHER
    letter: Literal["decision", "delay", "final"] | None = None
    why: str = ""  # evidence for a move
    waiting_on: WaitingOn | None = None
    set: dict[str, Any] = {}  # claim fields to change. "now" means the time of this step.

    @model_validator(mode="after")
    def _one_action(self) -> "Step":
        actions = [self.received, self.sent, self.note, self.move, self.closed or None]
        if sum(action is not None for action in actions) != 1:
            raise ValueError("A step needs exactly one of received, sent, note, move or closed")
        return self


class Intake(Model):
    """The first three stages, which run the same way on every claim."""

    opened: Moment
    assigned: Moment | None = None
    acknowledged: Moment | None = None
    covered: Moment | None = None


class Person(Model):
    name: str
    email: str


class ClaimSpec(Model):
    id: int
    handler: str | None
    name: str
    vehicle: str
    plate: str
    circumstances: tuple[Circumstance, ...]
    loss_date: date
    place: str
    report: str  # the email that opened the claim
    brief: str
    expect: ClaimStatus  # the status the stale engine must give at the start
    intake: Intake
    driver: str | None = None
    injured: str | None = None
    third_party: Person | None = None
    estimate: float = 3000
    missing: tuple[str, ...] = ()  # claim fields nobody knows yet
    steps: tuple[Step, ...] = ()

    @property
    def claim_id(self) -> str:
        return f"CLM-{YEAR}-{self.id:05}"

    @property
    def email(self) -> str:
        return f"{self.name.lower().replace(' ', '.')}@example.com"

    @property
    def policy_number(self) -> str:
        return f"PA-{700000 + self.id * 37}"

    @property
    def vin(self) -> str:
        return f"1SYN26TEST{self.id:07}"

    def new_claim(self) -> Claim:
        """The claim as it was when it opened."""
        contacts = [Contact(name=self.name, email=self.email, party=WaitingOn.CLAIMANT, verified=True)]
        if self.third_party:
            contacts.append(Contact(**dict(self.third_party), party=WaitingOn.THIRD_PARTY, verified=True))
        facts = {
            "vin": self.vin,
            "policy_number": self.policy_number,
            "loss_date": self.loss_date,
            "driver_name": self.driver or self.name,
            "injured_name": self.injured,
        }
        return Claim(
            claim_id=self.claim_id,
            team_id=TEAM_ID,
            policyholder_name=self.name,
            circumstances=self.circumstances,
            contacts=contacts,
            stage_entered_at=self.intake.opened,
            clock_started_at=self.intake.opened,
            **{name: value for name, value in facts.items() if name not in self.missing},
        )


class NewEmail(Model):
    """An email in the inbox that no agent has processed."""

    id: str
    at: Moment
    claim: int | None  # which claim its documents are filed under. Never stored on the email.
    from_address: str
    subject: str
    body: str
    documents: DocumentSpecs = ()


class ExpectedEmail(Model):
    """The right answers for one new email. Used only by tests and the evaluation."""

    email_id: str
    case: str
    claim_id: str | None  # None means human review
    stage: Stage | None  # where the claim belongs once the email is processed
    next_actor: WaitingOn | None
    sensitive_topics: tuple[str, ...] = ()
    is_automated: bool = False
    why: str


class TeamFile(Model):
    team: Team
    users: tuple[User, ...] = Field(min_length=1)


def _read(path: Path, kind: Any) -> Any:
    return TypeAdapter(kind).validate_python(yaml.safe_load(path.read_text(encoding="utf-8")))


def read_team(folder: Path = DATA_DIR) -> TeamFile:
    return _read(folder / "handlers.yaml", TeamFile)


def read_claims(folder: Path = DATA_DIR) -> list[ClaimSpec]:
    specs = [spec for path in sorted((folder / "claims").glob("*.yaml")) for spec in _read(path, list[ClaimSpec])]
    return sorted(specs, key=lambda spec: spec.id)


def read_new_emails(folder: Path = DATA_DIR) -> list[NewEmail]:
    return _read(folder / "inbox" / "emails.yaml", list[NewEmail])


def read_expected_emails(folder: Path = DATA_DIR) -> list[ExpectedEmail]:
    return _read(folder / "expected" / "emails.yaml", list[ExpectedEmail])
