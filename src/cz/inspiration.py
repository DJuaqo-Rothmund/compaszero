"""Reto diario, banco de temas y palabras para el freestyle."""
import datetime
import random
import re

TEMAS = [
    "Una calle que te vio crecer", "Lo que nunca le dijiste a tu viejo", "El primer beat que te voló la cabeza",
    "La ciudad de noche desde la micro", "Un amigo que se fue", "Lo que harías con un millón",
    "Tu barrio contado como película", "Carta a tu yo de 15 años", "El silencio antes de subir al escenario",
    "La plata y lo que cambia", "Un amor que fue tormenta", "Las cicatrices que no se ven",
    "El día que casi lo dejas todo", "Lo que aprendiste perdiendo", "Rap como terapia",
    "Una mesa familiar", "El tiempo que no vuelve", "Sueños con olor a cemento",
    "Contra el reloj", "Lo que el espejo no muestra", "La fe cuando no hay nada",
    "Un día normal de laburo", "El ruido de las redes", "La primera vez que te creíste el cuento",
    "Promesas a tu madre", "El hambre (de verdad y de ganas)", "Ser distinto en un lugar igual",
    "Batalla contra ti mismo", "Las luces de la ciudad", "Lo que dejarías escrito",
]

PALABRAS = [
    "fuego", "espejo", "cemento", "reloj", "sombra", "corona", "barrio", "tormenta", "cicatriz", "orgullo",
    "silencio", "calle", "luna", "dinero", "veneno", "raíz", "cadena", "vuelo", "ceniza", "tinta",
    "micrófono", "trueno", "herida", "victoria", "camino", "familia", "frío", "lealtad", "humo", "ritmo",
    "escalera", "cristal", "pantalla", "memoria", "promesa", "puño", "abismo", "semilla", "faro", "laberinto",
    "madrugada", "tren", "ventana", "batalla", "oro", "papel", "cielo", "lluvia", "huella", "bandera",
]


def daily(day: datetime.date | None = None) -> tuple[str, str]:
    """(tema, palabra obligatoria) del día: igual para todo el día, cambia cada día."""
    day = day or datetime.date.today()
    rng = random.Random(day.toordinal())
    return rng.choice(TEMAS), rng.choice(PALABRAS)


def random_theme() -> str:
    return random.choice(TEMAS)


def random_word(exclude: str = "") -> str:
    return random.choice([w for w in PALABRAS if w != exclude])


# ---------- reto "Completa sobre la pista" ----------
# Dos líneas de arranque: la segunda queda abierta para que tú la cierres y sigas.
ARRANQUES = [
    ("Salgo de casa con la noche en el bolsillo,", "las luces de la esquina me dicen que…"),
    ("Tengo una libreta llena de cosas que no dije,", "y cada página que arranco…"),
    ("El micro suena antes de que llegue la idea,", "como si el beat supiera…"),
    ("Mi vieja reza mientras yo escribo,", "los dos pedimos lo mismo:"),
    ("Subí la escalera sin mirar los escalones,", "porque abajo quedaron…"),
    ("La ciudad duerme pero yo no tengo sueño,", "tengo hambre de…"),
    ("Me dijeron que esto no era para mí,", "y aquí estoy, con…"),
    ("Cuento monedas con la mano que escribe,", "el rap no paga pero…"),
    ("Hay silencios que pesan más que un grito,", "el mío suena a…"),
    ("Desde la ventana de la micro veo el barrio,", "cada calle tiene…"),
    ("Le escribo a mi yo de quince años,", "le diría que…"),
    ("Si la vida es un beat yo voy a contratiempo,", "pero cuando caigo…"),
    ("No vine a competir, vine a dejar huella,", "que cuando me vaya…"),
    ("El espejo me pregunta quién soy,", "y yo le contesto…"),
    ("Tengo cicatrices que no salen en las fotos,", "las llevo como…"),
    ("Hoy el cielo está gris pero mi tinta no,", "escribo hasta que…"),
    ("Mi barrio no sale en las postales,", "pero si lo miras bien…"),
    ("Perdí más veces de las que gané,", "y de cada derrota…"),
    ("Apago el celular para escuchar mi voz,", "lo primero que me dice…"),
    ("El tren pasa y se lleva lo que pienso,", "me quedo solo con…"),
    ("Cuatro paredes y un sueño de concreto,", "construyo con palabras…"),
    ("La madrugada es mi estudio de grabación,", "el eco de la calle…"),
    ("No tengo corona pero tengo palabra,", "y en este juego eso vale…"),
    ("Mis amigos se fueron por caminos distintos,", "algunos volvieron con…"),
    ("Respiro hondo antes del primer verso,", "el miedo se convierte en…"),
    ("Escribo con la luz que se cuela por la puerta,", "lo que no se ve…"),
    ("El reloj corre y yo sigo en la misma esquina,", "pero mi cabeza ya…"),
    ("Me crié entre ruido de feria y radio vieja,", "por eso mi flow…"),
    ("Si me caigo es para tomar impulso,", "la gravedad no sabe que…"),
    ("Traigo en la voz lo que callaron los míos,", "cada rima es…"),
]


