"""Reto diario, banco de temas y palabras para el freestyle."""
import datetime
import random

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
