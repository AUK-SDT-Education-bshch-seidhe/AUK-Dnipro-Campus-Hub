from tests.conftest import log_in


def test_rules_and_privacy_are_open_to_everyone(client, make_user):
    for logged_in in (False, True):
        if logged_in:
            log_in(client, make_user("student"))
        rules, privacy = client.get("/rules"), client.get("/privacy")
        assert rules.status_code == 200 and "Community rules" in rules.text
        assert privacy.status_code == 200 and "Privacy notice" in privacy.text


def test_every_page_links_to_them(client, make_user):
    log_in(client, make_user("student"))
    page = client.get("/events").text
    assert 'href="/rules"' in page and 'href="/privacy"' in page
    # the feedback form has no link to itself, but keeps the other two
    form = client.get("/feedback").text
    assert 'href="/feedback?page=' not in form and 'href="/privacy"' in form


def test_sign_up_points_to_the_rules(client):
    page = client.get("/register").text
    assert "you agree to the" in page and 'href="/rules"' in page
