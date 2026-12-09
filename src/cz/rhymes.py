"""Motor de rimas en español.

Tipos de rima (todos se miden desde la vocal tónica hasta el final):
- consonante:   coinciden vocales y consonantes            camino / destino
- asonante:     coinciden solo las vocales                 camino / cuchillo
- multisilabica: asonante que además coincide la vocal de
                la sílaba anterior a la tónica              camino / latino / palito

Se compara por cómo suena en español latinoamericano (b=v, s=z=c(e,i), ll=y, h muda).
"""
import os

STRONG = set("aeoáéó")
ACCENTED = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u"}
VOWELS = set("aeiouáéíóúü")
# palabras gramaticales que no aportan como rima
STOP = set("""a al algo alguien ante aquel aquella así aun aunque cada como con contra cual cuando de del desde
donde dos el ella ellas ello ellos en entre era eran es esa esas ese eso esos esta estas este esto estos fue fueron
ha han hasta hay la las le les lo los me mi mis muy nada nadie ni no nos nosotros o os otra otro para pero poco por
porque pues que quien se sea ser si sin sino sobre son su sus también tan tanto te ti tu tus un una uno unos unas y ya yo
qué cómo cuándo dónde quién él tú sí más mí está están estar estoy soy eres somos fue sido hace hizo""".split())

TYPES = {"consonante": "Consonante", "asonante": "Asonante", "multisilabica": "Multisilábica", "cercana": "Cercana"}
KINDS = dict(TYPES, frase="Frase", calambur="Calambur")  # frase y calambur se arman combinando palabras

# rima cercana: consonantes que "suenan parecido" cuentan como iguales
_NEAR = {"b": "P", "p": "P", "d": "P", "t": "P", "g": "P", "k": "P",
         "m": "N", "n": "N", "ñ": "N", "r": "L", "l": "L",
         "s": "S", "f": "S", "j": "S", "y": "Y", "ch": "Y"}


def _near(sound: str) -> str:
    out, i = [], 0
    while i < len(sound):
        two = sound[i:i + 2]
        if two == "ch":
            out.append("Y"); i += 2; continue
        if two == "rr":
            out.append("L"); i += 2; continue
        out.append(_NEAR.get(sound[i], sound[i]))
        i += 1
    near = "".join(out)
    return near[:-1] if near.endswith("S") and len(near) > 2 else near  # caminos ≈ camino


def _plain(c: str) -> str:
    return ACCENTED.get(c, c)


def _letters(word: str) -> str:
    return "".join(c for c in word.lower() if c.isalpha())


def _nuclei(w: str) -> list[list[int]]:
    """Grupos vocálicos (índices) separados en hiato cuando hay dos vocales fuertes."""
    groups, cur, prev = [], None, None
    for i, c in enumerate(w):
        if c == "h" and cur is not None:
            continue
        silent_u = c == "u" and i > 0 and w[i - 1] in "qg" and i + 1 < len(w) and w[i + 1] in "eiéí"
        is_v = c in VOWELS or (c == "y" and (i + 1 == len(w) or w[i + 1] not in VOWELS) and i > 0)
        if silent_u or not is_v:
            cur, prev = None, None
            continue
        strong = c in STRONG or c in "íú"
        if cur is None or (prev and strong):
            cur = [i]
            groups.append(cur)
        else:
            cur.append(i)
        prev = strong
    return groups


def _main_vowel(w: str, group: list[int], stressed: bool) -> int:
    for i in group:  # tilde manda
        if w[i] in "áéíóú":
            return i
    for i in group:
        if w[i] in "aeo":
            return i
    return group[-1] if stressed else group[0]


def analyze(word: str):
    """Devuelve (índice de la vocal tónica, lista de vocales principales por sílaba, palabra en minúsculas)."""
    w = _letters(word)
    groups = _nuclei(w)
    if not groups:
        return None
    k = next((n for n, g in enumerate(groups) if any(w[i] in "áéíóú" for i in g)), None)
    if k is None:
        last = w[-1]
        k = len(groups) - 2 if (len(groups) >= 2 and (last in VOWELS or last in "ns")) else len(groups) - 1
    mains = [_main_vowel(w, g, n == k) for n, g in enumerate(groups)]
    return k, mains, w


