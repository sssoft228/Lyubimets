#настройки оформления
import os
import json
import copy
from kivy.utils import platform
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.popup import Popup
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.uix.gridlayout import GridLayout
from kivy.uix.button import Button
from kivy.uix.slider import Slider
from kivy.graphics import Color, Rectangle, Ellipse, Line
from kivymd.uix.label import MDIcon
from kivymd.uix.selectioncontrol import MDSwitch


class AppearanceSettings:
    @staticmethod
    def plain_font_styles(value):
        #копируем обычные данные
        if isinstance(value, dict):
            return {key: AppearanceSettings.plain_font_styles(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [AppearanceSettings.plain_font_styles(item) for item in value]
        return value

    def load_preferences(self):
        self.preferences_path = os.path.join(
            self.user_data_dir if platform == "android" else os.path.dirname(os.path.abspath(__file__)),
            "appearance.json")
        self.preferences = {"theme": "Light", "palette": "Teal", "font": 1.0}
        try:
            with open(self.preferences_path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.preferences.update(data)
        except (OSError, ValueError):
            pass
        if self.preferences["theme"] not in ("Light", "Dark"):
            self.preferences["theme"] = "Light"
        if self.preferences["palette"] not in self.palettes:
            self.preferences["palette"] = "Teal"
        if self.preferences["font"] not in (.85, 1.0, 1.2):
            self.preferences["font"] = 1.0
        self.original_fonts = self.plain_font_styles(self.theme_cls.font_styles)
        self.apply_preferences()
        if not os.path.exists(self.preferences_path):
            self.save_preferences()

    def apply_preferences(self):
        self.theme_cls.theme_style = self.preferences["theme"]
        self.theme_cls.primary_palette = {"Black": "Gray", "White": "Gray"}.get(self.preferences["palette"], self.preferences["palette"])
        self.font_scale = self.preferences["font"]
        rgb = self.palettes[self.preferences["palette"]][1]
        dark = self.preferences["theme"] == "Dark"
        key = self.preferences["palette"]
        def mix(base, amount):
            return [*(base*(1-amount)+c*amount for c in rgb), 1]
        self.accent = [*rgb, 1]
        if key == "Black" and dark:
            self.accent = [.28,.28,.28,1]
        self.accent_text_color = [0.08,0.08,0.08,1] if key == "White" else [1,1,1,1]
        self.ink = [.96,.96,.96,1] if dark else [.08,.10,.12,1]
        self.background_color = mix(.10 if dark else 1, .13 if dark else .10)
        self.panel_color = mix(.10 if dark else 1, .24 if dark else .12)
        self.card_color = mix(.19 if dark else 1, .27 if dark else .17)
        self.header_color = mix(.17 if dark else 1, .40 if dark else .26)
        self.soft_color = mix(.15 if dark else 1, .36 if dark else .32)
        if key == "White":
            self.background_color = [.13,.13,.13,1] if dark else [.97,.97,.97,1]
            self.panel_color = [.19,.19,.19,1] if dark else [1,1,1,1]
            self.card_color = [.24,.24,.24,1] if dark else [.94,.94,.94,1]
            self.header_color = [.32,.32,.32,1] if dark else [.88,.88,.88,1]
            self.soft_color = self.card_color[:]
        Window.clearcolor = self.background_color
        fonts = copy.deepcopy(self.original_fonts)
        for name, roles in fonts.items():
            if name == "Icon" or not isinstance(roles, dict):
                continue
            for style in roles.values():
                if isinstance(style, dict) and isinstance(style.get("font-size"), (int,float)):
                    style["font-size"] *= .90 * self.font_scale
        self.theme_cls.font_styles = fonts
        if self.root:
            for widget in self.root.walk():
                if hasattr(widget, "font_style") and hasattr(widget, "role"):
                    if getattr(widget, "theme_font_size", None) != "Custom":
                        widget.property("font_style").dispatch(widget)
            if self.current_pet_id:
                self.load_calendar_grid()
                self.load_care_tasks_from_db()
                self.load_reminders_from_db()
                self.refresh_overview()
                self.load_docs_from_db()
            self.load_pets_from_db()

    def set_preference(self, key, value):
        self.preferences[key] = value
        self.apply_preferences()
        self.save_preferences()

    def save_preferences(self):
        try:
            os.makedirs(os.path.dirname(self.preferences_path), exist_ok=True)
            temporary = self.preferences_path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as f:
                json.dump(self.preferences, f, ensure_ascii=False, indent=4)
            os.replace(temporary, self.preferences_path)
        except OSError as exc:
            print("Не удалось сохранить настройки:", exc)
            if self.root:
                self.show_message("Не удалось сохранить настройки: " + str(exc))

    def open_appearance_settings(self):
        body = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(6), size_hint_y=None)
        body.bind(minimum_height=body.setter("height"))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        scroll.add_widget(body)
        outer = BoxLayout(orientation="vertical", padding=dp(4), spacing=dp(6))
        outer.add_widget(scroll)
        popup = Popup(title="Настройки", content=outer, background="",
                      background_color=self.panel_color, title_color=self.ink,
                      separator_color=self.accent)
        labels = []
        dividers = []

        def label(text, size=14, bold=False):
            item = Label(text=text, color=self.ink, font_size=sp(size)*self.font_scale,
                         bold=bold, halign="left", valign="middle", size_hint_y=None)
            item.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
            item.bind(texture_size=lambda w, v: setattr(w, "height", max(dp(24), v[1]+dp(8))))
            item.height = dp(32)
            labels.append((item, size))
            return item

        def card(title):
            if body.children:
                divider = Widget(size_hint_y=None, height=dp(1))
                with divider.canvas:
                    tint = Color(*self.ink[:3], .16)
                    line = Rectangle(pos=divider.pos, size=divider.size)
                divider.bind(pos=lambda w,v: setattr(line, "pos", v),
                             size=lambda w,v: setattr(line, "size", v))
                dividers.append(tint)
                body.add_widget(divider)
            box = BoxLayout(orientation="vertical", padding=(dp(4),dp(3)), spacing=dp(3), size_hint_y=None)
            box.bind(minimum_height=box.setter("height"))
            box.add_widget(label(title, 15, True))
            body.add_widget(box)
            return box

        theme = card("Оформление")
        row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        sun = MDIcon(icon="weather-sunny", theme_text_color="Custom", size_hint=(None,1), width=dp(32))
        moon = MDIcon(icon="weather-night", theme_text_color="Custom", size_hint=(None,1), width=dp(32))
        switch = MDSwitch(active=self.preferences["theme"] == "Dark", size_hint=(None,None), size=(dp(52),dp(48)))
        row.add_widget(Widget())
        row.add_widget(sun)
        row.add_widget(switch)
        row.add_widget(moon)
        row.add_widget(Widget())
        theme.add_widget(row)

        palette = card("Цвет приложения")
        swatches = GridLayout(cols=4, spacing=dp(4), size_hint_y=None, height=dp(88))
        palette.add_widget(swatches)
        swatch_items = []
        for key, (name, rgb) in self.palettes.items():
            button = Button(text="", background_normal="", background_down="", background_color=(0,0,0,0))
            with button.canvas.before:
                ring_color = Color(*self.ink)
                ring = Line(circle=(0,0,1), width=dp(2))
                Color(*rgb, 1)
                circle = Ellipse()
            def position(w, *_args, ring=ring, circle=circle):
                d = max(1, min(w.width-dp(10), w.height-dp(10), dp(40)))
                circle.size = (d,d)
                circle.pos = (w.center_x-d/2,w.center_y-d/2)
                ring.circle = (w.center_x,w.center_y,d/2+dp(3))
            button.bind(pos=position,size=position)
            position(button)
            button.bind(on_release=lambda _, k=key: change("palette", k))
            swatch_items.append((key,button,ring_color))
            swatches.add_widget(button)
        palette_name = label("")
        palette.add_widget(palette_name)

        fonts = card("Размер шрифта")
        font_name = label("")
        fonts.add_widget(font_name)
        slider = Slider(min=0, max=2, step=1, value=(.85,1.0,1.2).index(self.font_scale),
                        size_hint_y=None, height=dp(44), cursor_size=(dp(28),dp(28)),
                        value_track=True, value_track_color=self.accent, value_track_width=dp(3))
        with slider.canvas.after:
            knob_color = Color(*self.accent)
            knob = Ellipse(size=(dp(20),dp(20)))
        def update_knob(*_):
            x, y = slider.value_pos
            knob.pos = (x-dp(10), y-dp(10))
        slider.bind(pos=update_knob, size=update_knob, value=update_knob)
        fonts.add_widget(slider)
        ends = BoxLayout(size_hint_y=None, height=dp(26))
        for text, size, align in (("А",12,"left"),("А",16,"center"),("А",22,"right")):
            item = label(text,size,True); item.halign=align; ends.add_widget(item)
        fonts.add_widget(ends)
        sample = label("Забота о питомце каждый день", 14)
        fonts.add_widget(sample)
        body.add_widget(label("Настройки сохраняются автоматически",11))
        close = Button(text="Закрыть", size_hint_y=None, height=dp(44), background_normal="", background_down="", color=(1,1,1,1))
        close.bind(on_release=lambda *_: popup.dismiss())
        outer.add_widget(close)

        def refresh():
            popup.background_color = self.panel_color
            popup.title_color = self.ink
            popup.separator_color = self.accent
            close.background_color = self.accent
            close.color = self.accent_text_color
            close.font_size = sp(14)*self.font_scale
            slider.value_track_color = self.accent
            sun.text_color = self.accent if not switch.active else self.ink
            moon.text_color = self.accent if switch.active else self.ink
            if hasattr(switch, "track_color_active"):
                switch.track_color_active = self.accent
            if hasattr(switch, "thumb_color_active"):
                switch.thumb_color_active = self.accent_text_color
            if hasattr(slider, "cursor_image"):
                slider.cursor_image = ""
                slider.cursor_disabled_image = ""
                slider.cursor_size = (0,0)
            knob_color.rgba = self.accent
            update_knob()
            palette_name.text = self.palettes[self.preferences["palette"]][0]
            font_name.text = { .85:"Маленький",1.0:"Стандартный",1.2:"Крупный"}[self.font_scale]
            for item, size in labels:
                item.color = self.ink
                item.font_size = sp(size)*self.font_scale
            for tint in dividers:
                tint.rgba = (*self.ink[:3], .16)
            for key, button, ring_color in swatch_items:
                active = key == self.preferences["palette"]
                button.text = ""
                button.color = (1,1,1,1)
                button.font_size = sp(20)
                ring_color.rgba = self.ink if active else (*self.ink[:3], .25)

        def change(key, value):
            if self.preferences[key] != value:
                self.set_preference(key, value)
            refresh()

        switch.bind(active=lambda _, value: change("theme", "Dark" if value else "Light"))
        slider.bind(value=lambda _, value: change("font", (.85,1.0,1.2)[int(round(value))]))
        refresh()
        self.fit_popup_to_window(popup, .94, .88)
        popup.open()
