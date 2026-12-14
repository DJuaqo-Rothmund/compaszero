"""CompásZero — cuaderno de rimas para rap. Antes del beat, nace la idea.

Interfaz en Flet (Python + Flutter). La lógica vive en cz/: base de datos, sílabas, rimas,
ortografía, sinónimos, bases y búsqueda de bases libres.
"""
import asyncio
import datetime
import json
import os
import re
import time

import flet as ft
import flet_audio as fa
import flet_audio_recorder as far

from cz import beats, discover, guide, inspiration, markup
from cz.muse import MODES, Muse
from cz.db import SECTIONS, STATUSES, Notebook
from cz.look import ACCENTS, FONTS, REC, TEXTURES, THEMES, Look
from cz.rhymes import KINDS, TYPES, RhymeIndex, last_word, stress_info
from cz.rhymes import keys as rhyme_keys
from cz.spelling import Speller, Thesaurus
from cz.syllables import count_line, count_line_sung, sinalefas, words

try:
    from flet_speech import SpeechToText
except ImportError:  # en el PC sin la extensión
    SpeechToText = None
try:
    from flet_reminder import Reminder
except ImportError:
    Reminder = None

HERE = os.path.dirname(os.path.abspath(__file__))
INTRO_SECONDS = 9.2
RHYME_COLORS = ["#E5194B", "#F5A623", "#4FC3F7", "#9CCC65", "#BA68C8", "#FFD54F", "#4DB6AC", "#F48FB1"]
W = ft.Colors.with_opacity


def fmt_time(sec: float) -> str:
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def mounted(control) -> bool:
    """¿El control ya está en la página? (en Flet 1.x .page lanza error si no)."""
    try:
        return control.page is not None
    except RuntimeError:
        return False


def safe_update(*controls):
    for c in controls:
        if mounted(c):
            c.update()


def bpm_of(path: str, default: int = 90) -> int:
    m = re.search(r"(\d{2,3})\s*bpm", os.path.basename(path or "").lower())
    return int(m.group(1)) if m else default


class FakeSpeech:
    """Simula el dictado en el PC (CZ_FAKE_SPEECH=1) para probar la interfaz."""
    LINES = ["Antes del beat nace la idea", "rimo con el alma sin pedir permiso", "cada barra es un latido"]

    def __init__(self, app):
        self.app, self.on_result, self.on_status, self.on_error = app, None, None, None
        self.task = None

    async def initialize(self):
        return True

    async def listen(self, **kw):
        async def run():
            for line in self.LINES:
                ws = line.split()
                for i in range(1, len(ws) + 1):
                    await asyncio.sleep(.3)
                    self.on_result(type("E", (), {"text": " ".join(ws[:i]), "final": i == len(ws)})())
        self.task = asyncio.create_task(run())

    async def stop(self):
        if self.task:
            self.task.cancel()

    cancel = stop


