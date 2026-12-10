"""What every action by a person needs: the claim's lock, the person's role and the stage rules."""

from collections.abc import Iterator
from contextlib import contextmanager

from claims.agent.workflow import record
from claims.approvals.workflow import DeskContext
from claims.data import ClaimDetail
from claims.models import Claim, MoveProposal, Role, TimelineKind, User, WaitingOn
from claims.rules import move_claim
from claims.rules.interfaces import ClaimLock


class NotAllowed(Exception):
    """This person can't do this, or there is nothing left to decide. The message is safe to show."""


class ClaimBusy(Exception):
    """Another agent or person is changing the claim. Try again shortly."""


class DeskBase:
    def __init__(self, context: DeskContext, lock: ClaimLock):
        self.context = context
        self._store = context.store
        self._lock = lock

    @contextmanager
    def _hold(self, claim_id: str) -> Iterator[None]:
        with self._lock.hold(claim_id) as locked:
            if not locked:
                raise ClaimBusy(f"{claim_id} is being worked on")
            yield

    def _detail(self, claim_id: str) -> ClaimDetail:
        if detail := self._store.get_claim(claim_id):
            return detail
        raise NotAllowed("There is no such claim")

    def _user(self, team_id: str, user_id: str) -> User:
        user = next((u for u in self._store.list_users(team_id) if u.user_id == user_id), None)
        if user is None:
            raise NotAllowed("This person is not on the claim's team")
        return user

    @staticmethod
    def _check_handler(claim: Claim, user: User) -> None:
        """Any handler on the team may act on a claim nobody has yet."""
        if user.role is not Role.HANDLER or claim.handler_id not in (user.user_id, None):
            raise NotAllowed("Only the claim's handler can decide this")

    def _move(
        self, detail: ClaimDetail, proposal: MoveProposal, user_id: str, key: str, data: dict,
        waiting_on: WaitingOn = WaitingOn.HANDLER,
    ) -> Claim:
        now = self.context.clock.now()
        moved = move_claim(
            detail.claim, proposal, detail.documents, now, self.context.config, confirmed_by=user_id, waiting_on=waiting_on
        )
        record(
            self.context, detail.claim, key, now, TimelineKind.STAGE_MOVED, user_id,
            f"Moved to {proposal.to_stage.label}", changed=moved,
            data=data | {"from": detail.claim.stage.value, "to": proposal.to_stage.value, "evidence": proposal.evidence},
        )
        return moved