def _sound(s: str) -> str:
    s = "".join(_plain(c) for c in s)
    out, i = [], 0
    while i < len(s):
        c, nxt = s[i], s[i + 1] if i + 1 < len(s) else ""
        if c == "h":
            pass
        elif c == "v":
            out.append("b")
        elif c == "z":
            out.append("s")
        elif c == "c" and nxt == "h":
            out.append("ch"); i += 1
        elif c == "c":
            out.append("s" if nxt in "ei" else "k")
        elif c == "q":
            out.append("k"); i += 1 if nxt == "u" else 0
        elif c == "l" and nxt == "l":
            out.append("y"); i += 1
        elif c == "g" and nxt in "ei":
            out.append("j")
        elif c == "g" and nxt == "u" and i + 2 < len(s) and s[i + 2] in "ei":
            out.append("g"); i += 1
        elif c == "y" and i + 1 == len(s):
            out.append("i")
        elif c == "x":
            out.append("ks")
        else:
            out.append(c)
        i += 1
    return "".join(out)


def keys(word: str) -> dict[str, str] | None:
    a = analyze(word)
    if a is None:
        return None
    k, mains, w = a
    tail = mains[k:]
    ason = "".join(_plain(w[i]) for i in tail)
    # al menos dos sílabas seguidas: si la tónica es la última, suma la anterior
    # (la barra marca dónde cae el acento, para que "noche" no rime con "poder")
    pre = _plain(w[mains[k - 1]]) if k >= 1 else ""
    multi = f"{pre}|{ason}" if len(mains) >= 2 else ""
    cons = _sound(w[mains[k]:])
    return {
        "consonante": cons,
        "asonante": ason,
        "multisilabica": multi,
        "cercana": _near(cons),
    }


def vowel_profile(word: str):
    """(vocales de todas las sílabas, sílabas desde la tónica al final). camino -> ("aio", 2)."""
    a = analyze(word)
    if a is None:
        return None
    k, mains, w = a
    return "".join(_plain(w[i]) for i in mains), len(mains) - k


# palabras cortas que van bien delante de un sustantivo o adjetivo para armar frases
SHORT = ["mi", "tu", "su", "la", "el", "un", "una", "de", "del", "al", "sin", "con", "por", "en", "mis", "tus", "los",
         "las", "esa", "ese", "esta", "este", "toda", "todo", "cada", "otra", "otro", "pura", "puro", "tanta", "tanto"]
# palabras que no son sustantivos ni adjetivos (no sirven después de «mi», «la»…)
NOT_NOUN = STOP | set("""hacia mientras según durante mediante contra entre sobre tras ante bajo desde hasta donde cuando
como cual cuyo quien aunque porque pues entonces también tampoco siempre nunca jamás todavía aún ahora luego después
antes acá allá aquí allí ahí así bien mal muy mucho poco tanto bastante demasiado casi solo sólo apenas quizás quizá
tal vez cerca lejos dentro fuera encima debajo delante detrás adelante atrás arriba abajo hoy ayer mañana tarde
pronto ya sí no nada algo alguien nadie todo toda todos todas cada cualquier ningún ninguna alguno alguna otro otra
mismo misma sino ni pero sea son era fue han había hay es está están estaba tiene tienen tenía hace hacen""".split())


FEM = {"la", "una", "esa", "esta", "toda", "otra", "pura", "tanta"}
MASC = {"el", "un", "ese", "este", "todo", "otro", "puro", "tanto", "del", "al"}
PLURAL = {"mis", "tus", "los", "las"}
SINGULAR = {"mi", "tu", "su"}


