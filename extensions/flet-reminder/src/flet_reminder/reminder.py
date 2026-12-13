"""Notificaciones locales programadas (Android): cada aviso con su hora y su texto."""
import flet as ft


@ft.control("Reminder")
class Reminder(ft.Service):
    async def request_permission(self) -> bool:
        """Android 13+: pide permiso para mostrar notificaciones. Devuelve si están activadas."""
        return bool(await self._invoke_method("request_permission", timeout=60))

    async def enabled(self) -> bool:
        return bool(await self._invoke_method("enabled"))

    async def schedule(self, items: list[dict]):
        """items: [{"at": epoch en milisegundos, "title": str, "body": str}]. Reemplaza los anteriores."""
        await self._invoke_method("schedule", {"items": items})

    async def cancel_all(self):
        await self._invoke_method("cancel_all")

    async def open_app(self, package: str, url: str | None = None) -> str:
        """Abre otra app instalada. Devuelve "ok:<cómo>" o "no:<motivo>"."""
        return str(await self._invoke_method("open_app", {"package": package, "url": url}))
