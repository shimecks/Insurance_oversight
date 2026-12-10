from claims.models.base import Model
from claims.models.enums import Role, WaitingOn


class User(Model):
    """A claims handler or manager."""

    user_id: str
    team_id: str
    name: str
    email: str
    role: Role


class Team(Model):
    team_id: str
    name: str
    manager_id: str
    auto_send_enabled: bool = True  # the team's off switch for automatic emails


class Contact(Model):
    """Someone outside the company who is on a claim."""

    name: str
    email: str
    party: WaitingOn  # claimant or third party
    verified: bool = False  # automatic emails go only to verified contacts
