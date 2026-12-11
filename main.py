import traceback

try:
    from app_main import LyubimetsApp

    LyubimetsApp().run()

except Exception:
    error_text = traceback.format_exc()
    print(error_text)

    from kivy.app import App
    from kivy.uix.label import Label
    from kivy.uix.scrollview import ScrollView

    class ErrorApp(App):
        def build(self):
            scroll = ScrollView()

            label = Label(
                text=error_text,
                font_size="13sp",
                size_hint_y=None,
                halign="left",
                valign="top"
            )

            label.bind(
                width=lambda obj, value:
                setattr(obj, "text_size", (value, None))
            )

            label.bind(
                texture_size=lambda obj, value:
                setattr(obj, "height", value[1])
            )

            scroll.add_widget(label)
            return scroll

    ErrorApp().run()