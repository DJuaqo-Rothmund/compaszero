"""Bases disponibles: las incluidas en la app y las que importa el usuario."""
import os
import shutil

AUDIO_EXTS = (".wav", ".ogg", ".mp3", ".m4a", ".aac", ".flac", ".mp4", ".opus", ".webm", ".3gp")
BUNDLED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "beats")


def user_dir(data_dir: str) -> str:
    d = os.path.join(data_dir, "beats")
    os.makedirs(d, exist_ok=True)
    return d


def list_beats(data_dir: str) -> list[tuple[str, str]]:
    """[(nombre, ruta)] — primero las incluidas, luego las importadas."""
    out = []
    for folder in (BUNDLED, user_dir(data_dir)):
        for f in sorted(os.listdir(folder)):
            if f.lower().endswith(AUDIO_EXTS):
                out.append((os.path.splitext(f)[0], os.path.join(folder, f)))
    return out


def import_beat(data_dir: str, path: str, name: str | None = None) -> str:
    """Copia la base a la app. Con name la renombra (ej. "Boom bap nocturno 90 BPM") conservando la extensión."""
    base = os.path.basename(path)
    if name:
        safe = "".join(c for c in name if c.isalnum() or c in " -_.").strip()
        base = safe + os.path.splitext(base)[1].lower()
    dest = os.path.join(user_dir(data_dir), base)
    shutil.copyfile(path, dest)
    return dest


def import_data(data_dir: str, data: bytes, filename: str, name: str | None = None) -> str:
    """Igual que import_beat pero desde los bytes (Android a veces no entrega una ruta)."""
    ext = os.path.splitext(filename or "")[1].lower() or ".mp3"
    base = name or os.path.splitext(os.path.basename(filename or "pista"))[0]
    safe = "".join(c for c in base if c.isalnum() or c in " -_.").strip() or "pista"
    dest = os.path.join(user_dir(data_dir), safe + ext)
    with open(dest, "wb") as f:
        f.write(data)
    return dest
