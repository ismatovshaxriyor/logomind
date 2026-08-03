"""Per-user notification stream — NOT part of the original spec's contract.

docs/backend-map.md is unchanged: progress still only flows device -> server
(write-only sync endpoints), content still only flows server -> device
(read-only). This is a same-account push channel layered on top, purely a
convenience (e.g. "a therapist assigned you something just now") — never a
substitute for sync, and the app must remain fully usable without it.
"""

from channels.generic.websocket import AsyncJsonWebsocketConsumer


class NotificationConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close()
            return
        self.group_name = f"user_{user.id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def notify(self, event):
        await self.send_json(event["payload"])
