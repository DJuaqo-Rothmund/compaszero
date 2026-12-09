import json

from cz import muse as M
from cz.db import Notebook
from cz.rhymes import RhymeIndex


def test_rank_models():
    r = M.Muse.rank_models(["models/gemini-2.5-flash", "models/gemini-3.5-flash-preview-05", "models/gemini-3.5-flash",
                            "models/gemini-2.5-pro", "models/gemini-2.5-flash-lite", "models/gemini-2.5-flash-image",
                            "models/embedding-001"])
    assert r["flash"][0] == "gemini-3.5-flash" and r["pro"] == ["gemini-2.5-pro"]
    assert r["lite"] == ["gemini-2.5-flash-lite"]


def test_parse():
    assert M.Muse.parse('Aquí van:\n1. «Camino solo»\n- por la calle\n\n') == ["Camino solo", "por la calle"]


def test_tool_loop(monkeypatch):
    m = M.Muse(RhymeIndex())
    m.models = {"flash": ["f"], "pro": ["p"], "lite": ["l"]}
    calls = []

    def fake(key, path, body=None, timeout=60):
        calls.append((path, body))
        if path.startswith("models/p"):
            raise M.MuseError("429|quota")
        if len(body["contents"]) == 1:
            return {"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "contar_silabas", "args": {"barras": ["nace la idea"]}}}]}}]}
        resp = body["contents"][-1]["parts"][0]["functionResponse"]["response"]
        assert resp["conteo"][0]["al_rapear"] == 5
        return {"candidates": [{"content": {"parts": [{"text": "barra uno\nbarra dos"}]}}]}
    monkeypatch.setattr(m, "_call", fake)
    lines, model = m.generate("k", "x", "pro")
    assert lines == ["barra uno", "barra dos"] and model == "f"


def test_key_not_in_backup(tmp_path):
    nb = Notebook(str(tmp_path / "a.db"))
    nb.set_setting("gemini_api_key", "secreto")
    nb.set_setting("theme", "Papel")
    out = nb.export_json()
    assert "secreto" not in out and "Papel" in out


def test_daily_fill():
    import datetime
    from cz import inspiration as I
    a = I.daily_fill(datetime.date(2026, 12, 8))
    assert a == I.daily_fill(datetime.date(2026, 12, 8)) and len(a["lines"]) == 2 and len(a["words"]) == 3
    assert I.daily_fill(datetime.date(2026, 12, 8), seed=1) != a
    assert I.words_used(["camino", "corazón", "luz"], "Mi Corazon y mis caminos") == ["camino", "corazón"]


def test_beat_prompt(tmp_path):
    import datetime
    from cz import beats, inspiration as I
    d = I.daily_beat_prompt(datetime.date(2026, 12, 9))
    assert d == I.daily_beat_prompt(datetime.date(2026, 12, 9)) and f"{d['bpm']} BPM" in d["prompt"]
    assert "NO vocals" in d["prompt"] and d["name"].endswith("BPM")
    src = tmp_path / "flow_123.MP3"
    src.write_bytes(b"x")
    out = beats.import_beat(str(tmp_path), str(src), d["name"])
    assert out.endswith(d["name"] + ".mp3")


def test_reminder_items():
    import datetime
    from cz import inspiration as I
    items = I.reminder_items(datetime.date.today(), 19, days=14)
    assert 13 <= len(items) <= 14 and all("usa:" in i["title"] for i in items)
    assert items == sorted(items, key=lambda i: i["at"]) and len({i["body"] for i in items}) > 5


def test_calambur():
    from cz.rhymes import RhymeIndex, phonetic
    r = RhymeIndex()
    assert phonetic("halla") == phonetic("aya") and phonetic("vaca") == phonetic("baca")
    assert "plata no es" in r.calambur("plátano es")
    assert "es conde" in r.calambur("esconde")
    assert r.calambur("") == []