def daily_fill(day: datetime.date | None = None, seed: int = 0) -> dict:
    """Reto del día para completar sobre una pista: 2 líneas de arranque + 3 palabras obligatorias."""
    day = day or datetime.date.today()
    rng = random.Random(day.toordinal() * 7 + 13 + seed * 1001)
    a, b = rng.choice(ARRANQUES)
    return {"lines": [a, b], "words": rng.sample(PALABRAS, 3), "seed": rng.randrange(10 ** 6)}


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def words_used(words: list[str], text: str) -> list[str]:
    """Palabras obligatorias que aparecen en lo dicho (sin tildes; acepta plurales simples)."""
    t = " " + " ".join(_norm(text).replace(",", " ").replace(".", " ").split()) + " "
    return [w for w in words if any(f" {_norm(w)}{suf} " in t for suf in ("", "s", "es"))]


# ---------- pista del día (prompt para Google Flow Music) ----------
ESTILOS_PISTA = [  # (nombre, rango BPM, descripción en inglés para el modelo de música)
    ("Boom bap", (84, 94), "classic 90s boom bap hip hop beat, dusty swung drums, punchy kick and crisp snare"),
    ("Trap", (136, 150), "modern trap beat, rolling hi-hats, deep 808 bass, sparse hard snare"),
    ("Lo-fi", (72, 85), "lo-fi hip hop beat, vinyl crackle, warm tape saturation, lazy laid-back drums"),
    ("Drill", (140, 146), "drill beat, sliding 808s, syncopated hi-hats, dark tense atmosphere"),
    ("Jazz rap", (86, 96), "jazz rap beat, upright bass, brushed drums, smoky late-night feel"),
    ("Old school", (95, 102), "old school hip hop break beat, funky breakbeat drums, scratches"),
    ("Reggaetón oscuro", (90, 98), "dark dembow rhythm, minimal moody synths, heavy low end"),
    ("Cinemático", (80, 90), "cinematic hip hop beat, epic strings, big hard drums, tension and release"),
]
CLIMAS = [
    ("melancólico", "melancholic, nostalgic"), ("rabioso", "aggressive, angry, raw"),
    ("nocturno", "nocturnal, city at night, rainy"), ("épico", "triumphant, epic, motivational"),
    ("callejero", "gritty street feel, underground"), ("introspectivo", "introspective, calm, deep"),
    ("misterioso", "mysterious, suspenseful"), ("soleado", "warm, sunny, hopeful"),
]
INSTRUMENTOS = [
    ("piano", "melancholic piano chords"), ("guitarra", "nylon guitar loop"), ("cuerdas", "orchestral strings"),
    ("sinte", "analog synth pads"), ("sample soul", "chopped soul vocal sample (no lyrics)"),
    ("charango", "andean charango melody"), ("saxo", "smooth saxophone phrases"), ("rhodes", "rhodes electric piano"),
    ("flauta", "airy flute melody"), ("bajo funk", "funky slap bass line"),
]


def daily_beat_prompt(day: datetime.date | None = None, seed: int = 0) -> dict:
    """Idea de pista del día para crearla en Google Flow Music (prompt en inglés, que entienden mejor)."""
    day = day or datetime.date.today()
    rng = random.Random(day.toordinal() * 31 + 5 + seed * 977)
    est, (lo, hi), desc = rng.choice(ESTILOS_PISTA)
    clima, clima_en = rng.choice(CLIMAS)
    inst = rng.sample(INSTRUMENTOS, 2)
    bpm = rng.randint(lo, hi)
    prompt = (f"Instrumental hip hop beat for rapping, NO vocals. {desc}. {bpm} BPM, 4/4. "
              f"Mood: {clima_en}. Featuring {inst[0][1]} and {inst[1][1]}. "
              "Steady groove with space for the rapper, loopable 16-bar sections, about 2 minutes, clean mix.")
    name = f"{est} {clima} {bpm} BPM"
    return {"name": name, "bpm": bpm, "summary": f"{est} {clima} con {inst[0][0]} y {inst[1][0]}, {bpm} BPM",
            "prompt": prompt}


