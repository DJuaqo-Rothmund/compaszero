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
    m.models = {"flash": ["gemini-2.5-flash"], "pro": ["gemini-2.5-pro"], "lite": ["l"]}
    events = []

    def fake(key, model, body, progress, cancel):
        if "pro" in model:
            assert "tools" in body and body["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 128}
            raise M.MuseError("429|quota")
        assert "tools" not in body and body["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}
        progress("texto", "barra uno")
        return [{"text": "barra uno\nbarra dos"}]
    monkeypatch.setattr(m, "_stream", fake)
    lines, model = m.generate("k", "x", "pro", progress=lambda k, v: events.append((k, v)))
    assert lines == ["barra uno", "barra dos"] and model == "gemini-2.5-flash"
    assert ("texto", "barra uno") in events and any(k == "estado" for k, _ in events)


def test_pro_tools_then_write(monkeypatch):
    m = M.Muse(RhymeIndex())
    rounds = []

    def fake(key, model, body, progress, cancel):
        rounds.append(body)
        if len(rounds) == 1:
            return [{"functionCall": {"name": "contar_silabas", "args": {"barras": ["nace la idea"]}}}]
        resp = body["contents"][-1]["parts"][0]["functionResponse"]["response"]
        assert resp["conteo"][0]["al_rapear"] == 5
        return [{"text": "lista"}]
    monkeypatch.setattr(m, "_stream", fake)
    assert m._run("k", "gemini-3.5-pro", "x", tools=True) == ["lista"]
    assert rounds[0]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}


def test_sse_stream(monkeypatch):
    import http.server, threading, json as J
    chunks = [{"candidates": [{"content": {"parts": [{"text": "Primera barra\n"}]}}]},
              {"candidates": [{"content": {"parts": [{"text": "segunda barra"}]}}]}]

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for c in chunks:
                self.wfile.write(f"data: {J.dumps(c)}\r\n\r\n".encode())

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(M, "BASE", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setattr(M, "_ssl_context", lambda: None)
    seen = []
    parts = M.Muse(RhymeIndex())._stream("k", "m", {}, lambda k, v: seen.append(v), None)
    srv.shutdown()
    assert parts == [{"text": "Primera barra\nsegunda barra"}] and seen[-1] == "Primera barra\nsegunda barra"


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


def test_insert_after(tmp_path):
    from cz.db import Notebook
    nb = Notebook(str(tmp_path / "n.db"))
    sid = nb.create_song("x")
    a = nb.add_bar("uno", sid); nb.add_bar("tres", sid)
    nb.add_bar("dos", sid, after_id=a)
    assert [b.text for b in nb.bars(sid)] == ["uno", "dos", "tres"]


def test_custom_beat_prompt():
    from cz.inspiration import custom_beat_prompt
    d = custom_beat_prompt("romántico con saxofón")
    assert "saxophone" in d["prompt"] and "romantic" in d["prompt"] and "NO vocals" in d["prompt"]
    assert custom_beat_prompt("trap oscuro 140")["bpm"] == 140
    assert custom_beat_prompt("algo", bpm=90)["name"].endswith("90 BPM")
