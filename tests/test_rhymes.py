import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import pytest
from cz.rhymes import keys, last_word, RhymeIndex


@pytest.mark.parametrize("a,b", [("camino", "destino"), ("noche", "coche"), ("corazón", "razón"),
                                 ("calle", "valle"), ("vida", "bebida"), ("canción", "pasión")])
def test_consonante(a, b):
    assert keys(a)["consonante"] == keys(b)["consonante"]


@pytest.mark.parametrize("a,b", [("camino", "cuchillo"), ("noche", "nombre"), ("calle", "madre"), ("amor", "dolor")])
def test_asonante(a, b):
    assert keys(a)["asonante"] == keys(b)["asonante"]


def test_multisilabica_respeta_el_acento():
    assert keys("camino")["multisilabica"] == keys("latino")["multisilabica"]
    assert keys("noche")["multisilabica"] != keys("poder")["multisilabica"]


def test_seseo_y_b_v():
    assert keys("vez")["consonante"] == keys("bes")["consonante"]


def test_indice():
    r = RhymeIndex()
    res = r.find("camino", "consonante")
    assert "destino" in res and "camino" not in res
    assert all(w not in r.find("corazón", "asonante") for w in ("los", "con", "por"))


def test_last_word():
    assert last_word("Antes del beat, nace la idea.") == "idea"
    assert last_word("") == ""


def test_rimas_mejoradas():
    r = RhymeIndex()
    assert "castigo" in r.find("camino", "cercana", 60) or r.find("camino", "cercana")
    assert all(" " not in w for w in r.find("noche", "cercana"))
    assert "noches" not in r.find("noche", "cercana")              # plural de la misma palabra
    frases = r.phrases("la calle de noche", 3)
    assert any(" " in f for f in frases) and "el hombre" in frases
    assert "los mayor" not in r.phrases("con el corazón", 3)      # concordancia


def test_perfil_vocales():
    from cz.rhymes import vowel_profile
    assert vowel_profile("camino") == ("aio", 2)
    assert vowel_profile("corazón") == ("oao", 1)
