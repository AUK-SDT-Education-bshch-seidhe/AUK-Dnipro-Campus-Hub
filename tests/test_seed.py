from sqlalchemy import func, select

from app.models import Club, ClubStatus, Event, User
from app.seed import seed


def test_seed_runs_twice_without_duplicates(session):
    seed(session)
    counts = [session.scalar(select(func.count()).select_from(m)) for m in (User, Club, Event)]
    seed(session)
    assert [session.scalar(select(func.count()).select_from(m)) for m in (User, Club, Event)] == counts
    assert counts == [6, 3, 5]

    pending = session.scalars(select(Club).where(Club.status == ClubStatus.pending)).all()
    assert [c.name for c in pending] == ["Blockchain & DAO Lab"]