def reminder_items(start: datetime.date, hour: int, days: int = 14, minute: int = 0) -> list[dict]:
    """Avisos de los próximos días, cada uno con la frase y la pista de su día (hora local)."""
    import time as _t
    out = []
    now = _t.time()
    for i in range(days + 1):
        d = start + datetime.timedelta(days=i)
        at = _t.mktime((d.year, d.month, d.day, hour, minute, 0, 0, 0, -1))
        if at <= now:
            continue
        ch, beat = daily_fill(d), daily_beat_prompt(d)
        out.append({"at": int(at * 1000),
                    "title": f"Reto del día · usa: {', '.join(ch['words'])}",
                    "body": f"«{ch['lines'][0]} {ch['lines'][1]}»\nPista: {beat['summary']}. Toca para completarlo."})
        if len(out) >= days:
            break
    return out


# ---------- creador de prompts de pista (ideas del usuario → prompt para Flow Music) ----------
import unicodedata as _ud


def _norm(t):
    return "".join(c for c in _ud.normalize("NFD", (t or "").lower()) if _ud.category(c) != "Mn")


# palabra clave (sin tildes) → (nombre, texto en inglés)
GENEROS_KW = {
    "boom bap": "Boom bap", "boombap": "Boom bap", "trap": "Trap", "lofi": "Lo-fi", "lo-fi": "Lo-fi", "lo fi": "Lo-fi",
    "drill": "Drill", "jazz": "Jazz rap", "old school": "Old school", "oldschool": "Old school",
    "reggaeton": "Reggaetón oscuro", "dembow": "Reggaetón oscuro", "cinematic": "Cinemático", "cinematico": "Cinemático",
    "pelicula": "Cinemático",
}
_GEN_DESC = {n: (r, d) for n, r, d in ESTILOS_PISTA}
_GEN_DESC.update({
    "R&B": ((70, 85), "smooth R&B hip hop beat, soft drums, lush chords"),
    "Funk": ((96, 108), "funky hip hop groove, live bass, tight drums, wah guitar"),
    "Cumbia rap": ((92, 100), "cumbia hip hop fusion, guacharaca shaker, cumbia bass, rap drums"),
    "Rock rap": ((88, 100), "rap rock beat, distorted guitar riffs, live heavy drums"),
    "Electrónico": ((120, 130), "electronic hip hop beat, punchy synths, sidechain pulse"),
})
GENEROS_KW.update({"rnb": "R&B", "r&b": "R&B", "r and b": "R&B", "funk": "Funk", "cumbia": "Cumbia rap",
                   "rock": "Rock rap", "electronico": "Electrónico", "electronica": "Electrónico", "edm": "Electrónico"})
CLIMAS_KW = {
    "romantic": ("romántico", "romantic, warm, intimate, sensual"), "amor": ("romántico", "romantic, tender, warm"),
    "enamor": ("romántico", "romantic, in love, warm"), "sensual": ("sensual", "sensual, smooth, intimate"),
    "triste": ("triste", "sad, emotional, heartbroken"), "melancol": ("melancólico", "melancholic, nostalgic"),
    "nostalg": ("nostálgico", "nostalgic, bittersweet"), "oscur": ("oscuro", "dark, ominous"),
    "rabi": ("rabioso", "aggressive, angry, raw"), "agresiv": ("agresivo", "aggressive, hard-hitting"),
    "noche": ("nocturno", "nocturnal, city at night"), "nocturn": ("nocturno", "nocturnal, city at night"),
    "lluvi": ("lluvioso", "rainy, grey, reflective"), "epic": ("épico", "epic, triumphant"),
    "motiv": ("motivador", "motivational, uplifting, determined"), "feliz": ("alegre", "happy, joyful, bright"),
    "alegr": ("alegre", "happy, joyful, bright"), "verano": ("veraniego", "summer vibes, sunny, warm"),
    "playa": ("playero", "beach vibes, breezy, sunny"), "calle": ("callejero", "gritty street feel, underground"),
    "barrio": ("de barrio", "gritty neighborhood street feel"), "chill": ("relajado", "chill, relaxed, laid-back"),
    "relaj": ("relajado", "chill, relaxed, laid-back"), "tranqu": ("tranquilo", "calm, peaceful"),
    "misteri": ("misterioso", "mysterious, suspenseful"), "tens": ("tenso", "tense, suspenseful"),
    "guerra": ("bélico", "war-like, marching, intense"), "espacial": ("espacial", "spacey, cosmic, floating"),
    "sueno": ("onírico", "dreamy, hazy, ethereal"), "sonador": ("onírico", "dreamy, hazy, ethereal"),
    "fiesta": ("fiestero", "party energy, bouncy"), "introspect": ("introspectivo", "introspective, deep"),
    "religi": ("espiritual", "spiritual, gospel-like, uplifting"), "espiritual": ("espiritual", "spiritual, uplifting"),
}
INSTR_KW = {
    "saxo": ("saxofón", "smooth saxophone melodies"), "piano": ("piano", "expressive piano chords"),
    "guitarr": ("guitarra", "guitar melody"), "electrica": ("guitarra eléctrica", "electric guitar licks"),
    "acustic": ("guitarra acústica", "acoustic guitar fingerpicking"), "violin": ("violín", "emotional violin lines"),
    "cuerda": ("cuerdas", "orchestral strings"), "chelo": ("chelo", "deep cello lines"), "cello": ("chelo", "deep cello lines"),
    "trompeta": ("trompeta", "muted jazz trumpet"), "flauta": ("flauta", "airy flute melody"),
    "charango": ("charango", "andean charango melody"), "quena": ("quena", "andean quena flute"),
    "zampo": ("zampoña", "andean panpipes"), "acordeon": ("acordeón", "accordion melody"),
    "rhodes": ("rhodes", "warm rhodes electric piano"), "organo": ("órgano", "soulful hammond organ"),
    "sinte": ("sintetizador", "analog synth pads"), "synth": ("sintetizador", "analog synth pads"),
    "808": ("808", "deep booming 808 bass"), "bajo": ("bajo", "groovy bass line"), "contrabajo": ("contrabajo", "upright bass"),
    "campana": ("campanas", "bell melody"), "arpa": ("arpa", "harp arpeggios"), "marimba": ("marimba", "marimba melody"),
    "coro": ("coros", "choir pads without lyrics"), "voz": ("voces sampleadas", "chopped vocal chops (no lyrics)"),
    "soul": ("sample soul", "chopped soul sample (no lyrics)"), "scratch": ("scratches", "DJ scratches"),
    "vinil": ("vinilo", "vinyl crackle"), "lluvia": ("sonido de lluvia", "rain ambience"),
    "bongo": ("bongós", "latin bongos and congas"), "conga": ("congas", "latin congas"),
    "tambor": ("tambores", "tribal drums"), "kalimba": ("kalimba", "kalimba melody"), "sitar": ("sitar", "sitar melody"),
}


