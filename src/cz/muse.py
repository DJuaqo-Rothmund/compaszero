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
    "entre": ("Entrelínea", "Escribe {n} opciones de una barra que vaya ENTRE la barra elegida y la barra siguiente: "
                            "que conecte la idea de ambas, rime con la elegida y deje servida la siguiente."),
    "reescribir": ("Reescribir", "Reescribe la barra elegida de {n} formas mejores: imagen más concreta, mejor rima final "
                                 "y fluidez al rapear, manteniendo la idea y un largo similar."),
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
    "Apóyate en los datos del motor de rimas que vienen en el pedido (son rimas reales del español). "
    "Si tienes herramientas, úsalas como máximo una o dos veces para verificar rimas y sílabas. "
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
    def prompt(self, mode, bars, focus="", theme="", n=4, extra="", after=""):
        task = MODES[mode][1].format(n=n)
        ctx = "\n".join(bars[-16:]) if bars else "(todavía no hay barras)"
        sung = [count_line_sung(b) for b in bars[-8:] if b.strip()]
        avg = round(sum(sung) / len(sung)) if sung else 0
        parts = [f"Tarea: {task}", f"Barras del autor hasta ahora:\n{ctx}"]
        if focus:
            parts.append(f"Barra elegida: {focus}")
        if after:
            parts.append(f"Barra siguiente: {after}")
        if theme:
            parts.append(f"Tema: {theme}")
        if avg:
            parts.append(f"Largo de referencia: unas {avg} sílabas al rapear por barra.")
        if extra:
            parts.append(f"Indicaciones del autor: {extra}")
        g = self.grounding(bars, focus)
        if g:
            parts.append(g)
        return "\n\n".join(parts)

    @staticmethod
    def parse(text):
        out = []
        for ln in (text or "").splitlines():
            ln = re.sub(r"^\s*(?:[-*•·]|\d+[.)])\s*", "", ln).strip().strip('"«»“”').strip()
            if ln and not ln.endswith(":"):
                out.append(ln)
        return out

    # ---------- datos locales para darle a la IA sin herramientas (más rápido) ----------
    def grounding(self, bars, focus=""):
        """Rimas, frases y calambures del final de la barra clave + métrica, calculados en el teléfono."""
        line = focus or (bars[-1] if bars else "")
        if not line.strip():
            return ""
        from .rhymes import last_word
        lw = last_word(line)
        out = [f"Datos del motor de rimas para «{line}» (úsalos, son rimas reales):"]
        for kind, label in (("consonante", "consonantes"), ("asonante", "asonantes"), ("multisilabica", "multisilábicas")):
            ws = self.rhymes.find(lw, kind, 18) if lw else []
            if ws:
                out.append(f"- Rimas {label} con «{lw}»: {', '.join(ws)}")
        fr = self.rhymes.phrases(line, 3, 12)
        if fr:
            out.append(f"- Rimas de frase: {', '.join(fr)}")
        cal = self.rhymes.calambur(line, 8)
        if cal:
            out.append(f"- Calambures posibles: {', '.join(cal)}")
        return "\n".join(out)

    def generate(self, key, text, tier="flash", progress=None, cancel=None):
        """Devuelve (barras, modelo_usado). tier: 'flash' (rápido, sin herramientas) o 'pro' (revisa con herramientas).
        progress(tipo, valor): ('estado', 'Buscando rimas…') o ('texto', lo escrito hasta ahora)."""
        models = self.load_models(key)
        chain = (models["pro"][:2] if tier == "pro" else []) + models["flash"][:2] + models["lite"][:1]
        last = None
        for model in chain:
            try:
                if progress:
                    progress("estado", f"Conectando con {model}…")
                return self._run(key, model, text, tools=model in models["pro"], progress=progress, cancel=cancel), model
            except MuseError as e:
                last = e
                if not e.args[0].startswith(("429", "404", "503", "500")):
                    break
        raise last or MuseError("0|Sin modelos disponibles")

    @staticmethod
    def thinking(model):
        """Razonamiento corto: responde mucho más rápido (las barras no necesitan pensar minutos)."""
        m = re.search(r"gemini-(\d+)", model)
        major = int(m.group(1)) if m else 2
        if major >= 3:
            return {"thinkingLevel": "low"}
        return {"thinkingBudget": 128 if "pro" in model else 0}

    def _stream(self, key, model, body, progress, cancel):
        """streamGenerateContent (SSE): entrega el texto a medida que se escribe."""
        data = json.dumps(body).encode()
        req = urllib.request.Request(f"{BASE}/models/{model}:streamGenerateContent?alt=sse", data=data, method="POST",
                                     headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        parts, text = [], ""
        try:
            with urllib.request.urlopen(req, timeout=90, context=_ssl_context()) as r:
                for raw in r:
                    if cancel and cancel():
                        raise MuseError("0|Cancelado")
                    ln = raw.decode("utf-8", "ignore").strip()
                    if not ln.startswith("data:"):
                        continue
                    chunk = json.loads(ln[5:])
                    for c in chunk.get("candidates") or []:
                        for p in (c.get("content") or {}).get("parts") or []:
                            if "text" in p and not p.get("thought"):
                                text += p["text"]
                                if progress:
                                    progress("texto", text)
                                if parts and "text" in parts[-1] and not parts[-1].get("thought"):
                                    parts[-1] = dict(parts[-1], text=parts[-1]["text"] + p["text"])
                                    continue
                            parts.append(p)
                    if not chunk.get("candidates") and chunk.get("promptFeedback", {}).get("blockReason"):
                        raise MuseError("0|Bloqueado: " + chunk["promptFeedback"]["blockReason"])
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode()).get("error", {}).get("message", "")
            except Exception:
                msg = ""
            raise MuseError(f"{e.code}|{msg}")
        except MuseError:
            raise
        except Exception as e:
            raise MuseError(f"0|Sin conexión ({e})")
        return parts

    TOOL_LABELS = {"buscar_rimas": "Buscando rimas para «{palabra}»", "rimas_de_frase": "Buscando rimas de frase",
                   "buscar_calambur": "Buscando calambures", "contar_silabas": "Contando sílabas de sus barras"}

    def _run(self, key, model, text, tools=False, progress=None, cancel=None):
        contents = [{"role": "user", "parts": [{"text": text}]}]
        gen = {"temperature": 1.0, "maxOutputTokens": 2048, "thinkingConfig": self.thinking(model)}
        body = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "generationConfig": gen}
        if tools:
            body["tools"] = _tools()
        for rnd in range(4):
            if tools and rnd >= 2:  # ya revisó dos veces: que escriba
                body["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}
            if progress:
                progress("estado", "Escribiendo…" if rnd == 0 else "Escribiendo con lo que encontró…")
            try:
                parts = self._stream(key, model, dict(body, contents=contents), progress, cancel)
            except MuseError as e:
                if e.args[0].startswith("400") and "thinking" in e.args[0].lower() and "thinkingConfig" in gen:
                    gen.pop("thinkingConfig")
                    continue
                raise
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                lines = self.parse("".join(p.get("text", "") for p in parts if not p.get("thought")))
                if not lines:
                    raise MuseError("0|La IA no devolvió barras; prueba otra vez")
                return lines
            contents.append({"role": "model", "parts": parts})  # tal cual (conserva firmas de razonamiento)
            results = []
            for c in calls:
                if progress:
                    args = c.get("args") or {}
                    progress("estado", self.TOOL_LABELS.get(c["name"], c["name"]).format(palabra=args.get("palabra", "")))
                results.append({"functionResponse": {"name": c["name"], "response": self.run_tool(c["name"], c.get("args") or {})}})
            contents.append({"role": "user", "parts": results})
        raise MuseError("0|La IA dio demasiadas vueltas; prueba otra vez")

    def generate_async(self, key, text, tier, done, progress=None, cancel=None):
        def work():
            try:
                lines, model = self.generate(key, text, tier, progress, cancel)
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
