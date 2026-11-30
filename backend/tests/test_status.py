"""Status changes follow the diagram in docs/design.md section 5 and nothing else."""

import pytest
from django.contrib.auth import get_user_model

from accounts.models import Customer
from applications.models import Application
from applications.status import ALLOWED_MOVES, InvalidStatusMove, can_move, move

S = Application.Status

# Every arrow in the diagram
DIAGRAM = {
    (S.DRAFT, S.DOCS_PENDING),
    (S.DOCS_PENDING, S.NEEDS_CUSTOMER_ACTION),
    (S.NEEDS_CUSTOMER_ACTION, S.DOCS_PENDING),
    (S.DOCS_PENDING, S.VERIFIED),
    (S.DOCS_PENDING, S.FLAGGED),
    (S.VERIFIED, S.QUOTED),
    (S.FLAGGED, S.QUOTED),
    (S.VERIFIED, S.DOCS_PENDING),
    (S.FLAGGED, S.DOCS_PENDING),
    (S.QUOTED, S.ISSUED),
    (S.QUOTED, S.IN_REVIEW),
    (S.IN_REVIEW, S.ISSUED),
    (S.IN_REVIEW, S.NEEDS_CUSTOMER_ACTION),
    (S.IN_REVIEW, S.REJECTED),
}


@pytest.fixture
def application(db):
    user = get_user_model().objects.create_user("cust-9876543210")
    customer = Customer.objects.create(user=user, phone="9876543210")
    return Application.objects.create(customer=customer)


def test_allowed_moves_are_exactly_the_diagram():
    assert set(ALLOWED_MOVES) == set(S)
    allowed = {(a, b) for a, targets in ALLOWED_MOVES.items() for b in targets}
    assert allowed == DIAGRAM


@pytest.mark.parametrize("current", list(S))
@pytest.mark.parametrize("new", list(S))
def test_can_move_matches_the_diagram(current, new):
    assert can_move(current, new) == ((current, new) in DIAGRAM)


def test_clean_application_goes_from_draft_to_issued(application):
    for new in (S.DOCS_PENDING, S.VERIFIED, S.QUOTED, S.ISSUED):
        move(application, new)
    application.refresh_from_db()
    assert application.status == S.ISSUED


def test_flagged_application_goes_through_review(application):
    for new in (S.DOCS_PENDING, S.FLAGGED, S.QUOTED, S.IN_REVIEW, S.NEEDS_CUSTOMER_ACTION, S.DOCS_PENDING):
        move(application, new)
    assert Application.objects.get(pk=application.pk).status == S.DOCS_PENDING


@pytest.mark.parametrize(
    ("path", "bad_move"),
    [
        ([], S.ISSUED),  # draft straight to issued
        ([S.DOCS_PENDING], S.QUOTED),  # skipping the checks
        ([S.DOCS_PENDING, S.FLAGGED], S.ISSUED),  # flagged without review
        ([S.DOCS_PENDING, S.VERIFIED, S.QUOTED, S.ISSUED], S.DOCS_PENDING),  # issued is final
        ([S.DOCS_PENDING, S.FLAGGED, S.QUOTED, S.IN_REVIEW, S.REJECTED], S.ISSUED),  # rejected is final
        ([S.DOCS_PENDING], S.DOCS_PENDING),  # no move to the same status
    ],
)
def test_invalid_move_is_refused_and_nothing_is_saved(application, path, bad_move):
    for new in path:
        move(application, new)
    before = application.status
    with pytest.raises(InvalidStatusMove):
        move(application, bad_move)
    assert application.status == before
    assert Application.objects.get(pk=application.pk).status == before


def test_stale_copy_cannot_overwrite_a_newer_status(application):
    move(application, S.DOCS_PENDING)
    move(application, S.VERIFIED)
    move(application, S.QUOTED)
    stale = Application.objects.get(pk=application.pk)

    move(application, S.ISSUED)  # the first submit wins
    with pytest.raises(InvalidStatusMove, match="changed meanwhile"):
        move(stale, S.IN_REVIEW)  # a second submit from an old copy
    assert Application.objects.get(pk=application.pk).status == S.ISSUED


def test_move_updates_updated_at(application):
    before = Application.objects.get(pk=application.pk).updated_at
    move(application, S.DOCS_PENDING)
    assert Application.objects.get(pk=application.pk).updated_at > before
