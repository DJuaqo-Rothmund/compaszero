"""Marcas dentro de una barra (se guardan como texto simple):

  *énfasis*   _subrayado_   ~tachado~   =resaltado=
  /  pausa corta (respiro)     //  silencio
  ●  bombo (kick) antes de la sílaba     ◆  caja (snare) antes de la sílaba

Las marcas no cuentan como sílabas ni afectan las rimas.
"""
TOGGLES = {"*": "emph", "_": "under", "~": "strike", "=": "hi"}
KICK, SNARE = "●", "◆"


def parse(text: str):
    """Devuelve [(caracter, estilos)] sin los símbolos de marca y el texto limpio."""
    state = set()
    out = []
    for ch in text:
        if ch in TOGGLES:
            state ^= {TOGGLES[ch]}
            continue
        styles = set(state)
        if ch == KICK:
            styles.add("kick")
        elif ch == SNARE:
            styles.add("snare")
        elif ch == "/":
            styles.add("pause")
        out.append((ch, frozenset(styles)))
    return out


def plain(text: str) -> str:
    """Texto sin marcas (para compartir, contar sílabas o buscar rimas)."""
    return "".join(c for c, s in parse(text) if not ({"kick", "snare", "pause"} & s)).replace("  ", " ").strip()


def wrap(text: str, start: int, end: int, marker: str) -> str:
    """Envuelve el tramo [start, end) con el marcador; si no hay tramo, la palabra donde está el cursor."""
    if start == end:
        # expande a la palabra bajo el cursor
        s = start
        while s > 0 and text[s - 1].isalnum():
            s -= 1
        e = end
        while e < len(text) and text[e].isalnum():
            e += 1
        start, end = s, e
        if start == end:
            return text[:start] + marker * 2 + text[end:]
    return text[:start] + marker + text[start:end] + marker + text[end:]


def insert(text: str, pos: int, symbol: str) -> str:
    pos = max(0, min(pos, len(text)))
    return text[:pos] + symbol + text[pos:]