class App:
    def __init__(self, page: ft.Page):
        self.page = page
        data = os.getenv("CZ_DATA") or os.getenv("FLET_APP_STORAGE_DATA") or os.path.expanduser("~/.compaszero")
        os.makedirs(data, exist_ok=True)
        self.data_dir = data
        self.nb = Notebook(os.path.join(data, "cuaderno.db"))
        self.rhymes = RhymeIndex()
        self.muse = Muse(self.rhymes)
        self.speller = Speller(personal=self.nb.personal_words())
        self.thesaurus = Thesaurus()
        g = self.nb.get_setting
        if not g("jamendo_client_id"):
            try:
                with open(os.path.join(HERE, "assets", "config.json"), encoding="utf-8") as f:
                    cid = json.load(f).get("jamendo_client_id", "")
                if cid:
                    self.nb.set_setting("jamendo_client_id", cid)
            except (OSError, ValueError):
                pass
        self.L = Look(os.getenv("CZ_THEME") or g("theme", "Negro estudio"),
                      os.getenv("CZ_ACCENT") or g("accent", "Rojo REC"),
                      os.getenv("CZ_TEXTURE") or g("texture", "Grano"))
        # estado de navegación
        self.screen, self.tab = "intro", 0
        self.song_id = self.session_id = None
        self.section, self.rhyme_kind, self.query = "Verso", None, ""
        self.lesson = None
        self.fs_beat, self.fs_words = None, False
        self.discover_state = {"style": "Boom bap", "source": "Openverse", "query": "", "publish": False,
                               "results": [], "page": 1, "status": ""}
        # servicios nativos (se guardan referencias para que no se liberen)
        # MIX_WITH_OTHERS: que el dictado de Android no le quite el sonido a la pista
        self.beat_audio = fa.Audio(release_mode=fa.ReleaseMode.LOOP, volume=.9,
                                   context=fa.AudioContext(focus=fa.AudioFocus.MIX_WITH_OTHERS),
                                   on_state_change=self.beat_state)
        self.beat_state_now = None
        self.take_audio = fa.Audio(release_mode=fa.ReleaseMode.STOP)
        # radio de inspiración: suena en cualquier pantalla
        self.radio_audio = fa.Audio(release_mode=fa.ReleaseMode.STOP, volume=.85,
                                    on_state_change=self.radio_state)
        self.radio = {"queue": [], "i": 0, "playing": False, "paused": False}
        self.recorder = far.AudioRecorder()
        self.files = ft.FilePicker()
        self.share = ft.Share()
        if os.getenv("CZ_FAKE_SPEECH") or SpeechToText is None:
            self.speech = FakeSpeech(self)
        else:
            self.speech = SpeechToText()
        self.speech.on_result = self.on_speech_result
        self.speech.on_status = self.on_speech_status
        self.speech.on_error = self.on_speech_error
        self.reminder = Reminder() if Reminder and page.platform == ft.PagePlatform.ANDROID else None
        self.speech_target = None  # "freestyle" o un callback de dictado
        self.beat_playing = None
        self.metronome_task = None
        self.recording_note = False

    # ================= estilo =================
    def apply_page_style(self):
        p, L = self.page, self.L
        p.fonts = FONTS
        p.theme_mode = ft.ThemeMode.LIGHT if L.light else ft.ThemeMode.DARK
        theme = ft.Theme(font_family="Poppins", color_scheme_seed=L.accent, use_material3=True)
        p.theme = p.dark_theme = theme
        p.bgcolor = L.bg
        p.padding = 0

    def txt(self, value, size=14, color=None, font="Poppins", weight=None, **kw):
        return ft.Text(value, size=size, color=color or self.L.text, font_family=font, weight=weight, **kw)

    def marker(self, value, size=18, color=None):
        """Títulos con letra de plumón (estilo grafiti)."""
        return ft.Text(value, size=size, color=color or self.L.accent, font_family="Marker")

    def card(self, content, on_click=None, padding=16, stripe=False, bg=None, margin=None):
        L = self.L
        inner = content
        if stripe:
            inner = ft.Row([ft.Container(width=4, height=40, bgcolor=L.accent, border_radius=4), ft.Container(content, expand=True)],
                           spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        return ft.Container(
            inner, padding=padding, margin=margin, on_click=on_click, ink=on_click is not None,
            bgcolor=bg or W(.94, L.surface), border_radius=22, border=ft.Border.all(1, W(.7, L.line)),
            shadow=ft.BoxShadow(blur_radius=22, spread_radius=-6, color=W(.10 if L.light else .55, "#000000"),
                                offset=ft.Offset(0, 8)))

    def button(self, text, on_click, primary=True, expand=False, icon=None, height=48):
        L = self.L
        row = [self.txt(text, 15, L.on_accent if primary else L.text, "PoppinsSemi")]
        if icon:
            row.insert(0, ft.Image(src=L.icon_on_accent(icon) if primary else L.icon(icon), width=22, height=22))
        return ft.Container(
            ft.Row(row, alignment=ft.MainAxisAlignment.CENTER, spacing=8), height=height, expand=expand,
            padding=ft.Padding.symmetric(horizontal=20), on_click=on_click, ink=True, border_radius=height / 2,
            bgcolor=L.accent if primary else W(.9, L.surface2),
            border=None if primary else ft.Border.all(1, L.line),
            shadow=ft.BoxShadow(blur_radius=18, spread_radius=-4, color=W(.45, L.accent), offset=ft.Offset(0, 6)) if primary else None)

    def chip(self, label, selected, on_click, small=False, icon=None):
        L = self.L
        t = self.txt(label, 12 if small else 13, L.on_accent if selected else L.text,
                     "PoppinsSemi" if selected else "PoppinsMedium")
        if icon:
            src = L.icon_on_accent(icon) if selected else L.icon(icon)
            t = ft.Row([ft.Image(src=src, width=20, height=20), t], spacing=6, tight=True)
        return ft.Container(
            t,
            padding=ft.Padding.symmetric(horizontal=14, vertical=7), border_radius=20, on_click=on_click, ink=True,
            bgcolor=L.accent if selected else W(.85, L.surface), border=ft.Border.all(1, L.accent if selected else L.line),
            animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT))

    def icon_btn(self, name, on_click, size=26, active=True, tooltip=None):
        return ft.Container(ft.Image(src=self.L.icon(name, active), width=size, height=size), padding=10, border_radius=40,
                            on_click=on_click, ink=True, tooltip=tooltip)

    def round_btn(self, name, on_click, size=56):
        L = self.L
        return ft.Container(ft.Image(src=L.icon_on_accent(name), width=size * .5, height=size * .5), width=size, height=size,
                            border_radius=size, bgcolor=L.accent, alignment=ft.Alignment.CENTER, on_click=on_click, ink=True,
                            shadow=ft.BoxShadow(blur_radius=20, spread_radius=-2, color=W(.5, L.accent), offset=ft.Offset(0, 6)))

    def header(self, title=None, back=None, actions=None):
        L = self.L
        left = [self.icon_btn("back", back)] if back else []
        if title:
            center = ft.Container(self.txt(title, 20, weight=None, font="PoppinsSemi", max_lines=1,
                                           overflow=ft.TextOverflow.ELLIPSIS), expand=True)
        else:
            center = ft.Container(ft.Image(src=L.wordmark(), height=54), expand=True, alignment=ft.Alignment.CENTER)
        return ft.Container(ft.Row(left + [center] + (actions or []), vertical_alignment=ft.CrossAxisAlignment.CENTER),
                            padding=ft.Padding.only(left=6, right=6, top=4, bottom=2))

    def snack(self, msg, action=None, on_action=None):
        self.page.show_dialog(ft.SnackBar(self.txt(msg, 14, "#FFFFFF"), bgcolor="#1E1E1E",
                                          duration=4000 if action else 2500,
                                          action=ft.SnackBarAction(label=action, on_click=on_action) if action else None))

    # ================= render =================
    def background(self):
        L = self.L
        layers = [ft.Container(expand=True, bgcolor=L.bg)]
        tex = L.texture_src()
        if tex:
            layers.append(ft.Container(expand=True, image=ft.DecorationImage(
                src=tex, repeat=ft.ImageRepeat.REPEAT, opacity=.55 if L.light else .35, scale=1,
                color_filter=ft.ColorFilter(color="#000000" if L.light else "#FFFFFF", blend_mode=ft.BlendMode.SRC_IN))))
        # brillo cálido del color de acento arriba
        layers.append(ft.Container(expand=True, gradient=ft.RadialGradient(
            center=ft.Alignment(-0.9, -1.05), radius=1.25,
            colors=[W(.20 if not L.light else .14, L.accent), W(0, L.accent)])))
        if L.texture == "Cuaderno":
            layers.append(ft.Container(left=30, top=0, bottom=0, width=1.5, bgcolor=W(.35, L.accent)))
        return layers

    def render(self):
        p = self.page
        self.apply_page_style()
        p.controls.clear()
        p.floating_action_button = None
        if self.screen == "intro":
            body = self.intro_view()
        else:
            body = getattr(self, f"{self.screen}_view")()
        layers = self.background()
        if self.screen != "intro":
            body = ft.Column([self.radio_bar(), ft.Container(body, expand=True)], spacing=0, expand=True)
            layers.append(ft.SafeArea(body, expand=True))
            if self.screen not in ("live", "freestyle", "prompter", "fill"):
                layers.append(self.radio_button())
        else:
            layers.append(ft.SafeArea(body, expand=True))
        p.controls.append(ft.Stack(layers, expand=True))
        p.update()

    def go(self, screen, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        if self.screen == "song" and screen != "song" and self.song_id:
            self.nb.snapshot(self.song_id)
        if screen != "song":
            self.page.run_task(self.stop_beat)
        self.screen = screen
        self.render()

    # ================= intro =================
    def intro_view(self):
        async def finish():
            await asyncio.sleep(INTRO_SECONDS)
            if self.screen == "intro":
                self.go("home")
        self.page.run_task(finish)
        return ft.Container(ft.Image(src="intro.webp", fit=ft.BoxFit.CONTAIN, width=340), expand=True,
                            alignment=ft.Alignment.CENTER, bgcolor="#000000", on_click=lambda e: self.go("home"))

    # ================= inicio =================
    def home_view(self):
        L = self.L
        settings = self.icon_btn("gear", lambda e: self.open_settings())
        top = self.header(actions=[settings])
        top.content.controls.insert(0, self.icon_btn("ideas_cuaderno", lambda e: self.go("guide"), tooltip="Aprende"))
        body = [self.songs_tab, self.ideas_tab, self.freestyle_tab][self.tab]()
        return ft.Column([top, ft.Container(body, expand=True), self.nav_bar()], spacing=0, expand=True)

    def nav_bar(self):
        L = self.L
        items = []
        for i, (name, ic) in enumerate([("Canciones", "canciones"), ("Ideas", "ideas"), ("Freestyle", "freestyle")]):
            active = i == self.tab
            items.append(ft.Container(
                ft.Column([
                    ft.Container(ft.Image(src=L.icon(ic, active), width=30, height=30), padding=ft.Padding.symmetric(vertical=6, horizontal=18),
                                 border_radius=20, bgcolor=W(.16, L.accent) if active else None,
                                 animate=ft.Animation(220, ft.AnimationCurve.EASE_OUT)),
                    self.txt(name, 11, L.text if active else L.muted, "PoppinsSemi" if active else "Poppins")],
                    spacing=2, horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True),
                expand=True, on_click=lambda e, i=i: self.go("home", tab=i), padding=ft.Padding.symmetric(vertical=6)))
        return ft.Container(ft.Row(items, spacing=0), margin=ft.Margin.only(left=14, right=14, bottom=10, top=4),
                            border_radius=28, bgcolor=W(.96, L.surface), border=ft.Border.all(1, L.line),
                            shadow=ft.BoxShadow(blur_radius=26, spread_radius=-6, color=W(.12 if L.light else .6, "#000000"),
                                                offset=ft.Offset(0, 10)))

    def songs_tab(self):
        L = self.L
        search = ft.TextField(value=self.query, hint_text="Buscar en títulos, letras y #etiquetas", border_radius=18,
                              filled=True, fill_color=W(.9, L.surface), border_color=L.line, focused_border_color=L.accent,
                              text_style=ft.TextStyle(font_family="Poppins", size=14, color=L.text),
                              hint_style=ft.TextStyle(color=L.muted, size=14), content_padding=ft.Padding.symmetric(vertical=14, horizontal=16),
                              prefix=ft.Image(src=L.icon("buscar"), width=20, height=20),
                              on_change=lambda e: self.search_changed(e.control.value))
        self.songs_list = ft.Column(spacing=12)
        self.fill_songs()
        fab = ft.Container(self.round_btn("plus", lambda e: self.new_song(), 62), right=20, bottom=14)
        return ft.Stack([ft.ListView([ft.Container(search, padding=ft.Padding.only(left=16, top=6, right=16, bottom=4)),
                                      ft.Container(self.songs_list, padding=ft.Padding.only(left=16, top=8, right=16, bottom=90))], expand=True), fab],
                        expand=True)

    def search_changed(self, value):
        self.query = value
        self.fill_songs()
        self.songs_list.update()

    def fill_songs(self):
        L = self.L
        songs = self.nb.search(self.query) if self.query.strip() else self.nb.songs()
        items = [] if self.query.strip() else [self.challenge_card()]
        for s in songs:
            status = ft.Container(self.txt(s.status, 11, L.accent, "PoppinsSemi"), border_radius=10,
                                  padding=ft.Padding.symmetric(vertical=3, horizontal=10), bgcolor=W(.14, L.accent))
            meta = f"{s.bars} barras" + (f"  ·  {s.tags}" if s.tags else "")
            items.append(self.card(ft.Column([
                ft.Row([self.txt(s.title, 17, font="PoppinsSemi", expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS), status]),
                self.txt(meta, 12, L.muted)], spacing=4), on_click=lambda e, sid=s.id: self.go("song", song_id=sid), stripe=True))
        if self.query.strip() and not songs:
            items.append(ft.Container(self.txt("Nada encontrado.", 14, L.muted), padding=30, alignment=ft.Alignment.CENTER))
        if not self.query.strip() and not songs:
            items.append(ft.Container(self.txt("Tu primera canción empieza aquí.\nToca + para crearla.", 14, L.muted,
                                               text_align=ft.TextAlign.CENTER), padding=30, alignment=ft.Alignment.CENTER))
        self.songs_list.controls = items

    def challenge_card(self):
        L = self.L
        if not hasattr(self, "_challenge"):
            self._challenge = inspiration.daily()
        theme, word = self._challenge
        streak = self.nb.streak()

        def other(e):
            self._challenge = (inspiration.random_theme(), inspiration.random_word(word))
            self.fill_songs()
            self.songs_list.update()

        def start(e):
            sid = self.nb.create_song(self._challenge[0])
            self.nb.set_song(sid, tags=f"#reto #{self._challenge[1]}")
            self.go("song", song_id=sid)
        return ft.Container(ft.Column([
            ft.Row([self.marker("Reto del día", 17, L.on_accent),
                    ft.Container(self.txt(f"racha {streak} {'día' if streak == 1 else 'días'}", 11, L.on_accent, "PoppinsSemi"),
                                 bgcolor=W(.2, "#000000"), border_radius=10, padding=ft.Padding.symmetric(vertical=3, horizontal=10))],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            self.txt(theme, 19, L.on_accent, "PoppinsBold"),
            ft.Row([self.txt("Usa la palabra:", 13, W(.8, L.on_accent)), self.txt(word, 14, L.on_accent, "PoppinsBold")], spacing=6),
            ft.Row([ft.Container(self.txt("Escribir", 14, L.accent, "PoppinsSemi"), bgcolor=L.on_accent, border_radius=20,
                                 padding=ft.Padding.symmetric(vertical=9, horizontal=20), on_click=start, ink=True),
                    ft.Container(self.txt("Otro tema", 14, L.on_accent, "PoppinsMedium"), border_radius=20,
                                 padding=ft.Padding.symmetric(vertical=9, horizontal=16), on_click=other, ink=True,
                                 border=ft.Border.all(1, W(.5, L.on_accent)))], spacing=10),
            ft.Container(ft.Row([ft.Icon(ft.Icons.GRAPHIC_EQ, color=L.on_accent, size=20),
                                 ft.Column([self.txt("Completa sobre la pista", 14, L.on_accent, "PoppinsSemi"),
                                            self.txt("Te damos 2 líneas y 3 palabras; tú sigues rapeando",
                                                     11, W(.8, L.on_accent))], spacing=0, expand=True),
                                 self.txt("›", 22, L.on_accent)], spacing=10),
                         bgcolor=W(.16, "#000000"), border_radius=16, padding=ft.Padding.symmetric(vertical=8, horizontal=12),
                         on_click=lambda e: self.go("fill"), ink=True, margin=ft.Margin.only(top=4))], spacing=6),
            padding=18, border_radius=24,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=[L.accent, W(.75, L.accent)]),
            shadow=ft.BoxShadow(blur_radius=26, spread_radius=-6, color=W(.5, L.accent), offset=ft.Offset(0, 10)))

    def new_song(self):
        f = self.field("Título", autofocus=True)

        def create(e=None):
            self.page.pop_dialog()
            self.go("song", song_id=self.nb.create_song(f.value or ""))
        f.on_submit = create
        self.dialog("Nueva canción", f, [("Cancelar", None), ("Crear", create)])

    # ---------- ideas ----------
    def ideas_tab(self):
        L = self.L
        ideas, notes = self.nb.ideas(), self.nb.voice_notes()
        mode = getattr(self, "ideas_mode", "armada")
        armadas = [b for b in ideas if self.nb.idea_kind(b) == "armada"]
        sueltas = [b for b in ideas if self.nb.idea_kind(b) == "suelta"]

        def set_mode(m):
            self.ideas_mode = m
            self.render()

        def tab_icon(icon, m, tip):
            sel = mode == m
            return ft.Container(ft.Image(src=L.icon_on_accent(icon) if sel else L.icon(icon), width=30, height=30),
                                width=64, height=46, border_radius=23, alignment=ft.Alignment.CENTER, tooltip=tip,
                                bgcolor=L.accent if sel else W(.85, L.surface), border=ft.Border.all(1, L.accent if sel else L.line),
                                on_click=lambda e: set_mode(m), ink=True, animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT))
        tabs = ft.Container(ft.Row([tab_icon("versos", "armada", "Barras y versos"), tab_icon("aire", "suelta", "Al aire")],
                                   spacing=8, alignment=ft.MainAxisAlignment.CENTER),
                            padding=ft.Padding.only(top=6, bottom=2))
        if mode == "suelta":
            body = self.ideas_cloud(sueltas)
            hint = "Una frase, una rima, una palabra…"
        else:
            rec_label = "Detener nota de voz" if self.recording_note else "Grabar nota de voz"
            items = [self.button(rec_label, lambda e: self.page.run_task(self.toggle_voice_note), icon="voz")]
            if notes:
                items.append(self.marker("Notas de voz", 16))
                items += [self.take_card(t) for t in notes]
            if armadas:
                items.append(self.marker("Barras y versos", 16))
                items += [self.bar_row(b, lambda b: self.idea_sheet(b)) for b in armadas]
            if not armadas and not notes:
                items.append(ft.Container(self.txt("Aquí van tus barras y versos armados.\nLas frases cortas vuelan a «Al aire».",
                                                   14, L.muted, text_align=ft.TextAlign.CENTER), padding=30,
                                          alignment=ft.Alignment.CENTER))
            body = ft.ListView(items, spacing=10, padding=ft.Padding.only(left=16, top=6, right=16, bottom=10), expand=True)
            hint = "Escribe una barra o un verso…"

        def save(t):
            bid = self.nb.add_bar(t)
            if bid:
                self.nb.set_idea_kind(bid, mode)
            self.render()
        comp = self.composer(hint, save, context=lambda: ideas[0].text if ideas else "")
        return ft.Column([tabs, body, comp], spacing=0, expand=True)

    def ideas_cloud(self, ideas):
        """Ideas sueltas flotando desordenadas, como escritas en el aire."""
        import random as _r
        L = self.L
        if not ideas:
            return ft.Container(self.txt("Suelta aquí frases cortas, rimas o palabras.\nVan a quedar flotando.", 14, L.muted,
                                         text_align=ft.TextAlign.CENTER), expand=True, alignment=ft.Alignment.CENTER)
        width = max(320, min(self.page.width or 400, 700)) - 24
        fonts = ["Hand", "Hand", "Marker"]
        colors = [L.text, L.text, L.accent] + RHYME_COLORS[1:5]
        items, self.cloud_items = [], []
        used = self.used_ideas()
        y = 14
        for i, b in enumerate(ideas):
            rng = _r.Random(b.id * 7919)
            font = fonts[rng.randrange(len(fonts))]
            size = rng.choice([16, 18, 20, 22, 26]) if font == "Hand" else rng.choice([15, 17, 19])
            text = markup.plain(b.text)
            w = min(width * .8, 30 + len(text) * size * .5)
            left = rng.uniform(6, max(8, width - w - 6))
            t = ft.Container(
                ft.Text(text, size=size, font_family=font, color=colors[rng.randrange(len(colors))],
                        text_align=ft.TextAlign.CENTER, opacity=rng.uniform(.75, 1)),
                width=w, left=left, top=y + rng.uniform(-8, 10), rotate=rng.uniform(-.14, .14),
                on_click=lambda e, b=b: self.cloud_tap(b), padding=6, border_radius=12,
                shadow=ft.BoxShadow(blur_radius=18, spread_radius=-4, color=W(.45, L.accent)) if b.id in used else None,
                bgcolor=W(.08, L.accent) if b.id in used else None,
                offset=ft.Offset(0, 0), animate_offset=ft.Animation(rng.randint(2200, 3600), ft.AnimationCurve.EASE_IN_OUT))
            t.data = rng.random() * 6.28
            items.append(t)
            self.cloud_items.append(t)
            lines = max(1, int(len(text) * size * .5 / max(w, 1)) + 1)
            y += lines * size * 1.5 + rng.uniform(12, 34)
        stack = ft.Stack(items, height=y + 40, width=width)
        self.page.run_task(self.cloud_float)
        return ft.ListView([stack], padding=ft.Padding.symmetric(horizontal=12), expand=True)

    # ---------- semilla: crear a partir de una idea suelta ----------
    def used_ideas(self) -> set:
        try:
            return set(json.loads(self.nb.get_setting("used_ideas", "[]")))
        except Exception:
            return set()

    def mark_used(self, *ids):
        u = self.used_ideas() | set(ids)
        self.nb.set_setting("used_ideas", json.dumps(sorted(u)))

    def cloud_tap(self, bar):
        first = getattr(self, "join_from", None)
        if first and first.id != bar.id:
            self.join_from = None
            bid = self.nb.add_bar(f"{markup.plain(first.text)}\n{markup.plain(bar.text)}")
            self.nb.set_idea_kind(bid, "armada")
            self.mark_used(first.id, bar.id)
            self.snack("Ideas juntadas: quedaron en «Barras y versos»")
            return self.render()
        self.join_from = None
        self.seed_sheet(bar)

    def seed_sheet(self, bar):
        L = self.L
        text = markup.plain(bar.text).strip()
        nxt = self.field("Tu siguiente barra", hint="Toca una rima para empezar")
        rhymes_row = ft.Row(spacing=6, wrap=True, run_spacing=6)
        kind = {"k": "consonante"}
        musa_box = ft.Column(spacing=6, visible=False)
        musa_status = self.txt("", 12, L.muted, visible=False)

        def save_verse(line):
            bid = self.nb.add_bar(f"{text}\n{line.strip()}")
            self.nb.set_idea_kind(bid, "armada")
            self.mark_used(bar.id)
            self.snack("Guardado en «Barras y versos»")

        def draw_rhymes():
            if kind["k"] == "frase":
                ws = self.rhymes.phrases(text, 3, 24)
            elif kind["k"] == "calambur":
                ws = self.rhymes.calambur(text, 20)
            else:
                lw = last_word(text)
                ws = self.rhymes.find(lw, kind["k"], 30) if lw else []
            rhymes_row.controls = [self.chip(k2, kind["k"] == k, lambda e, k=k: (kind.update(k=k), draw_rhymes(),
                                                                                 safe_update(rhymes_row)), True)
                                   for k, k2 in [("consonante", "Consonante"), ("asonante", "Asonante"),
                                                 ("multisilabica", "Multisilábica"), ("frase", "Frase"),
                                                 ("calambur", "Calambur")]] + \
                                  [self.rhyme_word(w, lambda e, w=w: add_rhyme(w)) for w in ws] + \
                                  ([] if ws else [self.txt("Sin rimas para esta frase", 12, L.muted)])

        def add_rhyme(w):
            nxt.value = ((nxt.value or "").rstrip() + " … " + w).strip(" …") if nxt.value else f"… {w}"
            safe_update(nxt)

        def save_next(e):
            if (nxt.value or "").strip():
                save_verse(nxt.value)
                self.page.pop_dialog()
                self.render()

        def new_song(e):
            self.page.pop_dialog()
            sid = self.nb.create_song(text[:40].rstrip(" ,.") or "Nueva canción")
            self.nb.add_bar(text, sid, "Verso")
            self.mark_used(bar.id)
            self.go("song", song_id=sid, section="Verso")

        def musa(e):
            key = self.nb.get_setting("gemini_api_key")
            if not key:
                musa_status.value, musa_status.visible = "Falta tu clave de Gemini en Ajustes.", True
                return safe_update(musa_status)
            musa_status.value, musa_status.visible = "Musa está escribiendo…", True
            safe_update(musa_status)
            self.nb.count_request("Gemini")
            prompt = self.muse.prompt("seguir", [text], "", "", 4,
                                      "Esta frase es una idea suelta: desarróllala en barras que la continúen.")

            def progress(kind, value):
                if kind == "texto":
                    musa_status.value = value
                    safe_update(musa_status)

            def done(lines, model, err):
                musa_status.value = err or "Toca + para guardar una barra junto a tu frase."
                if lines:
                    musa_box.visible = True
                    musa_box.controls = [ft.Row([ft.Container(self.rich_text(l, 17), expand=True),
                                                 ft.IconButton(ft.Icons.ADD, icon_color=L.accent,
                                                               on_click=lambda e, l=l: save_verse(l))]) for l in lines[:6]]
                safe_update(musa_status, musa_box)
            self.muse.generate_async(key, prompt, "flash", done, progress)

        def rap(e):
            import random as _r
            self.page.pop_dialog()
            self.fill_ch = {"lines": [text, "y ahora sigue tú…"], "words": _r.sample(inspiration.PALABRAS, 3),
                            "seed": bar.id}
            self.fill_texts = []
            self.mark_used(bar.id)
            self.go("fill")

        def join(e):
            self.join_from = bar
            self.page.pop_dialog()
            self.snack("Ahora toca otra idea flotante para juntarlas")

        def edit(e):
            self.page.pop_dialog()
            self.idea_sheet(bar)

        def action(icon, label, cb, color=None):
            return ft.Container(ft.Row([ft.Icon(icon, color=color or L.accent, size=20), self.txt(label, 14, L.text, "PoppinsMedium")],
                                       spacing=12), on_click=cb, ink=True, border_radius=14,
                                padding=ft.Padding.symmetric(vertical=10, horizontal=8))
        draw_rhymes()
        self.sheet(ft.Column([
            ft.Row([ft.Image(src=L.icon("aire"), width=24, height=24), self.txt("Semilla", 13, L.muted)], spacing=8),
            ft.Text(text, size=26, font_family="Hand", color=L.text),
            action(ft.Icons.LIBRARY_MUSIC, "Escribir una canción con esto", new_song),
            action(ft.Icons.AUTO_AWESOME, "Que Musa la desarrolle", musa, "#FF9BE3"),
            musa_status, musa_box,
            action(ft.Icons.GRAPHIC_EQ, "Rapearla sobre la pista", rap),
            action(ft.Icons.CALL_MERGE, "Juntar con otra idea", join),
            action(ft.Icons.EDIT, "Editar, borrar o mover", edit, L.muted),
            self.marker("Rimas para esta frase", 16), rhymes_row,
            nxt, ft.Row([self.button("Guardar como verso", save_next, expand=True, height=44)])],
            spacing=8, tight=True))

    async def cloud_float(self):
        import math
        k = 0
        items = list(getattr(self, "cloud_items", []))
        await asyncio.sleep(.2)
        while items and mounted(items[0]) and items is not None and items[0] in getattr(self, "cloud_items", []):
            k += 1
            for t in items:
                ph = t.data + k * 1.1
                t.offset = ft.Offset(math.sin(ph) * .05, math.cos(ph * .8) * .35)
            safe_update(*items)
            await asyncio.sleep(2.4)

    # ---------- freestyle (lista) ----------
    def freestyle_tab(self):
        L = self.L
        items = [ft.Container(ft.Column([
            ft.Image(src=L.icon("freestyle"), width=54, height=54),
            self.txt("Elige una base, rapea y la app transcribe lo que dices.", 14, L.muted, text_align=ft.TextAlign.CENTER),
            self.button("Empezar freestyle", lambda e: self.go("freestyle"), icon="freestyle")],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12), padding=ft.Padding.symmetric(vertical=16, horizontal=10))]
        sessions = self.nb.sessions()
        if sessions:
            items.append(self.marker("Sesiones", 16))
        for x in sessions:
            when = time.strftime("%d/%m %H:%M", time.localtime(x.created_at))
            items.append(self.card(ft.Column([self.txt(x.beat, 16, font="PoppinsSemi"),
                                              self.txt(f"{when}  ·  {x.lines} líneas  ·  {fmt_time(x.duration)}", 12, L.muted)],
                                             spacing=3), on_click=lambda e, sid=x.id: self.go("review", session_id=sid), stripe=True))
        return ft.ListView(items, spacing=12, padding=ft.Padding.only(left=16, top=6, right=16, bottom=16), expand=True)

    # ================= piezas de escritura =================
    def field(self, label, value="", multiline=False, mono=False, autofocus=False, hint=None):
        L = self.L
        return ft.TextField(
            value=value, label=label, hint_text=hint, multiline=multiline, min_lines=3 if multiline else 1,
            max_lines=6 if multiline else 1, autofocus=autofocus, border_radius=16, filled=True,
            fill_color=W(.9, L.surface2), border_color=L.line, focused_border_color=L.accent,
            cursor_color=L.accent, label_style=ft.TextStyle(color=L.muted),
            text_style=ft.TextStyle(font_family="Hand" if mono else "Poppins", size=18 if mono else 15, color=L.text),
            capitalization=ft.TextCapitalization.SENTENCES, autocorrect=True, enable_suggestions=True)

    def dialog(self, title, content, actions):
        L = self.L
        acts = []
        for label, cb in actions:
            danger = label.startswith("Borrar")
            acts.append(ft.TextButton(content=self.txt(label, 14, REC if danger else L.accent, "PoppinsSemi"),
                                      on_click=(lambda e, cb=cb: (self.page.pop_dialog(), cb and cb())) if cb != "keep"
                                      else None))
        dlg = ft.AlertDialog(title=self.txt(title, 19, font="PoppinsSemi"), content=content, actions=acts,
                             bgcolor=L.surface, shape=ft.RoundedRectangleBorder(radius=24))
        self.page.show_dialog(dlg)

    def sheet(self, content):
        L = self.L
        bs = ft.BottomSheet(ft.Container(content, padding=ft.Padding.only(left=20, top=8, right=20, bottom=24)), bgcolor=L.surface,
                            show_drag_handle=True, scrollable=True, dismissible=True)
        self.page.show_dialog(bs)
        return bs

    def ending_index(self, word):
        """Índice donde empieza la terminación que rima (vocal tónica)."""
        info = stress_info(word)
        return info[0] if info else 0

    def rich_text(self, text, size=20):
        return ft.Text(spans=self.rich(text, self.L.accent), font_family="Hand", size=size, color=self.L.text)

    def rich(self, text, color=None, base_color=None):
        """Barra con marcas (énfasis, subrayado, tachado, resaltado, pausas, bombo, caja),
        la terminación que rima destacada y las palabras dudosas subrayadas."""
        L = self.L
        chars = markup.parse(text)
        plain = "".join(c for c, _ in chars)
        extra = [set() for _ in chars]
        # palabras: rima de la última y ortografía
        words_ = [(m.start(), m.end()) for m in re.finditer(r"[^\W\d_]+", plain)]
        if words_ and color:
            ws, we = words_[-1]
            k = self.ending_index(plain[ws:we])
            for i in range(ws + k, we):
                extra[i].add("rhyme")
        for ws, we in words_:
            if not self.speller.known(plain[ws:we]):
                for i in range(ws, we):
                    extra[i].add("typo")
        spans, run, cur = [], "", None
        for (ch, st), ex in zip(chars, extra):
            key = frozenset(st | ex)
            if key != cur and run:
                spans.append(self._span(run, cur, color, base_color))
                run = ""
            cur = key
            run += ch
        if run:
            spans.append(self._span(run, cur, color, base_color))
        return spans

    def _span(self, text, styles, rhyme_color, base_color):
        L = self.L
        st = styles or set()
        kw = {}
        deco = []
        if "kick" in st:
            return ft.TextSpan(text, ft.TextStyle(color=REC, font_family="Mono", size=17))
        if "snare" in st:
            return ft.TextSpan(text, ft.TextStyle(color="#F5A623", font_family="Mono", size=17))
        if "pause" in st:
            return ft.TextSpan(text, ft.TextStyle(color=L.muted, weight=ft.FontWeight.BOLD))
        if "emph" in st:
            kw.update(color=L.accent, weight=ft.FontWeight.BOLD)
        if "rhyme" in st and rhyme_color:
            kw.update(color=rhyme_color, weight=ft.FontWeight.BOLD)
        if "under" in st:
            deco.append(ft.TextDecoration.UNDERLINE)
        if "strike" in st:
            deco.append(ft.TextDecoration.LINE_THROUGH)
            kw.setdefault("color", L.muted)
        if "typo" in st and "under" not in st:
            deco.append(ft.TextDecoration.UNDERLINE)
            kw.update(decoration_color="#FF8A80", decoration_style=ft.TextDecorationStyle.DOTTED)
        if "hi" in st:
            kw["bgcolor"] = W(.35, L.accent)
        if deco:
            kw["decoration"] = deco[0] if len(deco) == 1 else ft.TextDecoration.UNDERLINE
            if len(deco) > 1:  # subrayado + tachado: se privilegia el tachado
                kw["decoration"] = ft.TextDecoration.LINE_THROUGH
        if base_color and "color" not in kw:
            kw["color"] = base_color
        return ft.TextSpan(text, ft.TextStyle(**kw) if kw else None)

    def rhyme_word(self, w, on_click=None, size=15):
        """Palabra sugerida con su terminación (desde la vocal tónica) destacada."""
        L = self.L
        head, _, last = w.rpartition(" ")
        k = self.ending_index(last)
        pre = (head + " " if head else "") + last[:k]
        t = ft.Text(spans=[ft.TextSpan(pre, ft.TextStyle(color=L.muted)),
                           ft.TextSpan(last[k:], ft.TextStyle(color=L.accent, weight=ft.FontWeight.BOLD))],
                    font_family="Hand", size=size)
        return ft.Container(t, padding=ft.Padding.symmetric(vertical=4, horizontal=12), border_radius=12,
                            bgcolor=W(.9, L.surface2), on_click=on_click, ink=on_click is not None)

    def mark_toolbar(self, field):
        """Botones para marcar el texto: actúan sobre lo seleccionado o la palabra bajo el cursor."""
        L = self.L
        sel = {"a": None, "b": None}

        def track(e):
            try:
                sel["a"], sel["b"] = sorted((e.selection.base_offset, e.selection.extent_offset))
            except Exception:
                pass
        field.on_selection_change = track

        def apply(kind, val):
            t = field.value or ""
            a = sel["a"] if sel["a"] is not None else len(t)
            b = sel["b"] if sel["b"] is not None else len(t)
            field.value = markup.wrap(t, a, b, val) if kind == "wrap" else markup.insert(t, a, val)
            sel["a"] = sel["b"] = None
            field.update()
            if field.on_change:
                field.on_change(None)

        def btn(label, kind, val, tip, style=None):
            return ft.Container(ft.Text(spans=[ft.TextSpan(label, style)], size=15, color=L.text, font_family="PoppinsSemi"),
                                padding=ft.Padding.symmetric(vertical=4, horizontal=10), border_radius=10,
                                bgcolor=W(.9, L.surface2), border=ft.Border.all(1, L.line), ink=True, tooltip=tip,
                                on_click=lambda e: apply(kind, val))
        return ft.Row([
            btn("B", "wrap", "*", "Énfasis", ft.TextStyle(weight=ft.FontWeight.BOLD, color=L.accent)),
            btn("S", "wrap", "_", "Subrayar", ft.TextStyle(decoration=ft.TextDecoration.UNDERLINE)),
            btn("T", "wrap", "~", "Tachar", ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH)),
            btn("R", "wrap", "=", "Resaltar", ft.TextStyle(bgcolor=W(.35, L.accent))),
            btn("/", "insert", " / ", "Pausa"),
            btn("//", "insert", " // ", "Silencio"),
            btn("●", "insert", markup.KICK, "Bombo", ft.TextStyle(color=REC, font_family="Mono")),
            btn("◆", "insert", markup.SNARE, "Caja", ft.TextStyle(color="#F5A623", font_family="Mono")),
        ], spacing=6, scroll=ft.ScrollMode.AUTO)

    def bar_row(self, bar, on_pick, color=None):
        L = self.L
        n = count_line_sung(bar.text)
        return ft.Container(ft.Row([
            ft.Text(spans=self.rich(bar.text, color), font_family="Hand", size=18, color=L.text, expand=True),
            ft.Container(self.txt(str(n), 11, L.muted, "Mono"), padding=ft.Padding.symmetric(vertical=3, horizontal=9), border_radius=10,
                         bgcolor=W(.9, L.surface2))], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(vertical=12, horizontal=14), border_radius=16, bgcolor=W(.9, L.surface),
            border=ft.Border.all(1, W(.6, L.line)), on_click=lambda e: on_pick(bar), ink=True)

    def rhyme_colors(self, bars):
        groups = {}
        for b in bars:
            k = rhyme_keys(last_word(b.text) or "")
            if k and k["asonante"]:
                groups.setdefault(k["asonante"], []).append(b.id)
        colors, n = {}, 0
        for ids in groups.values():
            if len(ids) >= 2:
                for i in ids:
                    colors[i] = RHYME_COLORS[n % len(RHYME_COLORS)]
                n += 1
        return colors

    def composer(self, hint, on_save, context=lambda: ""):
        """Escritura rápida con teclado nativo, contador de sílabas, dictado y modo rimas."""
        L = self.L
        count = self.txt("", 11, L.muted)
        title = self.txt("", 11, L.muted)
        suggest = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=6)
        targets = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=6)
        rhyme_box = ft.Column([targets, title, suggest], spacing=4, visible=self.rhyme_kind is not None)
        self.rhyme_pick = getattr(self, "rhyme_pick", 0)  # 0 = última palabra, 1 = penúltima…
        field = ft.TextField(
            hint_text=hint, expand=True, border_radius=22, filled=True, fill_color=W(.95, L.surface2),
            border_color=L.line, focused_border_color=L.accent, cursor_color=L.accent,
            text_style=ft.TextStyle(font_family="Hand", size=18, color=L.text), hint_style=ft.TextStyle(color=L.muted),
            content_padding=ft.Padding.symmetric(vertical=12, horizontal=16), capitalization=ft.TextCapitalization.SENTENCES,
            autocorrect=True, enable_suggestions=True, shift_enter=True)

        def insert(word):
            field.value = ((field.value or "").rstrip() + " " + word).lstrip() + " "
            field.update()
            refresh()

        def refresh(e=None):
            t = field.value or ""
            count.value = f"{count_line(t)} sílabas · {count_line_sung(t)} al rapear" if t.strip() else ""
            if self.rhyme_kind:
                line = t if last_word(t) else context()
                ws = words(markup.plain(line))[-4:]
                if self.rhyme_kind in ("frase", "calambur"):
                    targets.controls = []
                    target = " ".join(ws[-3:])
                    if self.rhyme_kind == "frase":
                        words_ = self.rhymes.phrases(markup.plain(line), 3, 30) if ws else []
                        label = f"Frases que riman con «{target}»"
                    else:
                        words_ = self.rhymes.calambur(markup.plain(line), 20) if ws else []
                        label = f"Calambures: «{target}» cortado en otras palabras"
                else:
                    pick = min(self.rhyme_pick, max(len(ws) - 1, 0))
                    target = ws[-1 - pick] if ws else ""
                    words_ = self.rhymes.find(target, self.rhyme_kind, 40) if target else []
                    label = f"{KINDS[self.rhyme_kind]} con «{target}»"

                    def choose(i):
                        self.rhyme_pick = i
                        refresh()
                    targets.controls = ([self.txt("Rimar con:", 11, L.muted)] +
                                        [self.chip(w, i == pick, lambda e, i=i: choose(i), small=True)
                                         for i, w in reversed(list(enumerate(reversed(ws))))]) if len(ws) > 1 else []
                title.value = label if words_ else ((f"No encontré calambures para «{target}»" if self.rhyme_kind == "calambur"
                                                  else f"Sin rimas para «{target}»") if target else
                                                 "Escribe una palabra para ver rimas")
                suggest.controls = [self.rhyme_word(w, lambda e, w=w: insert(w)) for w in words_]
            safe_update(count, rhyme_box)

        def submit(e=None):
            if (field.value or "").strip():
                on_save(field.value)

        def pick_kind(kind):
            self.rhyme_kind = None if self.rhyme_kind == kind else kind
            rhyme_box.visible = self.rhyme_kind is not None
            kinds.controls = kind_chips()
            kinds.update()
            refresh()

        def kind_chips():
            return ([self.txt("Rimas", 12, L.muted)] +
                    [self.chip(n, self.rhyme_kind == k, lambda e, k=k: pick_kind(k), small=True) for k, n in KINDS.items()] +
                    [self.chip("¿?", False, lambda e: self.go("guide"), small=True)])

        def dictate(e):
            async def go():
                ok = await self.speech.initialize()
                if not ok:
                    return self.snack("El dictado no está disponible en este teléfono")
                self.speech_target = lambda text: (setattr(field, "value", ((field.value or "") + " " + text).strip()),
                                                   field.update(), refresh())
                await self.speech.listen(locale="es_ES", pause_for=3, listen_for=30)
                self.snack("Te escucho…")
            self.page.run_task(go)
        field.on_change = refresh
        field.on_submit = submit
        kinds = ft.Row(kind_chips(), spacing=6, scroll=ft.ScrollMode.AUTO)
        marks = ft.Container(self.mark_toolbar(field), visible=getattr(self, "show_marks", False))

        def toggle_marks(e):
            self.show_marks = not getattr(self, "show_marks", False)
            marks.visible = self.show_marks
            marks.update()
        kinds.controls.append(self.chip("Marcas", False, toggle_marks, small=True))
        refresh()
        send = self.round_btn("enviar", submit, 50)
        voice = self.icon_btn("voz", dictate, 26)
        return ft.Container(ft.Column([kinds, rhyme_box, marks, ft.Row([field, voice, send], spacing=4,
                                                                 vertical_alignment=ft.CrossAxisAlignment.CENTER), count],
                                      spacing=6),
                            padding=ft.Padding.only(left=14, top=10, right=10, bottom=10), bgcolor=W(.97, L.surface),
                            border_radius=ft.BorderRadius.only(top_left=26, top_right=26),
                            border=ft.Border.only(top=ft.BorderSide(1, L.line)))

    def word_tools(self, f):
        """Toca una palabra: sinónimos y ortografía."""
        L = self.L
        chips = ft.Row(wrap=True, spacing=6, run_spacing=6)
        panel = ft.Column(spacing=6)

        def replace(old, new):
            f.value = re.sub(rf"\b{re.escape(old)}\b", new, f.value, count=1)
            f.update()
            build()

        def show(w):
            panel.controls.clear()
            opts = []
            if not self.speller.known(w):
                panel.controls.append(self.txt(f"«{w}» no está en el diccionario", 13, "#FF8A80"))
                opts = self.speller.suggest(w)

                def add(e, w=w):
                    self.nb.add_word(w)
                    self.speller.personal.add(w.lower())
                    build()
                panel.controls.append(ft.TextButton(content=self.txt("+ Agregar a mi diccionario", 13, L.accent), on_click=add))
            syn = self.thesaurus.synonyms(w)
            if syn:
                panel.controls.append(self.txt(f"Sinónimos de «{w}»", 12, L.muted))
            opts += syn[:18]
            panel.controls.append(ft.Row([ft.Container(self.txt(o, 15, L.text, "Hand"), padding=ft.Padding.symmetric(vertical=5, horizontal=11),
                                                       border_radius=12, bgcolor=W(.9, L.surface2), ink=True,
                                                       on_click=lambda e, o=o: replace(w, o)) for o in opts],
                                         wrap=True, spacing=6, run_spacing=6))
            panel.update()

        def build(e=None):
            seen = []
            for w in words(f.value or ""):
                if w not in seen and len(seen) < 16:
                    seen.append(w)
            chips.controls = [ft.Container(self.txt(w, 12, "#FF8A80" if not self.speller.known(w) else L.text, "PoppinsMedium"),
                                           padding=ft.Padding.symmetric(vertical=5, horizontal=12), border_radius=14,
                                           border=ft.Border.all(1, L.line), on_click=lambda e, w=w: show(w), ink=True)
                              for w in seen]
            panel.controls.clear()
            safe_update(chips, panel)
        build()
        return ft.Column([self.txt("Toca una palabra: sinónimos y ortografía", 12, L.muted), chips, panel], spacing=8), build

    def bar_sheet(self, bar, title, extra=None, on_save=None, on_delete=None):
        L = self.L
        f = self.field("Barra", bar.text, multiline=True, mono=True)
        info = self.txt(f"{count_line(bar.text)} sílabas · {count_line_sung(bar.text)} al rapear", 12, L.muted)
        tools, rebuild = self.word_tools(f)

        def changed(e):
            info.value = f"{count_line(f.value)} sílabas · {count_line_sung(f.value)} al rapear"
            info.update()
            rebuild()
        f.on_change = changed
        holder = {}

        def close_then(cb):
            def h(e):
                self.page.pop_dialog()
                cb(f.value)
            return h
        actions = ft.Row([ft.TextButton(content=self.txt("Borrar", 14, REC, "PoppinsSemi"), on_click=close_then(lambda v: on_delete())),
                          ft.Container(expand=True),
                          self.button("Guardar", close_then(on_save), height=42)])
        content = ft.Column([self.txt(title, 19, font="PoppinsSemi"), self.mark_toolbar(f), f, info, tools] +
                            (extra(f) if extra else []) + [actions],
                            spacing=12, tight=True)
        holder["s"] = self.sheet(content)

    def idea_sheet(self, bar):
        L = self.L
        songs = self.nb.songs()
        state = {"section": "Verso"}

        def extra(f):
            other = "suelta" if self.nb.idea_kind(bar) == "armada" else "armada"

            def switch(e):
                self.page.pop_dialog()
                self.nb.update_bar(bar.id, f.value)
                self.nb.set_idea_kind(bar.id, other)
                self.render()
                self.snack("Movida a «Al aire»" if other == "suelta" else "Movida a «Barras y versos»")
            kind_btn = ft.TextButton(content=self.txt("Pasar a «Al aire»" if other == "suelta" else "Pasar a «Barras y versos»",
                                                      14, L.accent, "PoppinsSemi"), on_click=switch)
            if not songs:
                return [kind_btn]
            row = ft.Row(spacing=6, wrap=True)

            def draw():
                row.controls = [self.chip(s, state["section"] == s, lambda e, s=s: (state.update(section=s), draw(), row.update()), True)
                                for s in SECTIONS]
            draw()

            def move(sid):
                self.page.pop_dialog()
                self.nb.update_bar(bar.id, f.value)
                self.nb.move_idea(bar.id, sid, state["section"])
                self.render()
                self.snack("Idea movida a la canción")
            return [kind_btn, self.marker("Mover a canción", 15), row] + [
                ft.TextButton(content=self.txt(f"›  {s.title}", 14, L.text), on_click=lambda e, sid=s.id: move(sid)) for s in songs]
        self.bar_sheet(bar, "Idea", extra, on_save=lambda v: (self.nb.update_bar(bar.id, v), self.render()),
                       on_delete=lambda: (self.nb.delete_bar(bar.id), self.render()))

    # ================= canción =================
    def song_view(self):
        L = self.L
        song = self.nb.song(self.song_id)
        if not song:
            self.screen = "home"
            return self.home_view()
        title = ft.Container(self.txt(song.title, 20, font="PoppinsSemi", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                             expand=True, on_click=lambda e: self.rename(song))
        top = ft.Container(ft.Row([self.icon_btn("back", lambda e: self.go("home")), title,
                                   self.icon_btn("voz", lambda e: self.go("live"), tooltip="Modo audio"),
                                   self.muse_wand(song),
                                   self.icon_btn("mas", lambda e: self.song_menu(song))],
                                  vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=ft.Padding.only(left=6, top=4, right=6, bottom=2))
        bars = self.nb.bars(song.id)
        colors = self.rhyme_colors(bars)
        groups = {}
        for b in bars:
            groups.setdefault(b.section or "Sin sección", []).append(b)
        items = [self.beat_strip(song)]
        tags = []
        if song.status:
            tags.append(ft.Container(self.txt(song.status, 11, L.accent, "PoppinsSemi"), border_radius=10,
                                     padding=ft.Padding.symmetric(vertical=3, horizontal=10), bgcolor=W(.14, L.accent)))
        if song.tags:
            tags.append(self.txt(song.tags, 12, L.muted))
        items.append(ft.Row(tags, spacing=8))
        spb = 4 * 60 / max(song.bpm, 40)
        for name in SECTIONS + [k for k in groups if k not in SECTIONS]:
            if name in groups:
                n = len(groups[name])
                items.append(ft.Row([self.marker(name, 18), self.txt(f"{n} compases ≈ {fmt_time(n * spb)}", 11, L.muted)],
                                    vertical_alignment=ft.CrossAxisAlignment.END, spacing=10))
                items += [self.wand_target(song, b, self.bar_row(b, self.bar_tap, colors.get(b.id))) for b in groups[name]]
        takes = self.nb.takes(song.id)
        if takes:
            items.append(self.marker("Tomas", 18))
            items += [self.take_card(t) for t in takes]
        if not bars:
            items.append(ft.Container(self.txt("Escribe la primera barra abajo.", 14, L.muted), padding=30,
                                      alignment=ft.Alignment.CENTER))
        lst = ft.ListView(items, spacing=10, padding=ft.Padding.only(left=16, top=4, right=16, bottom=12), expand=True)
        secs = ft.Row([self.chip(s, self.section == s, lambda e, s=s: self.go("song", section=s), small=True) for s in SECTIONS],
                      spacing=6, scroll=ft.ScrollMode.AUTO)
        comp = self.composer(f"Barra en {self.section}…", lambda t: (self.nb.add_bar(t, song.id, self.section), self.render()),
                             context=lambda: next((b.text for b in reversed(bars) if not b.text.strip().startswith("~")), ""))
        comp.content.controls.insert(0, secs)
        return ft.Column([top, lst, comp], spacing=0, expand=True)

    def beat_strip(self, song):
        L = self.L
        name = os.path.splitext(os.path.basename(song.beat))[0] if song.beat else "Sin base · toca para elegir"
        playing = self.beat_playing == song.beat and song.beat
        self.metro = [ft.Container(width=10, height=10, border_radius=10, bgcolor=L.line,
                                   animate=ft.Animation(120, ft.AnimationCurve.EASE_OUT)) for _ in range(4)]

        async def toggle(e):
            if self.beat_playing == song.beat and song.beat:
                await self.stop_beat()
            elif not song.beat:
                return self.pick_song_beat(song)
            else:
                await self.play_beat(song.beat, song.bpm)
            self.render()
        return self.card(ft.Row([
            ft.Container(ft.Image(src=L.icon("stop" if playing else "play"), width=34, height=34), on_click=toggle, ink=True,
                         border_radius=30, padding=4),
            ft.Container(ft.Column([self.txt(name, 14, font="PoppinsMedium", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                    self.txt(f"{song.bpm} BPM", 11, L.muted)], spacing=0), expand=True,
                         on_click=lambda e: self.pick_song_beat(song)),
            ft.Row(self.metro, spacing=5)], vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=10)

    def beat_state(self, e):
        self.beat_state_now = str(getattr(e, "state", ""))

    async def play_beat(self, path, bpm, on_beat=None):
        await self.radio_pause()
        await self.stop_beat()
        if path and not path.startswith("http") and not os.path.exists(path):
            self.snack("No encuentro el archivo de la pista; vuelve a subirla.")
        self.beat_audio.src = path
        self.beat_state_now = None
        self.beat_audio.update()
        try:
            await self.beat_audio.play()
        except Exception as ex:
            self.snack(f"No se pudo reproducir la pista: {ex}")

        async def watchdog():  # si a los 2 s no suena, reintenta y avisa
            await asyncio.sleep(2)
            if self.beat_playing == path and "playing" not in (self.beat_state_now or "").lower():
                try:
                    await self.beat_audio.play()
                except Exception:
                    pass
                await asyncio.sleep(1.5)
                if self.beat_playing == path and "playing" not in (self.beat_state_now or "").lower():
                    self.snack("La pista no está sonando: revisa el volumen multimedia o vuelve a subirla.")
        self.page.run_task(watchdog)
        self.beat_playing = path
        self.metronome_task = asyncio.create_task(self.metronome(bpm, on_beat))

    async def metronome(self, bpm, on_beat=None):
        n = 0
        step = 60.0 / max(bpm, 40)
        t0 = time.monotonic()
        try:
            while True:
                n += 1
                metro = getattr(self, "metro", [])
                if metro and mounted(metro[0]):
                    for i, m in enumerate(metro):
                        m.bgcolor = (self.L.accent if (n - 1) % 4 == 0 else self.L.text) if i == (n - 1) % 4 else self.L.line
                    self.page.update()
                if on_beat:
                    await on_beat(n)
                await asyncio.sleep(max(0, t0 + n * step - time.monotonic()))
        except asyncio.CancelledError:
            pass

    async def stop_beat(self):
        if self.metronome_task:
            self.metronome_task.cancel()
            self.metronome_task = None
        if self.beat_playing:
            try:
                await self.beat_audio.pause()
            except Exception:
                pass
        self.beat_playing = None

    def bar_tap(self, bar):
        if getattr(self, "wand_armed", False):
            self.wand_armed = False
            return self.wand_menu(self.nb.song(bar.song_id), bar)
        self.edit_bar(bar)

    def edit_bar(self, bar):
        self.bar_sheet(bar, "Editar barra", on_save=lambda v: (self.nb.update_bar(bar.id, v), self.render()),
                       on_delete=lambda: (self.nb.delete_bar(bar.id), self.render()))

    def rename(self, song):
        f = self.field("Título", song.title, autofocus=True)
        self.dialog("Título", f, [("Cancelar", None), ("Guardar", lambda: (self.nb.rename_song(song.id, f.value), self.render()))])

    def song_menu(self, song):
        L = self.L
        st = ft.Row(spacing=6, wrap=True, run_spacing=6)

        def draw():
            cur = self.nb.song(song.id).status
            st.controls = [self.chip(x, cur == x, lambda e, x=x: (self.nb.set_song(song.id, status=x), draw(), st.update()), True)
                           for x in STATUSES]
        draw()
        tags = self.field("#etiquetas", song.tags, hint="#barrio #amor")
        tags.on_blur = lambda e: self.nb.set_song(song.id, tags=(tags.value or "").strip())

        def item(icon, text, cb, danger=False):
            def h(e):
                self.nb.set_song(song.id, tags=(tags.value or "").strip())
                self.page.pop_dialog()
                cb()
            return ft.Container(ft.Row([ft.Image(src=L.icon(icon), width=24, height=24),
                                        self.txt(text, 15, REC if danger else L.text, "PoppinsMedium")], spacing=14),
                                padding=ft.Padding.symmetric(vertical=12, horizontal=6), on_click=h, ink=True, border_radius=12)
        content = ft.Column([
            self.txt(song.title, 19, font="PoppinsSemi"), self.txt("Estado", 12, L.muted), st, tags,
            item("freestyle", "Grabar con teleprompter", lambda: self.go("prompter", song_id=song.id)),
            item("play", "Elegir base y BPM", lambda: self.pick_song_beat(song)),
            item("ideas", "Versiones anteriores", lambda: self.show_versions(song)),
            item("enviar", "Compartir letra", lambda: self.page.run_task(self.share_song, song)),
            item("mas", "Borrar canción", lambda: self.confirm_delete(song), True),
        ], spacing=8, tight=True)
        self.sheet(content)

    async def share_song(self, song):
        await self.share.share_text(self.nb.song_text(song.id), subject=song.title)

    def confirm_delete(self, song):
        self.dialog(f"¿Borrar «{song.title}»?", self.txt("Se borran también sus barras y tomas.", 14, self.L.muted),
                    [("Cancelar", None), ("Borrar", lambda: (self.nb.delete_song(song.id), self.go("home")))])

    def pick_song_beat(self, song):
        L = self.L
        state = {"beat": song.beat}
        bpm = self.field("BPM", str(song.bpm))
        bpm.keyboard_type = ft.KeyboardType.NUMBER
        row = ft.Row(spacing=6, wrap=True, run_spacing=6)

        def draw():
            row.controls = [self.chip(n, p == state["beat"], lambda e, p=p: pick(p), True) for n, p in beats.list_beats(self.data_dir)]

        def pick(p):
            state["beat"] = p
            bpm.value = str(bpm_of(p, int(bpm.value or 90)))
            draw()
            row.update()
            bpm.update()
        draw()

        def save():
            try:
                v = max(40, min(220, int(bpm.value or 90)))
            except ValueError:
                v = 90
            self.page.run_task(self.stop_beat)
            self.nb.set_song(song.id, beat=state["beat"] or "", bpm=v)
            self.render()
        self.dialog("Base de la canción", ft.Column([row, self.txt("El BPM se lee del nombre de la base si lo tiene", 12, L.muted), bpm],
                                                    tight=True, spacing=10, scroll=ft.ScrollMode.AUTO, height=360),
                    [("Cancelar", None), ("Guardar", save)])

    def show_versions(self, song):
        L = self.L
        self.nb.snapshot(song.id)
        vs = self.nb.versions(song.id)[1:]
        items = []
        for v in vs:
            lines = json.loads(v.content)
            when = time.strftime("%d/%m %H:%M", time.localtime(v.created_at))

            def restore(e, v=v, when=when):
                self.page.pop_dialog()
                self.dialog(f"¿Volver a la versión del {when}?", self.txt("La letra actual queda en el historial.", 14, L.muted),
                            [("Cancelar", None), ("Restaurar", lambda: (self.nb.restore(v.id), self.render()))])
            items.append(self.card(ft.Column([self.txt(f"{when} · {len(lines)} barras", 14, font="PoppinsSemi"),
                                              self.txt(" / ".join(t for _, t in lines[:2])[:70], 12, L.muted)], spacing=2),
                                   on_click=restore, padding=12))
        if not items:
            items = [self.txt("Todavía no hay versiones anteriores. Se guarda una cada vez que sales de la canción con cambios.",
                              14, L.muted)]
        self.sheet(ft.Column([self.txt("Versiones", 19, font="PoppinsSemi")] + items, spacing=10, tight=True))

    # ================= tomas y notas de voz =================
    def take_card(self, t):
        L = self.L
        when = time.strftime("%d/%m %H:%M", time.localtime(t.created_at))

        async def play(e):
            self.take_audio.src = t.path
            self.take_audio.update()
            await self.take_audio.play()

        def delete(e):
            self.dialog("¿Borrar esta grabación?", self.txt(t.name, 14, L.muted),
                        [("Cancelar", None), ("Borrar", lambda: (self.nb.delete_take(t.id), self.render()))])
        return self.card(ft.Row([
            ft.Container(ft.Image(src=L.icon("play"), width=30, height=30), on_click=play, ink=True, border_radius=30, padding=4),
            ft.Column([self.txt(t.name or "Toma", 15, font="PoppinsSemi"), self.txt(f"{fmt_time(t.duration)} · {when}", 12, L.muted)],
                      spacing=0, expand=True),
            ft.Container(self.txt("Borrar", 12, REC), on_click=delete, padding=8)],
            vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=10)

    def takes_dir(self):
        d = os.path.join(self.data_dir, "tomas")
        os.makedirs(d, exist_ok=True)
        return d

    async def start_recording(self, path) -> bool:
        if not await self.recorder.has_permission():
            self.snack("Sin permiso de micrófono")
            return False
        cfg = far.AudioRecorderConfiguration(encoder=far.AudioEncoder.AACLC)
        return await self.recorder.start_recording(output_path=path, configuration=cfg)

    async def toggle_voice_note(self):
        await self.radio_pause()
        if self.recording_note:
            path = await self.recorder.stop_recording()
            dur = time.monotonic() - self._note_t0
            self.recording_note = False
            if path:
                self.nb.add_take(path, dur, name=f"Nota de voz {len(self.nb.voice_notes()) + 1}")
            return self.render()
        path = os.path.join(self.takes_dir(), f"nota_{int(time.time())}.m4a")
        if await self.start_recording(path):
            self.recording_note, self._note_t0 = True, time.monotonic()
            self.render()

    # ================= voz =================
    def on_speech_result(self, e):
        if self.speech_target == "freestyle":
            self.fs_on_result(e.text, e.final)
        elif self.speech_target == "fill":
            self.fill_on_result(e.text, e.final)
        elif self.speech_target == "live":
            self.live_on_result(e.text, e.final)
        elif callable(self.speech_target) and e.final:
            target, self.speech_target = self.speech_target, None
            target(e.text)

    def on_speech_status(self, e):
        # el reconocedor de Android se detiene tras cada pausa: en freestyle lo reiniciamos
        if self.speech_target == "fill" and getattr(self, "fill_running", False) and e.status in ("done", "notListening"):
            self.page.run_task(self.speech.listen, locale="es_ES", pause_for=4, listen_for=120)
        if self.speech_target == "live" and getattr(self, "live_running", False) and e.status in ("done", "notListening"):
            self.page.run_task(self.speech.listen, locale="es_ES", pause_for=4, listen_for=120)
        if self.speech_target == "freestyle" and getattr(self, "fs_running", False) and e.status in ("done", "notListening"):
            self.page.run_task(self.speech.listen, locale="es_ES", pause_for=4, listen_for=120)

    def on_speech_error(self, e):
        if self.speech_target in ("freestyle", "live", "fill") and (
                getattr(self, "fs_running", False) or getattr(self, "live_running", False) or getattr(self, "fill_running", False)):
            if not e.permanent or "no_match" in e.message or "speech_timeout" in e.message:
                async def go():
                    await self.speech.listen(locale="es_ES", pause_for=4, listen_for=120)
                self.page.run_task(go)
                return
        self.snack(f"Voz: {e.message}")

    # ================= modo audio (escritura en vivo) =================
    def live_view(self):
        L = self.L
        song = self.nb.song(self.song_id)
        if not song:
            self.screen = "home"
            return self.home_view()
        self.live_running = getattr(self, "live_running", False)
        self.live_texts = getattr(self, "live_texts", [])
        self.live_list = ft.ListView(spacing=8, expand=True, auto_scroll=True,
                                     padding=ft.Padding.symmetric(vertical=8, horizontal=18))
        self.live_partial = ft.Text("", size=24, font_family="Hand", color=L.accent)
        self.live_clock = self.txt("Toca y habla: lo que digas se escribe al instante", 13, L.muted, "PoppinsMedium",
                                   text_align=ft.TextAlign.CENTER)
        self.live_dot = ft.Container(width=52, height=52, border_radius=52, bgcolor=REC,
                                     animate=ft.Animation(500, ft.AnimationCurve.EASE_IN_OUT))
        rec = ft.Container(self.live_dot, width=96, height=96, border_radius=96, border=ft.Border.all(4, L.text),
                           alignment=ft.Alignment.CENTER, on_click=lambda e: self.page.run_task(self.live_toggle), ink=True)
        for t in self.live_texts:
            self.live_list.controls.append(self.live_line(t))

        def save(to_song):
            if not self.live_texts:
                return self.snack("Todavía no hay nada escrito")
            for t in self.live_texts:
                self.nb.add_bar(t, song.id if to_song else None, self.section if to_song else "")
            n = len(self.live_texts)
            self.live_texts = []
            self.snack(f"{n} barras agregadas a {self.section}" if to_song else f"{n} ideas guardadas")
            self.page.run_task(self.live_leave)
        top = self.header(f"Modo audio · {self.section}", back=lambda e: self.page.run_task(self.live_leave))
        return ft.Column([
            top,
            ft.Container(ft.Column([self.live_list, ft.Container(self.live_partial, padding=ft.Padding.symmetric(horizontal=18))],
                                   expand=True), expand=True),
            self.txt("Cada pausa cierra una barra. Toca una para editarla o borrarla.", 12, L.muted,
                     text_align=ft.TextAlign.CENTER),
            ft.Column([rec, self.live_clock], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
            ft.Container(ft.Row([self.button("Guardar como ideas", lambda e: save(False), primary=False, expand=True, height=44),
                                 self.button(f"Agregar a {self.section}", lambda e: save(True), expand=True, height=44)],
                                spacing=8), padding=ft.Padding.only(left=16, right=16, bottom=14))],
            spacing=8, expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)

    def live_line(self, text):
        L = self.L

        def edit(e):
            f = self.field("Barra", text, mono=True, autofocus=True)

            def ok():
                i = self.live_texts.index(text)
                v = (f.value or "").strip()
                self.live_texts[i:i + 1] = [v] if v else []
                self.render()
            self.dialog("Editar", f, [("Borrar", lambda: (self.live_texts.remove(text), self.render())),
                                      ("Guardar", ok)])
        return self.card(ft.Row([ft.Container(self.rich_text(text, 18), expand=True),
                                 self.txt(str(count_line_sung(text)), 11, L.muted)]), on_click=edit, padding=12)

    async def live_toggle(self):
        if self.live_running:
            return await self.live_stop()
        await self.radio_pause()
        if not await self.speech.initialize():
            return self.snack("El reconocimiento de voz no está disponible")
        self.live_running, self.live_t0 = True, time.monotonic()
        self.speech_target = "live"
        self.live_clock.value, self.live_clock.color = "Escuchando… toca para pausar", REC
        safe_update(self.live_clock)
        self.page.run_task(self.live_blink)
        await self.speech.listen(locale="es_ES", pause_for=4, listen_for=120)

    async def live_blink(self):
        on = True
        while getattr(self, "live_running", False) and mounted(self.live_dot):
            on = not on
            self.live_dot.bgcolor = REC if on else "#3D0712"
            self.live_clock.value = f"REC  {fmt_time(time.monotonic() - self.live_t0)} · toca para pausar"
            safe_update(self.live_dot, self.live_clock)
            await asyncio.sleep(.6)

    def live_on_result(self, text, final):
        if not self.live_running:
            return
        if final and text.strip():
            t = text.strip()
            t = t[0].upper() + t[1:]
            self.live_texts.append(t)
            self.live_list.controls.append(self.live_line(t))
            self.live_partial.value = ""
            safe_update(self.live_list, self.live_partial)
        else:
            self.live_partial.value = text
            safe_update(self.live_partial)

    async def live_stop(self):
        if not getattr(self, "live_running", False):
            return
        pending = (self.live_partial.value or "").strip()
        if pending:  # lo último que se alcanzó a decir también queda escrito
            self.live_on_result(pending, True)
        self.live_running = False
        self.speech_target = None
        await self.speech.stop()
        self.live_dot.bgcolor = REC
        self.live_clock.value, self.live_clock.color = "En pausa · toca para seguir", self.L.muted
        safe_update(self.live_dot, self.live_clock)

    async def live_leave(self):
        await self.live_stop()
        self.go("song")

    # ================= reto: completa sobre la pista =================
    FILL_BARS = 8

    def fill_view(self):
        L = self.L
        if not hasattr(self, "fill_ch"):
            self.fill_seed = 0
            self.fill_ch = inspiration.daily_fill()
        ch = self.fill_ch
        self.fill_running = getattr(self, "fill_running", False)
        self.fill_texts = getattr(self, "fill_texts", [])
        lst = beats.list_beats(self.data_dir)
        paths = [p for _, p in lst]
        today = self.nb.get_setting(f"pista_{time.strftime('%Y%m%d')}")
        has_today = bool(today) and os.path.exists(today)
        exc = getattr(self, "fill_exception", False)
        if has_today and not exc:
            self.fill_beat = today
        elif not exc:
            self.fill_beat = None
        elif self.fill_beat not in paths:
            self.fill_beat = None

        def use_other(e):
            self.dialog("Usar otra pista", self.txt("El reto se hace con la pista del día de Flow Music. Usa otra solo si hoy no "
                                                    "pudiste crearla o subirla.", 14),
                        [("Cancelar", None), ("Usar otra hoy", lambda: (setattr(self, "fill_exception", True), self.render()))])

        def pick(p):
            self.fill_beat = p
            self.render()
        if self.fill_beat and not exc:
            chips = ft.Container(ft.Row([ft.Icon(ft.Icons.GRAPHIC_EQ, color=L.accent, size=20),
                                         ft.Column([self.txt("Pista del día (Flow Music)", 11, L.muted),
                                                    self.txt(os.path.splitext(os.path.basename(self.fill_beat))[0], 14, L.text,
                                                             "PoppinsSemi")], spacing=0, expand=True)], spacing=10),
                                 bgcolor=L.surface2, border_radius=16, padding=ft.Padding.symmetric(vertical=8, horizontal=12))
        elif exc:
            chips = ft.Column([self.txt("Pista excepcional de hoy:", 11, L.muted),
                               ft.Row([self.chip(n[:26], p == self.fill_beat, lambda e, p=p: pick(p), True) for n, p in lst],
                                      spacing=6, scroll=ft.ScrollMode.AUTO)], spacing=4)
        else:
            chips = ft.Column([
                ft.Row([self.button("Crear pista del día en Flow Music", lambda e: self.beat_prompt_sheet(), expand=True, height=44)]),
                ft.Row([ft.TextButton(content=self.txt("No puedo hoy: usar otra pista", 12, L.muted), on_click=use_other)],
                       alignment=ft.MainAxisAlignment.CENTER)], spacing=2)
        self.fill_wchips = ft.Row(spacing=6, wrap=True, alignment=ft.MainAxisAlignment.CENTER)
        prompt = self.card(ft.Column([
            self.txt(ch["lines"][0], 20, L.text, "Hand"),
            self.txt(ch["lines"][1], 20, L.accent, "Hand"),
            ft.Container(height=4),
            ft.Row([self.txt("Usa:", 12, L.muted), self.fill_wchips], spacing=8,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER)], spacing=2), padding=16, stripe=True)
        self.fill_list = ft.ListView(spacing=4, expand=True, auto_scroll=True, padding=ft.Padding.symmetric(vertical=4, horizontal=18))
        for t in self.fill_texts:
            self.fill_list.controls.append(self.rich_text(t))
        self.fill_partial = ft.Text("", size=22, font_family="Hand", color=L.accent, italic=True)
        self.fill_clock = self.txt(f"Lee las líneas, toca REC y sigue rapeando {self.FILL_BARS} compases", 13, L.muted,
                                   "PoppinsMedium", text_align=ft.TextAlign.CENTER)
        self.fill_dot = ft.Container(width=52, height=52, border_radius=52, bgcolor=REC,
                                     animate=ft.Animation(300, ft.AnimationCurve.EASE_IN_OUT))
        rec = ft.Container(self.fill_dot, width=96, height=96, border_radius=96, border=ft.Border.all(4, L.text),
                           alignment=ft.Alignment.CENTER, on_click=lambda e: self.page.run_task(self.fill_toggle), ink=True)
        self.fill_paint_words()

        def other(e):
            self.fill_seed += 1
            self.fill_ch = inspiration.daily_fill(seed=self.fill_seed)
            self.fill_texts = []
            self.render()
        top = self.header("Completa sobre la pista", back=lambda e: self.page.run_task(self.fill_leave),
                          actions=[ft.TextButton(content=self.txt("Otro", 13, L.accent, "PoppinsSemi"), on_click=other)])
        return ft.Column([
            top, ft.Container(prompt, padding=ft.Padding.symmetric(horizontal=16)),
            ft.Container(chips, padding=ft.Padding.symmetric(horizontal=16)),
            ft.Container(ft.Row([ft.Icon(ft.Icons.AUTO_AWESOME, size=16, color=L.accent),
                                 self.txt("Cambiar la pista del día" if self.fill_beat and not exc else
                                          "Crea la pista del día con Google Flow Music", 13, L.accent, "PoppinsSemi"),
                                 self.txt("›", 18, L.accent)], spacing=6, alignment=ft.MainAxisAlignment.CENTER),
                         on_click=lambda e: self.beat_prompt_sheet(), ink=True, border_radius=14,
                         visible=bool(self.fill_beat) and not exc,
                         padding=ft.Padding.symmetric(vertical=6, horizontal=12)),
            ft.Container(ft.Column([self.fill_list, ft.Container(self.fill_partial, padding=ft.Padding.symmetric(horizontal=18))],
                                   expand=True), expand=True),
            self.txt("Usa audífonos: así el micrófono escucha tu voz y no la pista.", 11, L.muted, text_align=ft.TextAlign.CENTER),
            ft.Column([rec, self.fill_clock], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
            ft.Container(height=14)], spacing=8, expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)

    def fill_paint_words(self):
        L = self.L
        used = inspiration.words_used(self.fill_ch["words"], " ".join(self.fill_texts + [self.fill_partial.value or ""]))
        self.fill_wchips.controls = [
            ft.Container(ft.Row(([ft.Icon(ft.Icons.CHECK, size=14, color=L.on_accent)] if w in used else []) +
                                [self.txt(w, 13, L.on_accent if w in used else L.text, "PoppinsSemi")], spacing=3, tight=True),
                         bgcolor=L.accent if w in used else L.surface2, border_radius=14,
                         padding=ft.Padding.symmetric(vertical=4, horizontal=10),
                         animate=ft.Animation(300, ft.AnimationCurve.EASE_OUT)) for w in self.fill_ch["words"]]
        safe_update(self.fill_wchips)

    FLOW_MUSIC_URL = "https://flowmusic.app"
    FLOW_MUSIC_APP = "com.google.android.apps.labs.reuben"

    def beat_prompt_sheet(self, seed=0):
        L = self.L
        d = inspiration.daily_beat_prompt(seed=seed)

        async def copy(e):
            await ft.Clipboard().set(d["prompt"])
            self.snack("Prompt copiado: pégalo en Flow Music")

        async def open_flow(e):
            await ft.Clipboard().set(d["prompt"])
            res = "no:solo en Android"
            if self.reminder:
                try:
                    res = await self.reminder.open_app(self.FLOW_MUSIC_APP, self.FLOW_MUSIC_URL)
                except Exception as ex:
                    res = f"no:{ex}"
            if res.startswith("ok"):
                self.snack("Prompt copiado: pégalo en Flow Music")
            else:
                self.snack(f"No pude abrir la app de Flow Music ({res[3:]}). Abro la web; el prompt ya está copiado.")
                await ft.UrlLauncher().launch_url(self.FLOW_MUSIC_URL, mode=ft.LaunchMode.EXTERNAL_APPLICATION)

        async def upload(e):
            path = await self.pick_audio("Elige la pista que descargaste de Flow Music", d["name"])
            if not path:
                return
            self.fill_beat = path
            self.fill_exception = False
            self.fs_beat = self.fill_beat
            self.nb.set_setting(f"pista_{time.strftime('%Y%m%d')}", self.fill_beat)
            self.page.pop_dialog()
            self.snack(f"Pista «{d['name']}» lista para el reto, freestyle y radio")
            self.go("fill")

        def other(e):
            self.page.pop_dialog()
            self.beat_prompt_sheet(seed + 1)
        steps = ("1. Copia el prompt y abre Flow Music (el prompt ya queda copiado).\n"
                 "2. Pégalo, genera y elige la versión que más te guste.\n"
                 "3. Descárgala y vuelve: toca «Subir la pista».")
        self.sheet(ft.Column([
            ft.Row([ft.Icon(ft.Icons.AUTO_AWESOME, color=L.accent), self.txt("Pista del día", 20, font="PoppinsSemi")], spacing=8),
            self.txt(d["summary"], 16, L.text, "PoppinsMedium"),
            ft.Container(ft.Text(d["prompt"], selectable=True, size=13, font_family="Mono", color=L.text),
                         bgcolor=L.surface2, border_radius=14, padding=12),
            self.txt(steps, 12, L.muted),
            ft.Row([self.button("Copiar prompt", copy, primary=False, expand=True, height=44),
                    self.button("Abrir Flow Music", open_flow, expand=True, height=44)], spacing=8),
            ft.Row([self.button("Subir la pista", upload, expand=True, height=44)]),
            ft.Row([ft.TextButton(content=self.txt("Otra idea", 13, L.accent, "PoppinsSemi"), on_click=other),
                    ft.TextButton(content=self.txt("Crear la mía ›", 13, L.accent, "PoppinsSemi"),
                                  on_click=lambda e: (self.page.pop_dialog(), self.beat_builder_sheet()))],
                   alignment=ft.MainAxisAlignment.CENTER),
            self.txt(f"Se guardará como «{d['name']}»: así la app sabe sus BPM.", 11, L.muted)],
            spacing=12, tight=True))

    async def flow_open(self, prompt):
        await ft.Clipboard().set(prompt)
        res = "no:solo en Android"
        if self.reminder:
            try:
                res = await self.reminder.open_app(self.FLOW_MUSIC_APP, self.FLOW_MUSIC_URL)
            except Exception as ex:
                res = f"no:{ex}"
        if res.startswith("ok"):
            self.snack("Prompt copiado: pégalo en Flow Music")
        else:
            self.snack(f"No pude abrir la app de Flow Music ({res[3:]}). Abro la web; el prompt ya está copiado.")
            await ft.UrlLauncher().launch_url(self.FLOW_MUSIC_URL, mode=ft.LaunchMode.EXTERNAL_APPLICATION)

    def beat_builder_sheet(self, idea=""):
        """Creador de prompts: el usuario da ideas básicas y la app arma el prompt para Flow Music."""
        L = self.L
        st = {"d": inspiration.custom_beat_prompt(idea)}
        field = self.field("¿Cómo quieres tu pista?", idea, multiline=True,
                           hint="Ej.: romántica con saxofón · trap oscuro con violín 140 · chill de lluvia con piano")
        field.min_lines, field.max_lines = 4, 10
        summary = self.txt("", 15, L.text, "PoppinsMedium")
        prompt = ft.Text("", selectable=True, size=12, font_family="Mono", color=L.text)
        bpm_txt = self.txt("", 12, L.muted)
        st["bpm"] = None
        slider = ft.Slider(min=60, max=170, divisions=110, value=st["d"]["bpm"], active_color=L.accent,
                           on_change=lambda e: set_bpm(int(e.control.value)))

        def refresh(*_):
            st["d"] = d = inspiration.custom_beat_prompt(field.value or "", st["bpm"])
            summary.value, prompt.value = d["summary"], d["prompt"]
            bpm_txt.value = f"Tempo: {d['bpm']} BPM" + ("" if st["bpm"] else " (automático según el estilo)")
            if not st["bpm"]:
                slider.value = d["bpm"]
            safe_update(summary, prompt, bpm_txt, slider)

        def set_bpm(v):
            st["bpm"] = v
            refresh()
        field.on_change = refresh

        def add_word(w):
            field.value = ((field.value or "").rstrip() + (" " if field.value else "") + w).strip()
            safe_update(field)
            refresh()

        def group(title, words):  # desplegable: cerrado ocupa una línea
            body = ft.Row([self.chip(w, False, lambda e, w=w: add_word(w), small=True) for w in words],
                          wrap=True, spacing=6, run_spacing=6, visible=False)
            arrow = ft.Icon(ft.Icons.EXPAND_MORE, size=18, color=L.muted)

            def toggle(e):
                body.visible = not body.visible
                arrow.icon = ft.Icons.EXPAND_LESS if body.visible else ft.Icons.EXPAND_MORE
                safe_update(body, arrow)
            head = ft.Container(ft.Row([self.txt(title, 13, L.text, "PoppinsMedium"), arrow], spacing=2,
                                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                                padding=ft.Padding.symmetric(vertical=6, horizontal=12), border_radius=16,
                                bgcolor=W(.9, L.surface2), on_click=toggle, ink=True)
            return head, body
        heads, bodies = zip(*[group("Estilo", ["boom bap", "trap", "lo-fi", "drill", "jazz", "R&B", "cumbia", "funk",
                                                "rock", "old school", "reggaetón", "cinemático"]),
                              group("Clima", ["romántica", "triste", "oscura", "épica", "chill", "nocturna", "alegre",
                                              "callejera", "misteriosa", "nostálgica", "motivadora"]),
                              group("Instrumentos", ["saxofón", "piano", "guitarra", "violín", "trompeta", "charango",
                                                     "sinte", "808", "rhodes", "flauta", "acordeón", "coros", "chelo",
                                                     "quena", "bongós"])])

        async def copy(e):
            await ft.Clipboard().set(st["d"]["prompt"])
            self.snack("Prompt copiado: pégalo en Flow Music")

        async def upload(e):
            d = st["d"]
            path = await self.pick_audio("Elige la pista que descargaste de Flow Music", d["name"])
            if path:
                self.fs_beat = path
                self.page.pop_dialog()
                self.snack(f"Pista «{d['name']}» guardada: está en Freestyle, el reto y la radio")
                self.render()
        refresh()
        self.sheet(ft.Column([
            ft.Row([ft.Icon(ft.Icons.TUNE, color=L.accent), self.txt("Crea tu pista", 20, font="PoppinsSemi")], spacing=8),
            self.txt("Escribe la idea con tus palabras; la app la convierte en un prompt detallado para Flow Music.", 12, L.muted),
            field,
            ft.Row(list(heads), spacing=6, wrap=True), *bodies,
            ft.Column([bpm_txt, slider], spacing=0),
            summary,
            ft.Container(prompt, bgcolor=L.surface2, border_radius=14, padding=12),
            ft.Row([self.button("Copiar prompt", copy, primary=False, expand=True, height=44),
                    self.button("Abrir Flow Music", lambda e: self.page.run_task(self.flow_open, st["d"]["prompt"]),
                                expand=True, height=44)], spacing=8),
            ft.Row([self.button("Subir la pista", upload, expand=True, height=44)]),
            self.txt("Se guarda con su nombre y BPM, así el contador de compases cuadra.", 11, L.muted)],
            spacing=12, tight=True, scroll=ft.ScrollMode.AUTO))

    async def fill_toggle(self):
        if self.fill_running:
            return await self.fill_stop()
        await self.radio_pause()
        if not self.fill_beat:
            return self.beat_prompt_sheet()
        if not await self.speech.initialize():
            return self.snack("El reconocimiento de voz no está disponible")
        self.fill_texts = []
        self.fill_list.controls = []
        self.fill_running, self.fill_t0 = True, time.monotonic()
        self.speech_target = "fill"
        self.fill_paint_words()
        self.fill_clock.value, self.fill_clock.color = "Cargando la pista…", REC
        self.fill_dot.bgcolor = "#3D0712"
        safe_update(self.fill_clock, self.fill_dot)
        st = {"listening": False}

        async def on_beat(n):
            if not self.fill_running:
                return
            if n <= 4:  # cuenta de entrada: 1 compás antes de rapear
                self.fill_dot.bgcolor = REC if n % 2 else "#3D0712"
                self.fill_clock.value = f"Entra en {5 - n}…"
                safe_update(self.fill_dot, self.fill_clock)
                return
            if not st["listening"]:
                st["listening"] = True
                self.page.run_task(self.speech.listen, locale="es_ES", pause_for=4, listen_for=120)
            n -= 4
            bar = (n - 1) // 4 + 1
            self.fill_dot.bgcolor = REC if n % 4 == 1 else "#3D0712"
            if bar > self.FILL_BARS:
                self.page.run_task(self.fill_stop)
                return
            self.fill_clock.value = f"Compás {bar} de {self.FILL_BARS}  ·  toca para terminar"
            self.fill_clock.color = REC
            safe_update(self.fill_dot, self.fill_clock)
        await self.play_beat(self.fill_beat, bpm_of(self.fill_beat), on_beat)

    def fill_on_result(self, text, final):
        if not self.fill_running:
            return
        if final and text.strip():
            t = text.strip()
            self.fill_texts.append(t[0].upper() + t[1:])
            self.fill_list.controls.append(self.rich_text(self.fill_texts[-1]))
            self.fill_partial.value = ""
            safe_update(self.fill_list)
        else:
            self.fill_partial.value = text
        safe_update(self.fill_partial)
        self.fill_paint_words()

    async def fill_stop(self, show=True):
        if not getattr(self, "fill_running", False):
            return
        pending = (self.fill_partial.value or "").strip()
        if pending:
            self.fill_on_result(pending, True)
        self.fill_running = False
        self.speech_target = None
        await self.speech.stop()
        await self.stop_beat()
        self.fill_dot.bgcolor = REC
        self.fill_clock.value, self.fill_clock.color = "Toca REC para intentarlo otra vez", self.L.muted
        safe_update(self.fill_dot, self.fill_clock)
        if show:
            self.fill_result()

    def fill_result(self):
        L = self.L
        ch, texts = self.fill_ch, list(self.fill_texts)
        used = inspiration.words_used(ch["words"], " ".join(texts))
        secs = time.monotonic() - self.fill_t0
        stars = "★" * (len(used) + (1 if len(texts) >= 4 else 0)) + "☆" * (4 - len(used) - (1 if len(texts) >= 4 else 0))

        def save():
            sid = self.nb.create_song(f"Reto {time.strftime('%d/%m')}: {ch['lines'][0][:28].rstrip(',')}")
            self.nb.set_song(sid, tags="#reto #pista", beat=self.fill_beat)
            for t in ch["lines"] + texts:
                self.nb.add_bar(t, sid, "Verso")
            self.fill_texts = []
            self.go("song", song_id=sid)
        msg = ft.Column([
            self.txt(stars, 30, L.accent),
            self.txt(f"Palabras usadas: {len(used)} de 3" + (f" ({', '.join(used)})" if used else ""), 14),
            self.txt(f"Barras dichas: {len(texts)} en {fmt_time(secs)}", 14),
            self.txt("Guárdalo como canción para pulirlo: las líneas del reto quedan arriba y la base queda puesta. "
                     "Cuenta para tu racha.", 12, L.muted)], tight=True, spacing=8)
        self.dialog("¡Reto completado!" if texts else "No se escuchó nada", msg,
                    [("Otra vez", None)] + ([("Guardar como canción", save)] if texts else []))

    async def fill_leave(self):
        await self.fill_stop(show=False)
        self.go("home")

    # ================= freestyle =================
    def freestyle_view(self):
        L = self.L
        lst = beats.list_beats(self.data_dir)
        if self.fs_beat not in [p for _, p in lst]:
            self.fs_beat = lst[0][1] if lst else None
        self.fs_running = getattr(self, "fs_running", False)
        chips = ft.Row([self.chip(n[:26], p == self.fs_beat, lambda e, p=p: self.go("freestyle", fs_beat=p), True) for n, p in lst],
                       spacing=6, scroll=ft.ScrollMode.AUTO)
        c = discover.credits_for(self.fs_beat) if self.fs_beat else None
        credit = self.txt(f"«{c['title']}» de {c['artist']} · {discover.license_label(c['license'])}" if c else "", 11, L.muted)
        self.fs_lines = ft.ListView(spacing=6, expand=True, auto_scroll=True, padding=ft.Padding.symmetric(vertical=6, horizontal=18))
        self.fs_partial = self.txt("", 18, L.muted, "Hand", italic=True)
        self.fs_word = ft.Text("", size=30, font_family="Marker", color=L.accent)
        self.fs_clock = self.txt("Toca para empezar", 14, L.muted, "PoppinsMedium")
        self.fs_dot = ft.Container(width=52, height=52, border_radius=52, bgcolor=REC,
                                   animate=ft.Animation(700, ft.AnimationCurve.EASE_IN_OUT))
        rec = ft.Container(self.fs_dot, width=96, height=96, border_radius=96, border=ft.Border.all(4, L.text),
                           alignment=ft.Alignment.CENTER, on_click=lambda e: self.page.run_task(self.fs_toggle), ink=True)
        words_chip = self.chip("Palabras al azar", self.fs_words,
                               lambda e: (setattr(self, "fs_words", not self.fs_words), self.render()), True)
        top = self.header("Freestyle", back=lambda e: self.page.run_task(self.fs_leave),
                          actions=[ft.IconButton(ft.Icons.TUNE, icon_color=L.text, tooltip="Crear pista con Flow Music",
                                                 on_click=lambda e: self.beat_builder_sheet()),
                                   self.icon_btn("descubrir", lambda e: self.go("discover")),
                                   self.icon_btn("importar", lambda e: self.page.run_task(self.import_beat))])
        return ft.Column([
            top, ft.Container(chips, padding=ft.Padding.symmetric(vertical=0, horizontal=16)), ft.Container(credit, padding=ft.Padding.symmetric(vertical=2, horizontal=18)),
            ft.Container(ft.Column([self.fs_lines, ft.Container(self.fs_partial, padding=ft.Padding.symmetric(vertical=0, horizontal=18))], expand=True),
                         expand=True),
            ft.Row([words_chip, self.fs_word], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            self.txt("Usa audífonos: así el micrófono escucha tu voz y no la pista.", 12, L.muted, text_align=ft.TextAlign.CENTER),
            ft.Column([rec, self.fs_clock], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
            ft.Container(height=14)], spacing=8, expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)

    async def fs_toggle(self):
        await self.radio_pause()
        if self.fs_running:
            return await self.fs_stop()
        if not self.fs_beat:
            return self.snack("Importa o descubre una base primero")
        if not await self.speech.initialize():
            return self.snack("El reconocimiento de voz no está disponible")
        name = os.path.splitext(os.path.basename(self.fs_beat))[0]
        self.session_id = self.nb.start_session(name)
        self.fs_running, self.fs_t0 = True, time.monotonic()
        self.speech_target = "freestyle"
        bpm = bpm_of(self.fs_beat)
        every = 8 * 4  # palabra nueva cada 8 compases

        async def on_beat(n):
            if not self.fs_running:
                return
            self.fs_clock.value = f"REC  {fmt_time(time.monotonic() - self.fs_t0)}"
            self.fs_clock.color = REC
            self.fs_dot.bgcolor = "#3D0712" if n % 2 else REC
            if self.fs_words and (n - 1) % every == 0:
                self.fs_word.value = inspiration.random_word(self.fs_word.value)
            self.page.update()
        await self.play_beat(self.fs_beat, bpm, on_beat)
        await self.speech.listen(locale="es_ES", pause_for=4, listen_for=120)

    def fs_on_result(self, text, final):
        if not self.fs_running:
            return
        if final and text.strip():
            t = time.monotonic() - self.fs_t0
            self.nb.add_line(self.session_id, t, text)
            self.fs_lines.controls.append(ft.Text(spans=[ft.TextSpan(fmt_time(t) + "  ", ft.TextStyle(color=self.L.muted)),
                                                         ft.TextSpan(text)], font_family="Hand", size=18, color=self.L.text))
            self.fs_partial.value = ""
        else:
            self.fs_partial.value = text
        self.page.update()

    async def fs_stop(self, review=True):
        if not self.fs_running:
            return
        self.fs_running = False
        self.speech_target = None
        await self.speech.stop()
        await self.stop_beat()
        self.nb.end_session(self.session_id, time.monotonic() - self.fs_t0)
        if review:
            self.go("review", session_id=self.session_id)

    async def fs_leave(self):
        await self.fs_stop(review=False)
        self.go("home", tab=2)

    async def pick_audio(self, title="Elige una base", name=None):
        """Elige un audio del teléfono y lo copia a la app. Devuelve la ruta o None (y avisa si falla)."""
        try:
            files = await self.files.pick_files(dialog_title=title, file_type=ft.FilePickerFileType.ANY, with_data=True)
        except Exception as ex:
            self.snack(f"No se pudo abrir el selector: {ex}")
            return None
        if not files:
            return None
        f = files[0]
        ext = os.path.splitext(f.name or f.path or "")[1].lower()
        if ext and ext not in beats.AUDIO_EXTS:
            self.snack(f"«{f.name}» no parece un audio (mp3, wav, m4a…)")
            return None
        try:
            if f.path and os.path.exists(f.path):
                return beats.import_beat(self.data_dir, f.path, name)
            if getattr(f, "bytes", None):
                return beats.import_data(self.data_dir, f.bytes, f.name or "pista.mp3", name)
            self.snack("Android no entregó el archivo. Prueba elegirlo desde «Descargas» o «Archivos».")
        except Exception as ex:
            self.snack(f"No se pudo copiar la pista: {ex}")
        return None

    async def import_beat(self):
        path = await self.pick_audio()
        if path:
            self.fs_beat = path
            self.render()

    # ================= revisión =================
    def review_view(self):
        L = self.L
        s = self.nb.session(self.session_id)
        if not s:
            return self.home_view()
        lines = self.nb.lines(s.id)

        def edit(line):
            bar = type("B", (), {"id": line.id, "text": line.text})()
            self.bar_sheet(bar, f"Línea en {fmt_time(line.t)}",
                           extra=lambda f: [ft.TextButton(content=self.txt("Enviar a Ideas", 14, L.accent),
                                                          on_click=lambda e: (self.page.pop_dialog(), self.nb.add_bar(f.value),
                                                                              self.snack("Enviada a Ideas")))],
                           on_save=lambda v: (self.nb.update_line(line.id, v), self.render()),
                           on_delete=lambda: (self.nb.delete_line(line.id), self.render()))
        rows = []
        for l in lines:
            r = self.bar_row(type("B", (), {"id": l.id, "text": l.text})(), lambda b, l=l: edit(l))
            r.content.controls.insert(0, self.txt(fmt_time(l.t), 11, L.muted, "Mono"))
            rows.append(r)

        def to_ideas(e):
            for l in lines:
                self.nb.add_bar(l.text)
            self.snack(f"{len(lines)} líneas en Ideas")

        def to_song(e):
            sid = self.nb.create_song(f"Freestyle {time.strftime('%d/%m', time.localtime(s.created_at))}")
            for l in lines:
                self.nb.add_bar(l.text, sid, "Verso")
            self.go("song", song_id=sid)
        delete = self.icon_btn("mas", lambda e: self.dialog("¿Borrar este freestyle?", self.txt(s.beat, 14, L.muted), [
            ("Cancelar", None), ("Borrar", lambda: (self.nb.delete_session(s.id), self.go("home", tab=2)))]))
        body = ft.ListView(rows or [ft.Container(self.txt("No se transcribió nada.\nPrueba hablar más cerca del micrófono.", 14,
                                                         L.muted, text_align=ft.TextAlign.CENTER), padding=30)],
                           spacing=8, padding=ft.Padding.symmetric(vertical=6, horizontal=16), expand=True)
        acts = ft.Container(ft.Row([self.button("Todo a Ideas", to_ideas, primary=False, expand=True),
                                    self.button("Nueva canción", to_song, expand=True)], spacing=10),
                            padding=ft.Padding.all(14), visible=bool(lines))
        return ft.Column([self.header(f"Revisión · {s.beat}", back=lambda e: self.go("home", tab=2), actions=[delete]), body, acts],
                         spacing=0, expand=True)

    # ================= descubrir bases =================
    def discover_view(self):
        L, st = self.L, self.discover_state
        q = ft.TextField(value=st["query"], hint_text="Buscar: oscuro, piano, 90s…", expand=True, border_radius=18, filled=True,
                         fill_color=W(.9, L.surface), border_color=L.line, focused_border_color=L.accent,
                         text_style=ft.TextStyle(size=14, color=L.text), content_padding=ft.Padding.symmetric(vertical=12, horizontal=14))

        def new_search(e=None):
            st.update(query=q.value or "", results=[], page=1)
            self.render()
            self.run_search()
        q.on_submit = new_search

        def setv(k, v):
            st[k] = v
            new_search()
        styles = ft.Row([self.chip(s, st["style"] == s, lambda e, s=s: setv("style", s), True) for s in discover.STYLES],
                        spacing=6, scroll=ft.ScrollMode.AUTO)
        srcs = ft.Row([self.chip(s, st["source"] == s, lambda e, s=s: setv("source", s), True) for s in ("Openverse", "Jamendo")] +
                      [self.chip("Solo para publicar", st["publish"], lambda e: setv("publish", not st["publish"]), True)],
                      spacing=6, scroll=ft.ScrollMode.AUTO)
        self.d_status = self.txt(st["status"], 12, L.muted)
        self.d_list = ft.ListView(spacing=10, padding=ft.Padding.symmetric(vertical=6, horizontal=16), expand=True)
        self.fill_discover()
        if not st["results"] and not st["status"]:
            self.run_search()
        return ft.Column([
            self.header("Descubrir bases", back=lambda e: self.page.run_task(self.leave_discover)),
            ft.Container(ft.Row([q, self.round_btn("buscar", new_search, 46)], spacing=8), padding=ft.Padding.symmetric(vertical=0, horizontal=16)),
            ft.Container(styles, padding=ft.Padding.symmetric(vertical=0, horizontal=16)), ft.Container(srcs, padding=ft.Padding.symmetric(vertical=0, horizontal=16)),
            ft.Container(self.d_status, padding=ft.Padding.symmetric(vertical=0, horizontal=18)), self.d_list,
            ft.Container(self.txt("Bases con licencia Creative Commons: se guarda autor y licencia para darle crédito.", 11,
                                  L.muted, text_align=ft.TextAlign.CENTER), padding=ft.Padding.symmetric(vertical=6, horizontal=16))],
            spacing=8, expand=True)

    async def leave_discover(self):
        await self.take_audio.pause()
        self.go("freestyle")

    def run_search(self):
        st = self.discover_state
        st["status"] = f"Buscando en {st['source']}…"

        def done(res, err):
            st["status"] = err or (f"{len(st['results']) + len(res)} bases" if (st["results"] or res)
                                   else "Sin resultados: prueba otro estilo o fuente")
            st["results"] += res
            if err and "Jamendo" in err:
                self.open_settings()
            if self.screen == "discover":
                self.d_status.value = st["status"]
                self.fill_discover()
                self.page.update()
        self.nb.count_request(st["source"])
        discover.search(st["source"], st["style"], st["query"], self.nb.get_setting("jamendo_client_id"), st["publish"],
                        st["page"], done)

    def fill_discover(self):
        L, st = self.L, self.discover_state
        folder = beats.user_dir(self.data_dir)
        items = []
        for t in st["results"]:
            have = os.path.exists(os.path.join(folder, discover.safe_name(t) + ".mp3"))
            pub = ft.Container(self.txt("sirve para publicar" if t["publish_ok"] else "solo uso personal", 10,
                                        "#141414", "PoppinsSemi"), bgcolor="#9CCC65" if t["publish_ok"] else "#F5A623",
                               border_radius=8, padding=ft.Padding.symmetric(vertical=2, horizontal=8))
            dl_btn = self.button("Descargada" if have else "Descargar", None, primary=not have, height=38, expand=True)
            if not have:
                dl_btn.on_click = lambda e, t=t, b=dl_btn: self.download_beat(t, b)

            async def preview(e, t=t):
                self.take_audio.src = t["stream"]
                self.take_audio.update()
                await self.take_audio.play()
            dur = fmt_time(t["duration"]) if t["duration"] else "—"
            items.append(self.card(ft.Column([
                self.txt(t["title"], 15, font="PoppinsSemi", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ft.Row([self.txt(f"{t['artist']} · {dur} · {discover.license_label(t['license'])}", 12, L.muted, expand=True,
                                 max_lines=1, overflow=ft.TextOverflow.ELLIPSIS), pub]),
                self.txt(t["source"], 11, L.muted),
                ft.Row([self.button("Escuchar", preview, primary=False, height=38, icon="play", expand=True), dl_btn], spacing=8)],
                spacing=6), padding=14))
        if st["results"]:
            def more(e):
                st["page"] += 1
                self.run_search()
            items.append(ft.TextButton(content=self.txt("Más resultados", 14, L.accent, "PoppinsSemi"), on_click=more))
        self.d_list.controls = items

    def download_beat(self, t, btn):
        btn.content.controls[-1].value = "Bajando… 0%"
        btn.update()

        def progress(p):
            btn.content.controls[-1].value = f"Bajando… {int(p * 100)}%"
            btn.update()

        def done(path, err):
            btn.content.controls[-1].value = "Reintentar" if err else "Descargada"
            self.d_status.value = f"No se pudo descargar: {err}" if err else "Lista: ya aparece en Freestyle y en las canciones"
            self.page.update()
        discover.download(t, beats.user_dir(self.data_dir), done, progress)

    # ================= teleprompter =================
    def prompter_view(self):
        L = self.L
        song = self.nb.song(self.song_id)
        self.p_rows = []
        items = []
        current = None
        for b in self.nb.bars(song.id):
            if b.section != current:
                current = b.section
                items.append(self.marker(current or "", 18))
            t = ft.Text(spans=self.rich(b.text), size=28, font_family="Hand", color=L.text, opacity=.45,
                        animate_opacity=200)
            self.p_rows.append(t)
            items.append(t)
        items.append(ft.Container(height=300))
        self.p_list = ft.ListView(items, spacing=14, padding=ft.Padding.symmetric(vertical=10, horizontal=22), expand=True)
        beat = os.path.splitext(os.path.basename(song.beat))[0] if song.beat else "sin base (solo voz)"
        self.p_status = self.txt(f"{beat} · {song.bpm} BPM · una barra por compás", 13, L.muted, text_align=ft.TextAlign.CENTER)
        self.p_dot = ft.Container(width=52, height=52, border_radius=52, bgcolor=REC, animate=ft.Animation(500))
        rec = ft.Container(self.p_dot, width=96, height=96, border_radius=96, border=ft.Border.all(4, L.text),
                           alignment=ft.Alignment.CENTER, on_click=lambda e: self.page.run_task(self.p_toggle), ink=True)
        self.p_running = False
        return ft.Column([self.header(f"Grabar · {song.title}", back=lambda e: self.page.run_task(self.p_leave)), self.p_list,
                          self.p_status, ft.Container(rec, padding=ft.Padding.only(bottom=18))],
                         spacing=8, expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)

    async def p_toggle(self):
        await self.radio_pause()
        if self.p_running:
            return await self.p_stop()
        song = self.nb.song(self.song_id)
        self.p_running, self.p_line = True, -1
        self.p_path = os.path.join(self.takes_dir(), f"toma_{song.id}_{int(time.time())}.m4a")
        self.p_recording = await self.start_recording(self.p_path)
        self.p_t0 = time.monotonic()

        async def on_beat(n):
            if not self.p_running:
                return
            self.p_dot.bgcolor = "#3D0712" if n % 2 else REC
            if n <= 4:
                self.p_status.value = "Cuenta: " + " ".join(str(i) for i in range(1, n + 1)) if n < 4 else "¡Ahora!"
                self.p_status.color = L.accent
                self.page.update()
                if n < 4:
                    return
            if n % 4 == 0:
                self.p_line += 1
                for i, r in enumerate(self.p_rows):
                    r.opacity = 1 if i == self.p_line else .45
                if self.p_line < len(self.p_rows):
                    self.p_status.value = f"Barra {self.p_line + 1} de {len(self.p_rows)}" + ("  ·  REC" if self.p_recording else "")
                    await self.p_list.scroll_to(offset=max(0, self.p_line * 52 - 80), duration=300)
                else:
                    self.page.update()
                    return await self.p_stop()
            self.page.update()
        L = self.L
        if song.beat:
            await self.play_beat(song.beat, song.bpm, on_beat)
        else:
            self.metronome_task = asyncio.create_task(self.metronome(song.bpm, on_beat))

    async def p_stop(self, save=True):
        if not self.p_running:
            return
        self.p_running = False
        await self.stop_beat()
        if self.metronome_task:
            self.metronome_task.cancel()
        if self.p_recording:
            path = await self.recorder.stop_recording()
            dur = time.monotonic() - self.p_t0
            if save and path:
                n = len(self.nb.takes(self.song_id)) + 1
                self.nb.add_take(path, dur, self.song_id, "", f"Toma {n}")
                self.p_status.value = f"Toma {n} guardada ({fmt_time(dur)})"
        else:
            self.p_status.value = "Listo"
        self.p_status.color = self.L.muted
        self.page.update()

    async def p_leave(self):
        await self.p_stop()
        self.go("song")

    # ================= radio de inspiración =================
    def radio_tracks(self):
        """Bases para escuchar: incluidas, descargadas e importadas, con su crédito si lo tienen."""
        out = []
        for name, path in beats.list_beats(self.data_dir):
            c = discover.credits_for(path)
            out.append({"title": c["title"] if c else name, "artist": c["artist"] if c else "CompásZero", "path": path})
        return out

    def radio_state(self, e):
        # al terminar una pista pasa sola a la siguiente
        if getattr(e.state, "value", str(e.state)) in ("completed", "AudioState.COMPLETED") and self.radio["playing"]:
            self.page.run_task(self.radio_next)

    async def radio_play(self, i=None, shuffle=False):
        import random
        await self.stop_beat()
        if shuffle or not self.radio["queue"]:
            q = self.radio_tracks()
            random.shuffle(q)
            self.radio["queue"], self.radio["i"] = q, 0
        if i is not None:
            self.radio["i"] = i
        if not self.radio["queue"]:
            return self.snack("No hay bases: descarga o importa algunas")
        t = self.radio["queue"][self.radio["i"] % len(self.radio["queue"])]
        self.radio_audio.src = t["path"]
        self.radio_audio.update()
        await self.radio_audio.play()
        self.radio.update(playing=True, paused=False)
        self.render()

    async def radio_next(self):
        if self.radio["queue"]:
            self.radio["i"] = (self.radio["i"] + 1) % len(self.radio["queue"])
            await self.radio_play()

    async def radio_toggle(self):
        if not self.radio["playing"]:
            return await self.radio_play(shuffle=True)
        if self.radio["paused"]:
            await self.radio_audio.resume()
            self.radio["paused"] = False
        else:
            await self.radio_audio.pause()
            self.radio["paused"] = True
        self.render()

    async def radio_pause(self):
        if self.radio["playing"] and not self.radio["paused"]:
            await self.radio_audio.pause()
            self.radio["paused"] = True

    async def radio_close(self):
        await self.radio_audio.pause()
        self.radio.update(playing=False, paused=False)
        self.render()

    def radio_bar(self):
        """Mini reproductor arriba de cualquier pantalla mientras suena el radio."""
        L = self.L
        r = self.radio
        if not r["playing"] or not r["queue"]:
            return ft.Container(height=0)
        t = r["queue"][r["i"] % len(r["queue"])]
        return ft.Container(ft.Row([
            ft.Image(src=L.icon("descubrir"), width=22, height=22),
            ft.Column([self.txt(t["title"], 13, font="PoppinsSemi", max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                       self.txt(t["artist"], 10, L.muted, max_lines=1)], spacing=0, expand=True),
            ft.Container(ft.Image(src=L.icon("play" if r["paused"] else "stop"), width=24, height=24), padding=6,
                         on_click=lambda e: self.page.run_task(self.radio_toggle), ink=True, border_radius=20),
            ft.Container(ft.Image(src=L.icon("enviar"), width=22, height=22), padding=6,
                         on_click=lambda e: self.page.run_task(self.radio_next), ink=True, border_radius=20),
            ft.Container(self.txt("✕", 16, L.muted), padding=6, on_click=lambda e: self.page.run_task(self.radio_close),
                         ink=True, border_radius=20)], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            margin=ft.Margin.only(left=12, right=12, top=6), padding=ft.Padding.symmetric(vertical=6, horizontal=12),
            border_radius=20, bgcolor=W(.95, L.surface2), border=ft.Border.all(1, W(.5, L.accent)),
            on_click=lambda e: self.radio_sheet())

    def radio_button(self):
        """Botón flotante (vinilo) para abrir el radio desde cualquier pantalla."""
        L = self.L
        if self.screen in ("freestyle", "prompter"):
            return ft.Container(width=0, height=0)
        spinning = self.radio["playing"] and not self.radio["paused"]
        return ft.Container(
            ft.Image(src=L.icon("descubrir"), width=26, height=26), width=46, height=46, border_radius=46,
            bgcolor=W(.92, L.surface2), border=ft.Border.all(1.5, L.accent if spinning else L.line),
            alignment=ft.Alignment.CENTER, on_click=lambda e: self.radio_sheet(), ink=True, left=12, bottom=290,
            shadow=ft.BoxShadow(blur_radius=14, spread_radius=-4, color=W(.5, "#000000"), offset=ft.Offset(0, 4)),
            tooltip="Escuchar bases")

    def radio_sheet(self):
        L = self.L
        tracks = self.radio_tracks()

        def play(i):
            async def go():
                self.page.pop_dialog()
                self.radio["queue"] = tracks
                await self.radio_play(i)
            self.page.run_task(go)

        def shuffle(e):
            async def go():
                self.page.pop_dialog()
                await self.radio_play(shuffle=True)
            self.page.run_task(go)

        async def hhgroups(e):
            await ft.UrlLauncher().launch_url("https://www.hhgroups.com/")
        rows = []
        for i, t in enumerate(tracks):
            cur = self.radio["playing"] and self.radio["queue"] and self.radio["queue"][self.radio["i"] % len(self.radio["queue"])]["path"] == t["path"]
            rows.append(ft.Container(ft.Row([
                ft.Image(src=L.icon("play"), width=24, height=24),
                ft.Column([self.txt(t["title"], 14, L.accent if cur else L.text, "PoppinsSemi", max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS), self.txt(t["artist"], 11, L.muted)],
                          spacing=0, expand=True)], spacing=12), padding=ft.Padding.symmetric(vertical=8, horizontal=8),
                border_radius=12, ink=True, on_click=lambda e, i=i: play(i)))
        self.sheet(ft.Column([
            ft.Row([ft.Image(src=L.icon("descubrir"), width=28, height=28), self.txt("Escuchar para inspirarte", 19, font="PoppinsSemi")],
                   spacing=10),
            self.txt("Suena mientras escribes en cualquier pantalla. Se pausa sola al grabar o al usar la base de una canción.",
                     12, L.muted),
            ft.Row([self.button("Aleatorio", shuffle, expand=True, height=44, icon="play"),
                    self.button("Buscar más", lambda e: (self.page.pop_dialog(), self.go("discover")), primary=False,
                                expand=True, height=44)], spacing=8),
            *rows,
            ft.TextButton(content=self.txt("Abrir HHGroups en el navegador", 13, L.accent), on_click=hhgroups),
            ft.TextButton(content=self.txt("Crear mi propia pista con Flow Music ›", 13, L.accent),
                          on_click=lambda e: (self.page.pop_dialog(), self.beat_builder_sheet())),
            self.txt("Lo que descargues de otros sitios lo agregas en Freestyle, con el botón Importar.", 11, L.muted)],
            spacing=8, tight=True))

    # ================= aprende: rimas y métrica =================
    def guide_view(self):
        L = self.L
        cards = [ft.Container(ft.Column([
            self.marker("Aprende", 26),
            self.txt("Tipos de rima, métrica y cómo escribir pensando en el beat. Cada lección trae ejemplos y algunas un "
                     "laboratorio para practicar con tus propias palabras.", 13, L.muted)], spacing=4),
            padding=ft.Padding.only(left=4, top=4, right=4, bottom=8))]
        for i, les in enumerate(guide.LESSONS):
            num = ft.Container(self.txt(str(i + 1), 15, L.on_accent, "PoppinsBold"), width=34, height=34, border_radius=34,
                               bgcolor=L.accent, alignment=ft.Alignment.CENTER)
            lab = ft.Container(self.txt("laboratorio", 10, L.accent, "PoppinsSemi"), border_radius=8, bgcolor=W(.14, L.accent),
                               padding=ft.Padding.symmetric(vertical=2, horizontal=8), visible=bool(les["tool"]))
            cards.append(self.card(ft.Row([num, ft.Column([self.txt(les["title"], 16, font="PoppinsSemi"),
                                                           ft.Row([self.txt(les["subtitle"], 12, L.muted), lab], spacing=8)],
                                                          spacing=2, expand=True)], spacing=14),
                                   on_click=lambda e, i=i: self.go("lesson", lesson=i), padding=14))
        return ft.Column([self.header("Rimas y métrica", back=lambda e: self.go("home")),
                          ft.ListView(cards, spacing=10, padding=ft.Padding.only(left=16, top=4, right=16, bottom=20), expand=True)],
                         spacing=0, expand=True)

    def example_line(self, ex):
        L = self.L
        spans = self.rich(ex)
        return ft.Container(ft.Text(spans=spans, font_family="Hand", size=18, color=L.text),
                            padding=ft.Padding.symmetric(vertical=10, horizontal=14), border_radius=14,
                            bgcolor=W(.9, L.surface2), border=ft.Border.all(1, W(.6, L.line)))

    def lesson_view(self):
        L = self.L
        i = self.lesson or 0
        les = guide.LESSONS[i]
        body = [self.marker(les["title"], 26), self.txt(les["subtitle"], 14, L.muted)]
        body += [self.txt(p, 15, L.text) for p in les["body"]]
        body.append(self.marker("Ejemplos", 18))
        body += [self.example_line(ex) for ex in les["examples"]]
        if les["tool"] == "rima":
            body += [self.marker("Laboratorio", 18), self.rhyme_lab()]
        elif les["tool"] == "metrica":
            body += [self.marker("Laboratorio", 18), self.meter_lab()]
        nav = []
        if i > 0:
            nav.append(self.button("Anterior", lambda e: self.go("lesson", lesson=i - 1), primary=False, expand=True, height=44))
        if i + 1 < len(guide.LESSONS):
            nav.append(self.button("Siguiente", lambda e: self.go("lesson", lesson=i + 1), expand=True, height=44))
        body.append(ft.Container(ft.Row(nav, spacing=10), padding=ft.Padding.only(top=10)))
        return ft.Column([self.header(f"Lección {i + 1} de {len(guide.LESSONS)}", back=lambda e: self.go("guide")),
                          ft.ListView(body, spacing=12, padding=ft.Padding.only(left=20, top=4, right=20, bottom=24), expand=True)],
                         spacing=0, expand=True)

    def rhyme_lab(self):
        """Escribe una palabra: muestra su tónica, tipo de acento y rimas de cada tipo."""
        L = self.L
        out = ft.Column(spacing=10)
        f = self.field("Escribe una palabra", "camino")

        def run(e=None):
            w = last_word(f.value or "")
            out.controls.clear()
            info = stress_info(w) if w else None
            if not info:
                out.controls.append(self.txt("Escribe una palabra con vocales.", 13, L.muted))
            else:
                idx, kind, lw = info
                out.controls.append(ft.Text(spans=[ft.TextSpan(lw[:idx]),
                                                   ft.TextSpan(lw[idx], ft.TextStyle(color=L.accent, weight=ft.FontWeight.BOLD,
                                                                                     size=26)),
                                                   ft.TextSpan(lw[idx + 1:])], size=22, font_family="Mono", color=L.text))
                out.controls.append(self.txt(f"Vocal tónica resaltada · palabra {kind} · rima desde «{lw[idx:]}»", 12, L.muted))
                for k, name in TYPES.items():
                    found = self.rhymes.find(w, k, 14)
                    out.controls.append(ft.Column([
                        self.txt(name, 13, L.accent, "PoppinsSemi"),
                        ft.Row([self.rhyme_word(x) for x in found] or
                               [self.txt("sin resultados", 12, L.muted)], wrap=True, spacing=6, run_spacing=6)], spacing=4))
            safe_update(out)
        f.on_change = run
        run()
        return self.card(ft.Column([f, out], spacing=12), padding=14)

    def meter_lab(self):
        """Escribe una barra: sílabas, sinalefas, acento final y cuánto ocupa en el compás."""
        L = self.L
        out = ft.Column(spacing=8)
        f = self.field("Escribe una barra", "Antes del beat, nace la idea", mono=True)

        def run(e=None):
            t = f.value or ""
            out.controls.clear()
            if t.strip():
                spans = []
                for w, joins in sinalefas(t):
                    spans.append(ft.TextSpan(w))
                    spans.append(ft.TextSpan("_" if joins else " ", ft.TextStyle(color=L.accent, weight=ft.FontWeight.BOLD)))
                out.controls.append(ft.Text(spans=spans, font_family="Mono", size=17, color=L.text))
                n, sung = count_line(t), count_line_sung(t)
                lw = last_word(t)
                info = stress_info(lw) if lw else None
                stats = [("Sílabas", str(n)), ("Al rapear", str(sung)), ("Final", info[1] if info else "—")]
                out.controls.append(ft.Row([ft.Container(ft.Column([self.txt(v, 20, L.accent, "PoppinsBold"),
                                                                     self.txt(k, 11, L.muted)], spacing=0,
                                                                    horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                                                         expand=True, padding=10, border_radius=14, bgcolor=W(.9, L.surface2))
                                            for k, v in stats], spacing=8))
                fit = ("cabe cómoda en corcheas (≤ 8)" if sung <= 8 else
                       "cabe en semicorcheas (≤ 16)" if sung <= 16 else "más de 16: necesitas doble tiempo o dividirla en 2 barras")
                out.controls.append(self.txt(f"_ = sinalefa · En un compás de 4/4: {fit}.", 12, L.muted))
            safe_update(out)
        f.on_change = run
        run()
        return self.card(ft.Column([f, out], spacing=12), padding=14)

    def check_quota(self):
        """Consulta el saldo de Openverse (real) y valida Jamendo (con conteo propio)."""
        L = self.L
        ov = self.txt("Openverse: consultando…", 14)
        jm = self.txt("Jamendo: consultando…", 14)
        jd, jmon = self.nb.requests_used("Jamendo")
        od, _ = self.nb.requests_used("Openverse")

        def ov_done(r, err):
            ov.value = (f"Openverse: {r['day']} de {r['day_limit']} búsquedas disponibles hoy "
                        f"({r['minute']} en este minuto). Hoy hiciste {od}." if r else f"Openverse: {err}")
            safe_update(ov)

        def jm_done(r, err):
            if r:
                jm.value = (f"Jamendo: tu clave funciona. Jamendo no informa el saldo exacto; hoy hiciste {jd} búsquedas "
                            f"y {jmon} este mes (el plan gratis permite aprox. 35.000 al mes).")
            else:
                jm.value = f"Jamendo: {err}"
            safe_update(jm)
        self.dialog("Consultas disponibles", ft.Column([ov, jm], tight=True, spacing=12), [("Cerrar", None)])
        discover.quota("Openverse", "", ov_done)
        discover.quota("Jamendo", self.nb.get_setting("jamendo_client_id"), jm_done)

    # ================= recordatorio diario =================
    REMINDER_HOURS = [8, 12, 16, 19, 21, 23]

    async def schedule_reminders(self, ask=False):
        """Programa los avisos de los próximos 14 días (cada uno con su frase y su pista)."""
        if not self.reminder:
            return False
        try:
            if self.nb.get_setting("reminder_on") != "1":
                await self.reminder.cancel_all()
                return True
            if ask and not await self.reminder.request_permission():
                self.snack("Activa las notificaciones de CompásZero en los ajustes del teléfono")
                return False
            hour = int(self.nb.get_setting("reminder_hour", "19"))
            await self.reminder.schedule(inspiration.reminder_items(datetime.date.today(), hour))
            return True
        except Exception as ex:
            self.snack(f"Recordatorio: {ex}")
            return False

    async def test_reminder(self):
        if not self.reminder:
            return self.snack("Los avisos funcionan en el teléfono (Android)")
        if not await self.reminder.request_permission():
            return self.snack("Activa las notificaciones de CompásZero en los ajustes del teléfono")
        ch = inspiration.daily_fill()
        await self.reminder.schedule([{"at": int((time.time() + 10) * 1000), "title": f"Reto del día · usa: {', '.join(ch['words'])}",
                                       "body": f"«{ch['lines'][0]} {ch['lines'][1]}»"}])
        self.snack("En 10 segundos te llega un aviso de prueba (puedes cerrar la app)")
        await asyncio.sleep(12)
        await self.schedule_reminders()

    def reminder_settings(self):
        L = self.L
        on = self.nb.get_setting("reminder_on") == "1"
        hour = int(self.nb.get_setting("reminder_hour", "19"))

        def toggle(e):
            self.nb.set_setting("reminder_on", "1" if e.control.value else "0")
            self.page.run_task(self.schedule_reminders, True)
            hours.visible = e.control.value
            safe_update(hours)

        def set_hour(h):
            self.nb.set_setting("reminder_hour", str(h))
            hours.controls[1].controls = chips(h)
            safe_update(hours)
            self.page.run_task(self.schedule_reminders)

        def chips(cur):
            return [self.chip(f"{h}:00", h == cur, lambda e, h=h: set_hour(h), True) for h in self.REMINDER_HOURS]
        hours = ft.Column([self.txt("Hora del aviso", 13, L.muted),
                           ft.Row(chips(hour), wrap=True, spacing=6, run_spacing=6),
                           ft.TextButton(content=self.txt("Enviar aviso de prueba", 13, L.accent, "PoppinsSemi"),
                                         on_click=lambda e: self.page.run_task(self.test_reminder))],
                          spacing=6, visible=on)
        return ft.Column([
            ft.Row([ft.Column([self.txt("Recordatorio diario", 15, font="PoppinsMedium"),
                               self.txt("Te llega la frase del reto, sus 3 palabras y la pista del día", 11, L.muted)],
                              spacing=0, expand=True),
                    ft.Switch(value=on, active_color=L.accent, on_change=toggle)]),
            hours], spacing=6)

    # ================= Musa (IA) =================
    MUSE_GRADIENT = ["#FFE27A", "#FF7AD9", "#7AE7FF"]

    def muse_icon(self, on_click, size=26):
        """Destello de la IA: brillo con degradado que late y gira un poco, con halo."""
        icon = ft.ShaderMask(content=ft.Icon(ft.Icons.AUTO_AWESOME, size=size, color="#FFFFFF"),
                             shader=ft.LinearGradient(colors=self.MUSE_GRADIENT, begin=ft.Alignment.TOP_LEFT,
                                                      end=ft.Alignment.BOTTOM_RIGHT),
                             blend_mode=ft.BlendMode.SRC_IN)
        glow = ft.Container(icon, padding=10, border_radius=40, on_click=on_click, ink=True, tooltip="Musa (IA)",
                            scale=1.0, rotate=0, animate_scale=ft.Animation(900, ft.AnimationCurve.EASE_IN_OUT),
                            animate_rotation=ft.Animation(900, ft.AnimationCurve.EASE_IN_OUT),
                            animate=ft.Animation(900, ft.AnimationCurve.EASE_IN_OUT),
                            shadow=ft.BoxShadow(blur_radius=8, spread_radius=-6, color=W(.0, "#FFB8E8")))

        async def pulse():
            on = False
            await asyncio.sleep(.3)
            while True:
                try:
                    if glow.page is None:
                        break
                except RuntimeError:
                    break
                on = not on
                glow.scale = 1.18 if on else .94
                glow.rotate = .18 if on else -.06
                glow.shadow = ft.BoxShadow(blur_radius=22 if on else 8, spread_radius=-4 if on else -8,
                                           color=W(.75 if on else .25, "#FF9BE3"))
                safe_update(glow)
                await asyncio.sleep(.9 if on else 1.3)
        self.page.run_task(pulse)
        return glow

    # ---------- varita de Musa: arrastrar el destello hasta un verso ----------
    def muse_wand(self, song):
        L = self.L
        self.wand_armed = False

        def tap(e):
            if not self.nb.bars(song.id):
                return self.muse_sheet(song)
            self.wand_armed = not self.wand_armed
            if self.wand_armed:
                self.snack("Varita lista: toca un verso (o arrastra el destello hasta él)",
                           action="Musa general", on_action=lambda e: (setattr(self, "wand_armed", False), self.muse_sheet(song)))
        feedback = ft.Container(ft.ShaderMask(content=ft.Icon(ft.Icons.AUTO_FIX_HIGH, size=40, color="#FFFFFF"),
                                              shader=ft.LinearGradient(colors=self.MUSE_GRADIENT), blend_mode=ft.BlendMode.SRC_IN),
                                padding=8, border_radius=40, bgcolor=W(.35, "#000000"),
                                shadow=ft.BoxShadow(blur_radius=26, spread_radius=2, color=W(.7, "#FF9BE3")))
        return ft.Draggable(group="musa", content=self.muse_icon(tap),
                            content_when_dragging=ft.Container(ft.Icon(ft.Icons.AUTO_AWESOME, size=26, color=W(.3, L.muted)), padding=10),
                            content_feedback=feedback)

    def wand_target(self, song, bar, row):
        L = self.L
        box = ft.Container(row, border_radius=18, animate=ft.Animation(180, ft.AnimationCurve.EASE_OUT),
                           animate_scale=ft.Animation(180, ft.AnimationCurve.EASE_OUT), scale=1.0)

        def glow(on):
            box.scale = 1.03 if on else 1.0
            box.shadow = ft.BoxShadow(blur_radius=24, spread_radius=1, color=W(.65, "#FF9BE3")) if on else None
            box.border = ft.Border.all(2, "#FF9BE3") if on else None
            safe_update(box)

        def accept(e):
            glow(False)
            self.wand_armed = False
            self.wand_menu(song, bar)
        return ft.DragTarget(group="musa", content=box, on_will_accept=lambda e: glow(True),
                             on_leave=lambda e: glow(False), on_accept=accept)

    WAND_ACTIONS = [  # (modo, título, explicación, acción con el resultado)
        ("seguir", "Continuar desde aquí", "Barras que siguen a este verso", "insert"),
        ("entre", "Entrelínea", "Una barra que va entre este verso y el siguiente", "insert"),
        ("multi", "Multisilábicas", "Barras que rimen multisilábico con este final", "insert"),
        ("punch", "Punchline", "Un remate fuerte para cerrar aquí", "insert"),
        ("juego", "Juego de palabras", "Calambur, doble sentido, paronomasia…", "insert"),
        ("interna", "Más rima interna", "Este mismo verso con más rimas dentro", "replace"),
        ("reescribir", "Reescribir", "Mejorar este verso sin cambiar la idea", "replace"),
    ]

    def wand_menu(self, song, bar):
        L = self.L
        icons = {"seguir": ft.Icons.EAST, "entre": ft.Icons.VERTICAL_ALIGN_CENTER, "multi": ft.Icons.LIBRARY_MUSIC,
                 "punch": ft.Icons.BOLT, "juego": ft.Icons.EXTENSION, "interna": ft.Icons.GRAIN, "reescribir": ft.Icons.AUTO_FIX_HIGH}

        def pick(mode, how):
            self.page.pop_dialog()
            self.muse_sheet(song, mode=mode, target=bar, how=how)
        rows = [ft.Container(ft.Row([
            ft.Container(ft.Icon(icons[m], size=20, color=L.accent), width=38, height=38, border_radius=19,
                         bgcolor=W(.12, L.accent), alignment=ft.Alignment.CENTER),
            ft.Column([self.txt(t, 15, font="PoppinsSemi"), self.txt(d, 11, L.muted)], spacing=0, expand=True)],
            spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(vertical=8, horizontal=6), border_radius=14, ink=True,
            on_click=lambda e, m=m, h=h: pick(m, h)) for m, t, d, h in self.WAND_ACTIONS]
        self.sheet(ft.Column([
            ft.Row([self.muse_icon(None, 26), self.txt("¿Qué hacemos con este verso?", 17, font="PoppinsSemi", expand=True)],
                   spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Container(self.rich_text(markup.plain(bar.text), 19), padding=12, border_radius=14,
                         bgcolor=W(.06, L.accent), border=ft.Border.all(1, W(.35, L.accent))),
            *rows,
            ft.TextButton(content=self.txt("Editar el verso yo mismo", 13, L.muted, "PoppinsSemi"),
                          on_click=lambda e: (self.page.pop_dialog(), self.edit_bar(bar)))], spacing=4, tight=True,
            scroll=ft.ScrollMode.AUTO))

    def muse_sheet(self, song, mode=None, target=None, how="insert"):
        L = self.L
        all_bars = [b for b in self.nb.bars(song.id) if not b.text.strip().startswith("~")]
        after = ""
        if target is not None:
            idx = next((i for i, b in enumerate(all_bars) if b.id == target.id), len(all_bars) - 1)
            after = markup.plain(all_bars[idx + 1].text) if idx + 1 < len(all_bars) else ""
            all_bars = all_bars[:idx + 1]
        bars = [markup.plain(b.text) for b in all_bars]
        st = {"mode": mode or ("seguir" if bars else "ideas"), "busy": False, "anchor": target.id if target else None}
        focus = self.field("Barra elegida", markup.plain(target.text) if target else (bars[-1] if bars else ""))
        theme = self.field("Tema", song.tags or song.title)
        extra = self.field("Indicaciones (opcional)", hint="Ej.: más oscuro, que rime en a-o, doble sentido con «calle»")
        modes = ft.Row(spacing=6, wrap=True, run_spacing=6)
        status = self.txt("", 12, L.muted)
        results = ft.Column(spacing=8)
        ring = ft.ProgressRing(width=18, height=18, stroke_width=2, color=L.accent, visible=False)
        live = ft.Text("", size=19, font_family="Hand", color=L.accent)
        live_box = ft.Container(live, bgcolor=W(.06, L.accent), border_radius=14, padding=12, visible=False,
                                border=ft.Border.all(1, W(.35, L.accent)))
        stop_btn = ft.TextButton(content=self.txt("Detener", 13, REC, "PoppinsSemi"), visible=False,
                                 on_click=lambda e: st.update(cancel=True))

        def draw_modes():
            modes.controls = [self.chip(MODES[k][0], st["mode"] == k, lambda e, k=k: set_mode(k), small=True) for k in MODES]
            focus.visible = st["mode"] in ("multi", "interna", "entre", "reescribir") or target is not None
            theme.visible = st["mode"] == "ideas"

        def set_mode(k):
            st["mode"] = k
            draw_modes()
            safe_update(modes, focus, theme)

        st["sel"] = []  # [(línea, marcado, refrescar)]
        sel_btn = ft.Container()
        is_replace = lambda: target is not None and st["mode"] in ("interna", "reescribir")

        def insert(line):
            if is_replace():
                self.nb.update_bar(target.id, line)
            elif st["anchor"] is not None:
                st["anchor"] = self.nb.add_bar(line, song.id, after_id=st["anchor"])  # encadena en orden
            else:
                self.nb.add_bar(line, song.id, self.section)

        def draw_footer():
            n = sum(1 for it in st["sel"] if it["on"] and not it["done"])
            left = [it for it in st["sel"] if not it["done"]]
            footer.visible = bool(left) and not is_replace()
            footer.content = ft.Row([
                self.button(f"Insertar {n} marcada{'s' if n != 1 else ''}" if n else "Marca las que quieras",
                            (lambda e: insert_marked(False)) if n else None, primary=bool(n), expand=True, height=44),
                self.button("Todas", lambda e: insert_marked(True), primary=False, height=44)], spacing=8)
            safe_update(footer)

        def insert_marked(all_):
            items = [it for it in st["sel"] if not it["done"] and (all_ or it["on"])]
            for it in items:
                insert(it["line"])
                it["done"] = True
                it["paint"]()
            self.snack(f"{len(items)} barra{'s' if len(items) != 1 else ''} en tu letra")
            draw_footer()
            self.render()

        def result_card(line):
            it = {"line": line, "on": False, "done": False}
            check = ft.Icon(ft.Icons.RADIO_BUTTON_UNCHECKED, size=22, color=L.muted)

            def paint():
                check.icon = (ft.Icons.CHECK_CIRCLE if it["done"] else
                              ft.Icons.CHECK_CIRCLE_OUTLINE if it["on"] else ft.Icons.RADIO_BUTTON_UNCHECKED)
                check.color = L.accent if (it["on"] or it["done"]) else L.muted
                btn_add.disabled = it["done"]
                box.border = ft.Border.all(1.5, L.accent) if it["on"] and not it["done"] else ft.Border.all(1, W(.6, L.line))
                box.opacity = .55 if it["done"] else 1
                safe_update(box)
            it["paint"] = paint

            def toggle(e):
                if it["done"]:
                    return
                it["on"] = not it["on"]
                paint()
                draw_footer()

            def add(e):
                insert(line)
                it["done"] = True
                paint()
                draw_footer()
                self.snack("Verso reemplazado" if is_replace() else "Barra en tu letra")
                self.render()

            def idea(e):
                self.nb.add_bar(line)
                btn_idea.disabled = True
                self.snack("Guardada en Ideas")
                safe_update(btn_idea)
            label = "Reemplazar" if is_replace() else ("+ Insertar" if st["anchor"] is not None else f"+ a {self.section}")
            btn_add = ft.TextButton(content=self.txt(label, 12, L.accent, "PoppinsSemi"), on_click=add)
            btn_idea = ft.TextButton(content=self.txt("Idea", 12, L.muted, "PoppinsSemi"), on_click=idea)
            box = ft.Container(ft.Column([
                ft.Row([ft.Container(self.rich_text(line, 18), expand=True), check],
                       vertical_alignment=ft.CrossAxisAlignment.START),
                ft.Row([self.txt(f"{count_line_sung(line)} al rapear", 11, L.muted), ft.Container(expand=True),
                        btn_idea, btn_add], vertical_alignment=ft.CrossAxisAlignment.CENTER)], spacing=0),
                padding=ft.Padding.only(left=14, top=10, right=10, bottom=2), border_radius=16,
                bgcolor=W(.9, L.surface2), border=ft.Border.all(1, W(.6, L.line)), on_click=toggle, ink=True)
            st["new"].append(it)
            return box

        def run(tier):
            key = self.nb.get_setting("gemini_api_key")
            if not key:
                status.value = "Falta tu clave gratis de Gemini: Ajustes › Clave de Gemini (aistudio.google.com)."
                return safe_update(status)
            if st["busy"]:
                return
            st.update(busy=True, cancel=False, phase="Preparando rimas…", t0=time.monotonic(), last=0)
            ring.visible = stop_btn.visible = True
            live.value, live_box.visible = "", False
            status.value = st["phase"]
            safe_update(ring, status, stop_btn, live_box)
            text = self.muse.prompt(st["mode"], bars, focus.value if focus.visible else "",
                                    theme.value if theme.visible else "", 4, (extra.value or "").strip(),
                                    after if st["mode"] in ("entre", "seguir") else "")
            self.nb.count_request("Gemini")

            def progress(kind, value):
                if kind == "estado":
                    st["phase"] = value
                    return
                now = time.monotonic()
                if now - st["last"] < .12:  # no saturar la pantalla
                    return
                st["last"] = now
                st["phase"] = "Escribiendo…"
                live.value, live_box.visible = value, True
                safe_update(live_box)

            async def ticker():
                while st["busy"]:
                    status.value = f"{st['phase']}  ·  {time.monotonic() - st['t0']:.0f} s"
                    safe_update(status)
                    await asyncio.sleep(.5)
            self.page.run_task(ticker)

            def done(lines, model, err):
                secs = time.monotonic() - st["t0"]
                st["busy"] = False
                ring.visible = stop_btn.visible = live_box.visible = False
                if err:
                    status.value = err
                else:
                    status.value = (f"Listo en {secs:.0f} s con {model}. Marca las que te gusten y desliza para ver todas."
                                    if len(lines) > 1 else f"Listo en {secs:.0f} s con {model}.")
                    st["new"] = []
                    results.controls = [result_card(l) for l in lines[:10]] + results.controls[:12]
                    st["sel"] = st["new"] + st["sel"]
                    set_opts(False)
                    draw_footer()
                safe_update(ring, status, results, stop_btn, live_box)
            self.muse.generate_async(key, text, tier, done, progress, lambda: st.get("cancel"))
        draw_modes()
        opts = ft.Column([modes, focus, theme, extra,
                          ft.Row([self.button("Generar (rápido)", lambda e: run("flash"), expand=True, height=44),
                                  self.button("Pulir con Pro", lambda e: run("pro"), primary=False, expand=True, height=44)],
                                 spacing=8),
                          self.txt("Rápido: escribe en vivo en segundos. Pro: revisa rimas y sílabas, tarda más.", 11, L.muted)],
                         spacing=10)
        opts_arrow = ft.Icon(ft.Icons.EXPAND_LESS, size=18, color=L.muted)
        opts_label = self.txt("Opciones", 12, L.muted, "PoppinsSemi")

        def set_opts(show):
            opts.visible = show
            opts_arrow.icon = ft.Icons.EXPAND_LESS if show else ft.Icons.EXPAND_MORE
            opts_label.value = "Ocultar opciones" if show else "Opciones y generar más"
            safe_update(opts, opts_arrow, opts_label)
        opts_toggle = ft.Container(ft.Row([opts_label, opts_arrow], spacing=2, tight=True), on_click=lambda e: set_opts(not opts.visible),
                                   padding=ft.Padding.symmetric(vertical=4, horizontal=10), border_radius=14, ink=True,
                                   bgcolor=W(.9, L.surface2))
        footer = ft.Container(visible=False, padding=ft.Padding.only(top=8))
        if target is not None:
            opts.visible = False
            opts_label.value, opts_arrow.icon = "Opciones y generar más", ft.Icons.EXPAND_MORE
        body = ft.ListView([opts, ft.Row([ring, ft.Container(status, expand=True), stop_btn], spacing=8,
                                         vertical_alignment=ft.CrossAxisAlignment.CENTER), live_box, results],
                           spacing=12, expand=True, padding=ft.Padding.only(bottom=12))
        h = (self.page.height or 800) * .86
        self.sheet(ft.Container(ft.Column([
            ft.Row([self.muse_icon(None, 30), self.txt("Musa", 20, font="PoppinsSemi"), ft.Container(expand=True), opts_toggle],
                   spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            body, footer], spacing=8), height=h))
        if target is not None:  # la varita ya dijo qué hacer: empieza al tiro
            run("flash")

    # ================= ajustes =================
    def open_settings(self):
        L = self.L

        def chooser(title, options, current, key):
            return ft.Column([self.txt(title, 13, L.muted),
                              ft.Row([self.chip(o, o == current, lambda e, o=o: set_look(key, o), True) for o in options],
                                     wrap=True, spacing=6, run_spacing=6)], spacing=6)

        def set_look(key, value):
            self.nb.set_setting(key, value)
            self.L.set(**{{"theme": "theme", "accent": "accent", "texture": "texture"}[key]: value})
            self.page.pop_dialog()
            self.render()
            self.open_settings()
        gkey = self.field("Clave de Gemini (para Musa, la IA)", self.nb.get_setting("gemini_api_key"),
                          hint="Gratis en aistudio.google.com › Get API key")
        gkey.password, gkey.can_reveal_password, gkey.autocorrect, gkey.enable_suggestions = True, True, False, False
        gkey.capitalization = ft.TextCapitalization.NONE
        gkey.on_change = lambda e: self.nb.set_setting("gemini_api_key", (gkey.value or "").strip())
        jid = self.field("Client ID de Jamendo (para Descubrir bases)", self.nb.get_setting("jamendo_client_id"))
        jid.on_change = lambda e: self.nb.set_setting("jamendo_client_id", (jid.value or "").strip())

        async def export(e):
            name = f"compaszero-{time.strftime('%Y%m%d-%H%M')}.json"
            path = await self.files.save_file(dialog_title="Guardar copia", file_name=name,
                                              src_bytes=self.nb.export_json().encode("utf-8"))
            if path and not os.path.exists(path):  # escritorio: guardar nosotros
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self.nb.export_json())
            self.snack("Copia guardada" if path else "Cancelado")

        async def restore(e):
            files = await self.files.pick_files(dialog_title="Elige la copia", file_type=ft.FilePickerFileType.CUSTOM,
                                                allowed_extensions=["json"], with_data=True)
            if not files:
                return
            f = files[0]
            data = f.bytes if getattr(f, "bytes", None) else open(f.path, "rb").read()
            try:
                self.nb.import_json(data.decode("utf-8"))
            except Exception as ex:
                return self.snack(f"No se pudo restaurar: {ex}")
            self.speller.personal = self.nb.personal_words()
            self.page.pop_dialog()
            self.go("home")
            self.snack("Cuaderno restaurado")
        words_ = sorted(self.nb.personal_words())
        content = ft.Column([
            ft.Row([ft.Image(src=L.icon("gear"), width=28, height=28), self.txt("Ajustes", 20, font="PoppinsSemi")], spacing=10),
            chooser("Tema", list(THEMES), L.theme, "theme"),
            chooser("Color de botones y destacados", list(ACCENTS), L.accent_name, "accent"),
            chooser("Fondo", TEXTURES, L.texture, "texture"),
            self.reminder_settings(),
            gkey,
            self.txt(f"Musa hoy: {self.nb.requests_used('Gemini')[0]} pedidos. La clave queda solo en este teléfono "
                     "(no va en la copia). En el plan gratis Google puede usar lo que envías para mejorar sus modelos.",
                     11, L.muted),
            jid,
            self.button("Ver consultas que me quedan hoy", lambda e: self.check_quota(), primary=False, height=44),
            ft.Row([self.button("Guardar copia", export, primary=False, expand=True, height=44),
                    self.button("Restaurar", restore, primary=False, expand=True, height=44)], spacing=8),
            self.txt("La copia incluye canciones, ideas, freestyles, tu diccionario y tus ajustes (también el client ID). "
                     "No incluye los audios. Puedes guardarla en Google Drive.",
                     11, L.muted),
            self.txt(f"Mi diccionario: {', '.join(words_) if words_ else '(vacío)'}", 12, L.muted)], spacing=14, tight=True)
        self.sheet(content)


async def main(page: ft.Page):
    page.title = "CompásZero"
    app = App(page)
    page.on_view_pop = None
    page.run_task(app.schedule_reminders)  # cada vez que abres la app se renuevan los próximos 14 avisos

    def back(e):
        if app.screen == "lesson":
            return app.go("guide")
        if app.screen in ("song", "freestyle", "review", "discover", "prompter", "guide"):
            app.go("home" if app.screen != "prompter" else "song")
    page.on_keyboard_event = lambda e: back(e) if e.key == "Escape" else None
    demo = os.getenv("CZ_DEMO")
    if demo:  # capturas de prueba: datos de ejemplo y pantalla directa
        nb = app.nb
        if not nb.songs():
            sid = nb.create_song("Calle de noche")
            for t, sec in [("Camino *solo* / por la ●calle de ◆noche", "Verso"), ("Con el corazon latiendo en un coche", "Verso"),
                           ("Las luces del barrio me cuentan la historia", "Verso"), ("Y cada esquina guarda una memoria", "Verso"),
                           ("_Antes del beat_ // nace la =idea=", "Coro"), ("~esta barra no va~", "Coro")]:
                nb.add_bar(t, sid, sec)
            nb.set_song(sid, status="En progreso", tags="#barrio #noche", beat=beats.list_beats(app.data_dir)[0][1])
            nb.add_bar("Una idea suelta que rima con la luna")
            for t in ["fuego en la tinta", "corona de cartón", "el eco del metro", "luna / cuna / ninguna", "cicatriz de tiza",
                      "ser faro sin puerto", "mi barrio en cámara lenta", "humo y promesas", "reloj sin manillas",
                      "llueve en mi libreta"]:
                nb.add_bar(t)
            nb.add_bar("Camino solo por la calle de noche\ncon la capucha y el alma en reproche\nnadie me espera y yo espero el derroche")
            ss = nb.start_session("Boom bap 90 BPM")
            nb.add_line(ss, 2.1, "antes del beat nace la idea")
            nb.add_line(ss, 5.4, "rimo con el alma sin pedir permiso")
            nb.end_session(ss, 42)
        app.song_id = nb.songs()[0].id
        app.session_id = nb.sessions()[0].id
        screen, _, tab = demo.partition(":")
        app.screen, app.tab = screen, int(tab) if tab.isdigit() else 0
        if screen == "lesson":
            app.lesson, app.tab = int(tab or 0), 0
        if screen == "song":
            app.rhyme_kind = os.getenv("CZ_RHYME", "consonante")
    app.render()
    if demo == "home:aire":
        app.screen, app.tab, app.ideas_mode = "home", 1, "suelta"
        app.render()
    if demo == "home:semilla":
        app.screen, app.tab, app.ideas_mode = "home", 1, "suelta"
        app.render()
        app.seed_sheet([b for b in app.nb.ideas() if b.text == "fuego en la tinta"][0])
    if demo == "home:settings":
        app.nb.set_setting("reminder_on", "1")
        app.open_settings()
    if demo == "fill:prompt":
        app.screen = "fill"
        app.render()
        app.beat_prompt_sheet()
    if demo == "fill":
        async def no_beat(*a, **k):
            pass
        app.play_beat = no_beat
        app.fill_ch["words"][0] = "reloj"
        FakeSpeech.LINES = ["El reloj no me espera", "corro con la herida abierta"]
        await app.fill_toggle()
    if demo == "song:live":
        app.screen = "live"
        app.render()
        await app.live_toggle()
    if demo == "song:muse":
        if os.getenv("CZ_FAKE_MUSE"):
            import time as _t
            app.nb.set_setting("gemini_api_key", "demo")
            app.muse.models = {"flash": ["gemini-3.5-flash"], "pro": ["p"], "lite": ["l"]}

            def fake_stream(key, model, body, progress, cancel):
                full = ("La noche me presta su tinta y su cielo\nescribo descalzo caminando en el hielo\n"
                        "mi barrio es un faro que nunca se apaga\ny cada derrota la pago con rima y con saga")
                for i in range(0, len(full), 6):
                    _t.sleep(.12)
                    progress("texto", full[:i + 6])
                return [{"text": full}]
            app.muse._stream = fake_stream
        app.screen = "song"
        app.render()
        if demo == "song:muse":
            app.muse_sheet(app.nb.song(app.song_id))
    if demo == "home:builder":
        app.beat_builder_sheet("romántica con saxofón")
    if demo == "song:musemany":
        app.screen = "song"
        app.render()
        app.nb.set_setting("gemini_api_key", "demo")

        def fake(key, text, tier, done, progress, cancel):
            done(["Mi barrio es un faro que nunca se apaga", "cada derrota la pago con rima y con saga",
                  "camino descalzo pisando el asfalto", "si caigo me paro, si dudo me salto",
                  "la luna me firma la deuda en la esquina", "y el eco del bloque me sirve de vitamina",
                  "guardo silencio pero el ritmo me delata", "la calle me enseña lo que el libro no relata",
                  "escribo con tinta de noches sin sueño", "y cada compás me recuerda quién es el dueño"],
                 "gemini-3.5-flash", None)
        app.muse.generate_async = fake
        app.muse_sheet(app.nb.song(app.song_id), mode="seguir", target=app.nb.bars(app.song_id)[1])
    if demo in ("song:wand", "song:wandrun"):
        app.screen = "song"
        app.render()
        b = app.nb.bars(app.song_id)[1]
        if demo == "song:wand":
            app.wand_menu(app.nb.song(app.song_id), b)
        else:
            app.muse_sheet(app.nb.song(app.song_id), mode="entre", target=b)


if __name__ == "__main__":
    ft.run(main, assets_dir="assets")
