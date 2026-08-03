"""Aggregates websocket_urlpatterns from every app that defines one."""

from apps.common.routing import websocket_urlpatterns as common_ws

websocket_urlpatterns = [*common_ws]