def custom_beat_prompt(idea: str, bpm: int | None = None, length_min: int = 2) -> dict:
    """Convierte las ideas básicas del usuario («romántico con saxofón») en un prompt detallado para Flow Music."""
    t = " " + _norm(idea) + " "
    genre = next((g for k, g in GENEROS_KW.items() if k in t), None)
    climas, instr = [], []
    for k, v in CLIMAS_KW.items():
        if k in t and v not in climas:
            climas.append(v)
    for k, v in INSTR_KW.items():
        if k in t and v[0] not in [i[0] for i in instr]:
            instr.append(v)
    if not genre:  # el clima sugiere el estilo
        names = [c[0] for c in climas]
        genre = ("R&B" if any(n in ("romántico", "sensual") for n in names) else
                 "Lo-fi" if any(n in ("relajado", "tranquilo", "onírico", "lluvioso") for n in names) else
                 "Trap" if any(n in ("oscuro", "agresivo", "rabioso", "fiestero") for n in names) else
                 "Cinemático" if any(n in ("épico", "bélico", "motivador") for n in names) else "Boom bap")
    (lo, hi), gdesc = _GEN_DESC.get(genre, ((86, 94), "hip hop beat"))
    m = re.search(r"\b(\d{2,3})\s*(?:bpm)?\b", t)
    if not bpm and m and 60 <= int(m.group(1)) <= 180:
        bpm = int(m.group(1))
    bpm = bpm or (lo + hi) // 2
    mood_en = ", ".join(c[1] for c in climas) or "focused, groovy"
    parts = [f"Instrumental hip hop beat for rapping, NO vocals, NO lyrics. {gdesc}. {bpm} BPM, 4/4.",
             f"Mood: {mood_en}."]
    if instr:
        parts.append("Lead instruments: " + ", ".join(i[1] for i in instr) + ".")
    extra = idea.strip()
    if extra:
        parts.append(f"Idea from the artist (in Spanish): \"{extra}\".")
    parts.append(f"Steady groove leaving space for the rapper, loopable 16-bar sections, intro of 4 bars, "
                 f"about {length_min} minutes, clean modern mix.")
    mood_es = climas[0][0] if climas else ""
    name = " ".join(x for x in [genre, mood_es, instr[0][0] if instr else "", f"{bpm} BPM"] if x)
    summary = f"{genre}{' ' + ', '.join(c[0] for c in climas) if climas else ''}"
    if instr:
        summary += " con " + ", ".join(i[0] for i in instr)
    summary += f", {bpm} BPM"
    return {"name": name, "bpm": bpm, "genre": genre, "summary": summary, "prompt": " ".join(parts)}
