from unittest.mock import patch

from flask_auth_service import events


@patch("flask_auth_service.events.publish")
def test_publish_user_registered_sends_expected_payload(mock_publish):
    """Событие регистрации отправляется в правильный subject с username."""
    events.publish_user_registered("alice")
    mock_publish.assert_called_once_with(events.SUBJECT, {"username": "alice"})


def test_wrapper_delegates_to_shared_publish():
    """Обёртка сервиса не содержит собственной логики работы с брокером.

    Обработка ошибок NATS сосредоточена в `shared_auth.events.publish` и
    проверяется в tests/shared_auth/test_events.py.
    """
    assert events.publish.__module__ == "shared_auth.events"


def test_subject_matches_contract():
    """Subject события соответствует контракту `user.registered`."""
    assert events.SUBJECT == "user.registered"
