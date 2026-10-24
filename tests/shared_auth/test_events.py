"""Тесты общего модуля работы с NATS.

Проверяется логика согласования потока: все сервисы пишут в один поток
`USER_EVENTS`, и он обязан покрывать subject'ы обоих сервисов.
"""

from unittest.mock import AsyncMock

import pytest
from shared_auth import events


class _StreamInfo:
    def __init__(self, subjects):
        self.config = type("Config", (), {"subjects": subjects})()


def _make_js(existing_subjects=None):
    """Мок JetStream: поток либо отсутствует, либо уже имеет часть subject'ов."""
    js = AsyncMock()
    if existing_subjects is None:
        js.stream_info = AsyncMock(side_effect=Exception("stream not found"))
    else:
        js.stream_info = AsyncMock(return_value=_StreamInfo(existing_subjects))
    return js


@pytest.mark.asyncio
async def test_creates_stream_with_all_subjects():
    """Если потока нет, он создаётся сразу со всеми subject'ами."""
    js = _make_js(existing_subjects=None)
    await events.ensure_stream(js)

    js.add_stream.assert_awaited_once()
    _, kwargs = js.add_stream.call_args
    assert kwargs["name"] == events.STREAM_NAME
    assert sorted(kwargs["subjects"]) == sorted(events.STREAM_SUBJECTS)
    js.update_stream.assert_not_awaited()


@pytest.mark.asyncio
async def test_adds_missing_subjects_to_existing_stream():
    """Поток, созданный другим сервисом, дополняется недостающими subject'ами.

    Без этого события отклонялись бы с ошибкой `nats: no response from stream`.
    """
    js = _make_js(existing_subjects=[events.SUBJECT_USER_REGISTERED])
    await events.ensure_stream(js)

    js.update_stream.assert_awaited_once()
    config = js.update_stream.call_args.args[0]
    assert sorted(config.subjects) == sorted(events.STREAM_SUBJECTS)
    js.add_stream.assert_not_awaited()


@pytest.mark.asyncio
async def test_leaves_complete_stream_untouched():
    """Полностью настроенный поток не пересоздаётся и не обновляется."""
    js = _make_js(existing_subjects=list(events.STREAM_SUBJECTS))
    await events.ensure_stream(js)

    js.add_stream.assert_not_awaited()
    js.update_stream.assert_not_awaited()


def test_publish_returns_none_on_broker_failure(monkeypatch):
    """Недоступный брокер не должен прерывать пользовательский сценарий."""

    def _raise(coro):
        raise Exception("nats down")

    monkeypatch.setattr(events.asyncio, "run", _raise)
    assert events.publish(events.SUBJECT_USER_REGISTERED, {"username": "alice"}) is None
