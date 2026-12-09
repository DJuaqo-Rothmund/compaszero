"""Musa: asistente de IA para escribir barras, con Google Gemini (plan gratuito de AI Studio).

La IA no adivina rimas: usa como herramientas el motor de rimas y el contador de sílabas
de la app (function calling), y al final devuelve una propuesta por línea.

Modelos: se eligen solos consultando la lista de modelos de la cuenta (el mejor Flash como
principal, Pro para "Pulir con Pro", Flash-Lite de respaldo). Si un modelo no tiene cupo
(429) o no existe, se prueba el siguiente.
"""
import json
import re
import threading
import urllib.error
import urllib.request

from .discover import _ssl_context
from .syllables import count_line, count_line_sung

BASE = "https://generativelanguage.googleapis.com/v1beta"
FALLBACK = {"flash": ["gemini-2.5-flash"], "pro": ["gemini-2.5-pro"], "lite": ["gemini-2.5-flash-lite"]}

MODES = {
    "seguir": ("Continuar verso", "Escribe {n} barras que continúen el verso, con el mismo esquema de rima, "
                                   "tema y un largo parecido en sílabas al rapear."),
    "multi": ("Multisilábicas", "Escribe {n} barras alternativas que rimen de forma multisilábica (2 a 4 sílabas) "
                                "con el final de la barra elegida. Prefiere rimas de frase repartidas en varias palabras."),
    "punch": ("Punchline", "Escribe {n} punchlines para cerrar el bloque: remates con doble sentido, imagen fuerte "
                           "o giro inesperado, que rimen con la barra anterior."),
    "interna": ("Rima interna", "Reescribe la barra elegida de {n} formas con más rimas internas (asonantes que caigan "
                                "en los tiempos fuertes), manteniendo la idea y un largo similar."),
    "juego": ("Juegos de palabras", "Escribe {n} barras que continúen el verso usando recursos: calambur (mismos sonidos "
                                    "cortados en otras palabras, «plátano es / plata no es»), doble sentido, paronomasia "
                                    "(palabras casi iguales: «cayado / callado»), polisemia y aliteración. Usa buscar_calambur. "
                                    "Cada barra debe tener al menos un recurso que se note al rapearla."),
    "ideas": ("Lluvia de ideas", "Propón {n} ideas para barras sobre el tema: imágenes, metáforas, comparaciones y "
                                 "dobles sentidos, cada una ya escrita como una barra."),
}

SYSTEM = (
    "Eres Musa, coescritora de rap en español latinoamericano dentro de la app CompásZero. "
    "Ayudas a escribir barras con rimas complejas que aporten: imágenes concretas, metáforas propias, "
    "dobles sentidos, multisilábicas y rimas internas. Evitas clichés (amor/dolor, corazón/razón) y relleno. "
    "Respetas la voz, el tema y el vocabulario del autor; no lo corriges ni moralizas. "
    "Usa recursos que eleven la barra cuando aporten: calambur (mismos sonidos cortados en otras palabras), doble sentido, "
    "paronomasia, polisemia, aliteración, antítesis, metáfora y punchline; nunca los fuerces si suenan mal al rapear. "
    "Antes de responder usa las herramientas: busca rimas reales con buscar_rimas o rimas_de_frase "
    "y verifica la métrica con contar_silabas, ajustando hasta que el largo encaje. "
    "Respuesta final: SOLO las barras, una por línea, sin numerar, sin comillas ni explicaciones."
)


def _tools():
    s = {"type": "STRING"}
    return [{"functionDeclarations": [
        {"name": "buscar_rimas", "description": "Palabras del diccionario que riman con una palabra.",
         "parameters": {"type": "OBJECT", "properties": {
             "palabra": s, "tipo": {"type": "STRING", "enum": ["consonante", "asonante", "multisilabica", "cercana"]}},
             "required": ["palabra", "tipo"]}},
        {"name": "rimas_de_frase", "description": "Frases de 2 palabras que repiten las vocales y el acento del final de una barra.",
         "parameters": {"type": "OBJECT", "properties": {"barra": s}, "required": ["barra"]}},
        {"name": "buscar_calambur", "description": "Calambures: el sonido de las últimas palabras de una frase cortado en "
                                                   "otras palabras reales (plátano es -> plata no es).",
         "parameters": {"type": "OBJECT", "properties": {"frase": s}, "required": ["frase"]}},
        {"name": "contar_silabas", "description": "Cuenta sílabas de varias barras: gramaticales y al rapear (con sinalefa).",
         "parameters": {"type": "OBJECT", "properties": {"barras": {"type": "ARRAY", "items": s}}, "required": ["barras"]}},
    ]}]


class MuseError(Exception):
    pass


