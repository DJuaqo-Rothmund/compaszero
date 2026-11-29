import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from cz.syllables import count_line, count_line_sung
from cz.spelling import Speller, Thesaurus


def test_sinalefa():
    assert count_line("nace la idea") == 6
    assert count_line_sung("nace la idea") == 5
    assert count_line_sung("Antes del beat, nace la idea") == 10
    assert count_line_sung("todo el humo") == 4  # to-doel-hu-mo


def test_ortografia():
    sp = Speller(personal={"flow"})
    assert sp.unknown_words("Mi cancion tiene flow") == ["cancion"]
    assert sp.suggest("cancion")[0] == "canción"
    assert "calle" in sp.suggest("calel")


def test_sinonimos():
    assert "senda" in Thesaurus().synonyms("camino")


def test_acento_y_sinalefa():
    from cz.rhymes import stress_info
    from cz.syllables import sinalefas
    assert stress_info("corazón")[1] == "aguda"
    assert stress_info("camino")[1] == "llana"
    assert stress_info("rápido")[1] == "esdrújula"
    i, _, w = stress_info("camino")
    assert w[i] == "i"
    assert sinalefas("nace la idea") == [("nace", False), ("la", True), ("idea", False)]


def test_marcas():
    from cz.markup import parse, plain, wrap, insert
    from cz.syllables import count_line
    t = "Camino *solo* / por la ●calle de ◆noche"
    assert plain(t) == "Camino solo por la calle de noche"
    assert count_line(t) == count_line(plain(t))
    styles = {c: s for c, s in parse(t)}
    assert "emph" in styles["s"] and "kick" in styles["●"] and "pause" in styles["/"]
    assert wrap("hola mundo", 5, 10, "_") == "hola _mundo_"
    assert wrap("hola mundo", 2, 2, "*") == "*hola* mundo"
    assert insert("ab", 1, "/") == "a/b"
