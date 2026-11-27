"""API Gateway package.

Пакет нужен, чтобы тесты могли импортировать модуль как `gateway.gateway`
и подменять зависимости через `patch("gateway.gateway.requests.request")`.
"""
