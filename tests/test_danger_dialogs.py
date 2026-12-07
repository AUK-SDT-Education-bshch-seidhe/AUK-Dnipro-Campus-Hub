import html

from sqlalchemy import select

from app.models import Club, Event, EventStatus
from tests.conftest import log_in


def career(session) -> Event:
    session.expire_all()
    return session.scalar(select(Event).where(Event.title == "Career Fair Prep"))


def test_cancel_event_needs_the_title(client, session, demo):
    event = career(session)
    log_in(client, demo["staff"])
    page = client.get(f"/events/{event.id}/manage").text
    assert 'data-dialog-open="cancel-event"' in page

    r = client.post(f"/events/{event.id}/cancel", data={"confirm": "career fair"})
    assert r.status_code == 422
    assert "type the event title exactly" in html.unescape(r.text)
    assert career(session).status == EventStatus.published

    r = client.post(f"/events/{event.id}/cancel", data={"confirm": event.title})
    assert r.status_code == 303
    assert career(session).status == EventStatus.cancelled


def test_cancel_event_still_checks_rights_first(client, session, demo):
    event = career(session)
    log_in(client, demo["student"])
    assert client.post(f"/events/{event.id}/cancel", data={"confirm": event.title}).status_code == 403


def test_withdraw_uses_a_dialog(client, session, demo):
    club = session.scalar(select(Club).where(Club.name == "Blockchain & DAO Lab"))
    club.status = club.status.rejected
    club.rejection_reason = "Not now"
    session.commit()
    log_in(client, demo["student"])
    for page in ("/clubs", f"/clubs/{club.id}"):
        text = client.get(page).text
        assert f'data-dialog-open="withdraw-{club.id}"' in text
        assert "return confirm(" not in text