def agrees(short: str, w: str) -> bool:
    """Concordancia aproximada de género y número: «la casa», «el hombre», «mis sueños» (no «los mayor»)."""
    fem_end = w.endswith(("a", "ión", "dad", "tud", "umbre"))
    if short in FEM:
        return fem_end and not w.endswith("s")
    if short in MASC:
        return not fem_end and not w.endswith("s")
    if short == "las":
        return w.endswith("as")
    if short in PLURAL:
        return w.endswith("s") and not (short == "los" and w.endswith("as"))
    if short in SINGULAR:
        return not w.endswith("s")
    return True


def looks_spanish(w: str) -> bool:
    """Descarta palabras que claramente no son del español (boom, zoom, freedom…)."""
    if any(x in w for x in ("w", "k", "oo", "ee", "th", "sh", "ph")):
        return False
    return not (w[-1] in "mbpdgtcfv" and len(w) > 3 and not w.endswith(("d", "t")))


class RhymeIndex:
    """Índice de palabras precalculado (assets/rimas_es.tsv: palabra, claves de rima por tipo, perfil de vocales)."""

    def __init__(self, path: str | None = None, thesaurus_path: str | None = None):
        assets = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
        path = path or os.path.join(assets, "rimas_es.tsv")
        self.thesaurus_path = thesaurus_path or os.path.join(assets, "sinonimos_es.tsv")
        self.index = {t: {} for t in TYPES}
        self.rank, self.profile, self.by_profile = {}, {}, {}
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                word, *cols = line.rstrip("\n").split("\t")
                self.rank[word] = i
                for t, key in zip(TYPES, cols):
                    if key:
                        self.index[t].setdefault(key, []).append(word)
                if len(cols) > len(TYPES) and cols[len(TYPES)]:
                    v, st = cols[len(TYPES)].split("|")
                    self.profile[word] = (v, int(st))
                    self.by_profile.setdefault((v, int(st)), []).append(word)
        self._vocab = None

    @property
    def vocab(self) -> set:
        """Palabras "de diccionario" (aparecen en el tesauro): suben en las sugerencias, bajan los nombres propios."""
        if self._vocab is None:
            v = set()
            try:
                with open(self.thesaurus_path, encoding="utf-8") as f:
                    for line in f:
                        w, syns = line.rstrip("\n").split("\t")
                        v.add(w)
                        v.update(x.lower() for x in syns.split("|") if " " not in x)
            except OSError:
                pass
            self._vocab = v
        return self._vocab

    def _sort(self, words, target_syll):
        vocab = self.vocab

        def score(w):
            syl = len(self.profile.get(w, ("",))[0]) or target_syll
            return (w not in vocab, abs(syl - target_syll), self.rank.get(w, 10 ** 6))
        return sorted(words, key=score)

    def find(self, word: str, kind: str = "consonante", limit: int = 40) -> list[str]:
        if kind == "frase":
            return self.phrases(word, limit=limit)
        if kind == "calambur":
            return self.calambur(word, limit=limit)
        ks = keys(word)
        if not ks or not ks.get(kind):
            return []
        base = _letters(word)
        prof = vowel_profile(base)
        target_syll = len(prof[0]) if prof else 2
        cands = []
        for cand in self.index[kind].get(ks[kind], []):
            # fuera la misma palabra, las que solo le agregan algo delante (amor / desamor) y las muletillas
            if cand == base or cand in STOP or len(cand) < 2 or cand.endswith(base) or base.endswith(cand):
                continue
            if cand.rstrip("s") == base.rstrip("s") or not looks_spanish(cand):
                continue
            if kind == "cercana" and (len(cand) < 4 or (cand not in self.vocab and self.rank.get(cand, 10 ** 6) > 8000)):
                continue  # fuera siglas, nombres y palabras de otros idiomas
            if kind == "cercana" and ks["consonante"] == (keys(cand) or {}).get("consonante"):
                continue  # en "cercana" solo las que no son rima perfecta
            cands.append(cand)
        out, seen = [], set()
        for cand in self._sort(cands, target_syll):
            stem = cand[:-1] if cand.endswith("s") else cand
            if stem in seen:  # camino / caminos: basta una
                continue
            seen.add(stem)
            seen.add(cand)
            out.append(cand)
            if len(out) >= limit:
                break
        return out

    _CAL_SHORT = ("a y o la el lo le de en es me te se mi tu su un una al del no ni ya yo va da ve ha he "
                  "las los mis tus sus con sin por que mas pues voy vas son soy hay").split()

    @property
    def sound_index(self) -> dict:
        """sonido -> palabras (frecuentes primero) para armar calambures."""
        if getattr(self, "_sound", None) is None:
            idx = {}
            vocab = self.vocab
            for w in self._CAL_SHORT:
                idx.setdefault(phonetic(w), []).append(w)
            for w, r in sorted(self.rank.items(), key=lambda x: x[1]):
                # solo palabras de diccionario y frecuentes: nada de siglas, nombres ni variantes raras
                if len(w) < 3 or w in self._CAL_SHORT or w in STOP or w not in vocab and (r > 6000 or w[-1] not in "aeiouánsrldzy" or w in _CAL_EN) or not looks_spanish(w):
                    continue
                lst = idx.setdefault(phonetic(w), [])
                if not lst:  # una sola forma por sonido: la más usada
                    lst.append(w)
            self._sound = idx
        return self._sound

    def calambur(self, text: str, limit: int = 30) -> list[str]:
        """Calambures: las mismas letras sonando igual pero cortadas en otras palabras.
        «plátano es» -> «plata no es»; «es conde» -> «esconde». Busca con las últimas 1, 2 y 3 palabras."""
        ws = [w for w in "".join(c if c.isalpha() else " " for c in text.lower()).split()]
        if not ws:
            return []
        idx, vocab, out = self.sound_index, self.vocab, []
        for k in (1, 2, 3):
            if k > len(ws):
                break
            orig = tuple(ws[-k:])
            target = phonetic("".join(orig))
            if len(target) < 4 or len(target) > 18:
                continue
            for parts in _calambur_split(target, idx, orig, max_parts=3 if k < 3 else 4, limit=limit):
                if max(len(p) for p in parts) < 3 or sum(len(a) <= 2 and len(b) <= 2 for a, b in zip(parts, parts[1:])) > 1 or len(parts[-1]) < 2 or set(parts) & set(orig) and len(set(parts) - set(orig)) < 1:
                    continue
                out.append(parts)

        def score(parts):
            weak = sum(1 for p in parts if p not in vocab and p not in self._CAL_SHORT)
            return (weak, len(parts), sum(self.rank.get(p, 10 ** 5) for p in parts))
        seen, final = set(), []
        for parts in sorted(out, key=score):
            s = " ".join(parts)
            # «sin a las» sobra si ya está «a las»
            if s in seen or any(s.endswith(" " + f) for f in final):
                continue
            seen.add(s)
            final.append(s)
        return final[:limit]

    def phrases(self, line: str, syllables: int = 3, limit: int = 30) -> list[str]:
        """Rimas multisilábicas de frase: palabras o pares «palabra corta + palabra» con las mismas vocales
        y el mismo acento que las últimas sílabas de la barra. «la calle de noche» -> «a-e-o-e»…"""
        ws = [w for w in "".join(c if c.isalpha() else " " for c in line.lower()).split()]
        if not ws:
            return []
        seq, stress = "", None
        for w in ws:
            p = vowel_profile(w)
            if p:
                seq += p[0]
                stress = p[1]
        if not seq or stress is None:
            return []
        k = max(2, min(syllables, len(seq)))
        if k < stress:
            k = stress
        pattern = seq[-k:]
        last = ws[-1]
        out = []
        # 1) una sola palabra que ya tenga ese final de vocales y el mismo acento
        singles = [w for (v, st), lst in self.by_profile.items() if st == stress and len(v) >= k and v.endswith(pattern)
                   for w in lst]
        vocab = self.vocab
        for w in self._sort(singles, len(pattern))[:limit // 2]:
            if w != last and w not in STOP and looks_spanish(w):
                out.append(w)
        # 2) palabra corta + palabra: «mi destino», «la madre»…
        for sw in SHORT:
            sp = vowel_profile(sw)
            if not sp:
                continue
            sv = sp[0]
            if not pattern.startswith(sv) or len(sv) >= len(pattern):
                continue
            rest = pattern[len(sv):]
            lst = self.by_profile.get((rest, stress), [])
            ok = [x for x in lst if x != last and x not in NOT_NOUN and x in vocab and len(x) >= 3 and looks_spanish(x)
                  and agrees(sw, x)]
            for w in self._sort(ok, len(rest))[:2]:
                out.append(f"{sw} {w}")
        # orden: primero palabras de diccionario
        seen, final = set(), []
        for x in out:
            if x not in seen:
                seen.add(x)
                final.append(x)
        return final[:limit]


# ---------- calambur ----------
def phonetic(text: str) -> str:
    """Cómo suena (español latinoamericano), sin espacios: «plátano es» -> «platanoes», «haya» = «halla» = «aya»."""
    t = "".join(ACCENTED.get(c, c) for c in text.lower())
    t = "".join(c for c in t if c.isalpha())
    out, i = [], 0
    while i < len(t):
        c, nx = t[i], t[i + 1] if i + 1 < len(t) else ""
        if c == "c" and nx == "h":
            out.append("C"); i += 2; continue
        if c == "h":
            i += 1; continue
        if c == "q" and nx == "u":
            out.append("k"); i += 2; continue
        if c == "g" and nx == "u" and i + 2 < len(t) and t[i + 2] in "ei":
            out.append("g"); i += 2; continue
        if c == "l" and nx == "l":
            out.append("y"); i += 2; continue
        if c == "r" and nx == "r":
            out.append("r"); i += 2; continue
        if c == "c":
            out.append("s" if nx in "ei" else "k")
        elif c == "g" and nx in "ei":
            out.append("j")
        elif c in "zs":
            out.append("s")
        elif c == "v":
            out.append("b")
        elif c == "w":
            out.append("u")
        elif c == "y" and (not nx or nx not in "aeiou"):
            out.append("i")
        else:
            out.append(c)
        i += 1
    return "".join(out)


# palabras frecuentes en subtítulos que no son del español
_CAL_EN = set("hero hell halo ion lab uma quo vih cor hola okay yes are her his him see sea bye die lie tie pie hey".split())


def _calambur_split(target: str, index: dict, original: tuple, max_parts: int = 3, limit: int = 40):
    """Formas de cortar el sonido `target` en palabras reales distintas a las originales."""
    n, res = len(target), []

    def go(pos, parts):
        if len(res) >= limit * 4:
            return
        if pos == n:
            if 2 <= len(parts) or (len(parts) == 1 and len(original) > 1):
                res.append(tuple(parts))
            return
        if len(parts) >= max_parts:
            return
        for end in range(n, pos, -1):
            piece = target[pos:end]
            for w in index.get(piece, ())[:1]:
                if len(piece) == 1 and parts and len(parts[-1]) == 1:
                    continue
                go(end, parts + [w])
    go(0, [])
    out = []
    for parts in res:
        if tuple(phonetic(p) for p in parts) == tuple(phonetic(p) for p in original):
            continue
        out.append(parts)
    return out


def last_word(text: str) -> str:
    ws = [w for w in "".join(c if c.isalpha() else " " for c in text).split()]
    return ws[-1] if ws else ""


STRESS_NAMES = {1: "aguda", 2: "llana", 3: "esdrújula"}


def stress_info(word: str):
    """Dónde cae el acento: (índice de la vocal tónica en la palabra en minúsculas, tipo, palabra).
    tipo: aguda (última sílaba), llana (penúltima), esdrújula (antepenúltima) o sobresdrújula."""
    a = analyze(word)
    if a is None:
        return None
    k, mains, w = a
    from_end = len(mains) - k
    return mains[k], STRESS_NAMES.get(from_end, "sobresdrújula"), w