class Muse:
    def __init__(self, rhymes):
        self.rhymes = rhymes
        self.models = None  # {"flash": [...], "pro": [...], "lite": [...]}

    # ---------- HTTP ----------
    def _call(self, key, path, body=None, timeout=60):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{BASE}/{path}", data=data, method="POST" if data else "GET",
                                     headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode()).get("error", {}).get("message", "")
            except Exception:
                msg = ""
            raise MuseError(f"{e.code}|{msg}")
        except Exception as e:
            raise MuseError(f"0|Sin conexión ({e})")

    # ---------- modelos ----------
    @staticmethod
    def rank_models(names):
        """Ordena los modelos disponibles por familia (flash/pro/lite), del más nuevo al más viejo."""
        out = {"flash": [], "pro": [], "lite": []}
        for n in names:
            n = n.split("/")[-1]
            m = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-(flash-lite|flash|pro)(-preview[\w-]*|-latest|-\d{3})?", n)
            if not m:
                continue
            fam = "lite" if m.group(2) == "flash-lite" else m.group(2)
            stable = 0 if m.group(3) and "preview" in m.group(3) else 1
            out[fam].append(((float(m.group(1)), stable), n))
        return {k: [n for _, n in sorted(v, reverse=True)] or FALLBACK[k] for k, v in out.items()}

    def load_models(self, key):
        if self.models is None:
            try:
                r = self._call(key, "models?pageSize=200", timeout=20)
                names = [m["name"] for m in r.get("models", [])
                         if "generateContent" in m.get("supportedGenerationMethods", [])]
                self.models = self.rank_models(names)
            except MuseError as e:
                if e.args[0].startswith(("400", "401", "403")):
                    raise
                self.models = dict(FALLBACK)
        return self.models

    # ---------- herramientas locales ----------
    def run_tool(self, name, args):
        if name == "buscar_rimas":
            return {"rimas": self.rhymes.find(str(args.get("palabra", "")), args.get("tipo", "consonante"), 30)}
        if name == "rimas_de_frase":
            return {"frases": self.rhymes.phrases(str(args.get("barra", "")), 3, 25)}
        if name == "buscar_calambur":
            return {"calambures": self.rhymes.calambur(str(args.get("frase", "")), 20)}
        if name == "contar_silabas":
            return {"conteo": [{"barra": b, "silabas": count_line(b), "al_rapear": count_line_sung(b)}
                               for b in (args.get("barras") or [])[:12]]}
        return {"error": "herramienta desconocida"}

    # ---------- pedido ----------
    @staticmethod
    def prompt(mode, bars, focus="", theme="", n=4, extra=""):
        task = MODES[mode][1].format(n=n)
        ctx = "\n".join(bars[-16:]) if bars else "(todavía no hay barras)"
        sung = [count_line_sung(b) for b in bars[-8:] if b.strip()]
        avg = round(sum(sung) / len(sung)) if sung else 0
        parts = [f"Tarea: {task}", f"Barras del autor hasta ahora:\n{ctx}"]
        if focus:
            parts.append(f"Barra elegida: {focus}")
        if theme:
            parts.append(f"Tema: {theme}")
        if avg:
            parts.append(f"Largo de referencia: unas {avg} sílabas al rapear por barra.")
        if extra:
            parts.append(f"Indicaciones del autor: {extra}")
        return "\n\n".join(parts)

    @staticmethod
    def parse(text):
        out = []
        for ln in (text or "").splitlines():
            ln = re.sub(r"^\s*(?:[-*•·]|\d+[.)])\s*", "", ln).strip().strip('"«»“”').strip()
            if ln and not ln.endswith(":"):
                out.append(ln)
        return out

    def generate(self, key, text, tier="flash"):
        """Devuelve (barras, modelo_usado). tier: 'flash' o 'pro'. Cae a modelos más livianos si no hay cupo."""
        models = self.load_models(key)
        chain = (models["pro"][:2] if tier == "pro" else []) + models["flash"][:2] + models["lite"][:1]
        last = None
        for model in chain:
            try:
                return self._run(key, model, text), model
            except MuseError as e:
                last = e
                if not e.args[0].startswith(("429", "404", "503", "500")):
                    break
        raise last or MuseError("0|Sin modelos disponibles")

    def _run(self, key, model, text):
        contents = [{"role": "user", "parts": [{"text": text}]}]
        body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "tools": _tools(),
                "generationConfig": {"temperature": 1.0, "maxOutputTokens": 4096}}
        for _ in range(8):
            r = self._call(key, f"models/{model}:generateContent", dict(body, contents=contents))
            cands = r.get("candidates") or []
            if not cands:
                raise MuseError("0|" + (r.get("promptFeedback", {}).get("blockReason") or "Respuesta vacía"))
            content = cands[0].get("content") or {"role": "model", "parts": []}
            parts = content.get("parts") or []
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                lines = self.parse("".join(p.get("text", "") for p in parts if not p.get("thought")))
                if not lines:
                    raise MuseError("0|La IA no devolvió barras; prueba otra vez")
                return lines
            contents.append(content)  # tal cual (conserva firmas de razonamiento)
            contents.append({"role": "user", "parts": [
                {"functionResponse": {"name": c["name"], "response": self.run_tool(c["name"], c.get("args") or {})}}
                for c in calls]})
        raise MuseError("0|La IA dio demasiadas vueltas; prueba otra vez")

    def generate_async(self, key, text, tier, done):
        def work():
            try:
                lines, model = self.generate(key, text, tier)
                done(lines, model, None)
            except MuseError as e:
                done(None, None, friendly(e))
        threading.Thread(target=work, daemon=True).start()


def friendly(e: MuseError) -> str:
    code, _, msg = str(e.args[0]).partition("|")
    if code in ("400", "401", "403") and ("API key" in msg or "API_KEY" in msg or code != "400"):
        return "La clave de Gemini no es válida. Revísala en Ajustes."
    if code == "429":
        return "Se acabó el cupo gratis de hoy (o del minuto). Espera un poco y vuelve a intentar."
    if code == "0":
        return msg
    return f"Gemini respondió un error {code}: {msg[:120]}"
