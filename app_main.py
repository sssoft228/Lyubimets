import sqlite3
import os
from kivymd.app import MDApp
from kivy.lang import Builder
from kivy.uix.boxlayout import BoxLayout
from kivymd.uix.dialog import MDDialog, MDDialogHeadlineText, MDDialogContentContainer, MDDialogButtonContainer
from kivymd.uix.button import MDButton, MDButtonText, MDIconButton
from kivymd.uix.list import MDListItem, MDListItemHeadlineText, MDListItemSupportingText
from kivymd.uix.snackbar import MDSnackbar, MDSnackbarText
# мастер-диалог напоминаний
from kivymd.uix.label import MDLabel, MDIcon
import datetime
import calendar
import re
import io
from PIL import Image as PILImage, ImageOps
from kivy.utils import platform
from kivy.core.image import Image as CoreImage
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.core.window import Window
from kivy.uix.popup import Popup
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.button import Button
from kivy.properties import StringProperty, BooleanProperty, NumericProperty, ListProperty
from kivy.uix.label import Label
from kivy.uix.image import Image as KivyImage
from kivy.uix.scatter import Scatter
from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.uix.behaviors import ButtonBehavior
from notifications import NotificationChecker
from database import DatabaseManager
from settings import AppearanceSettings

# Имя файла локальной бд
DB_NAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pets_db.db")

class RecordContent(ButtonBehavior, BoxLayout):
    pass

class ChoiceButton(Button):
    caption = StringProperty("")
    value = StringProperty("")
    summary = StringProperty("")
    error = BooleanProperty(False)

class AddPetDialog(BoxLayout):
    photo_bytes = None

    def on_photo_click(self):
        MDApp.get_running_app().choose_pet_photo(self)

    def on_birth_calendar_click(self):
        MDApp.get_running_app().open_birth_calendar(self)

class LyubimetsApp(MDApp, AppearanceSettings):
    font_scale = NumericProperty(1.0)
    accent = ListProperty([.08,.53,.49,1])
    soft_color = ListProperty([.84,.94,.92,1])
    ink = ListProperty([.06,.25,.23,1])
    panel_color = ListProperty([.97,.99,.98,1])
    background_color = ListProperty([.87,.94,.93,1])
    header_color = ListProperty([.68,.85,.82,1])
    card_color = ListProperty([.94,.98,.97,1])
    accent_text_color = ListProperty([1,1,1,1])
    palettes = {"Teal": ("Бирюзовый", (.08,.53,.49)),
                "Blue": ("Синий", (.16,.40,.72)),
                "Green": ("Зелёный", (.22,.48,.25)),
                "Purple": ("Фиолетовый", (.48,.29,.67)),
                "Pink": ("Розовый", (.65,.24,.43)),
                "Black": ("Чёрный", (.03,.03,.03)),
                "White": ("Белый", (1,1,1))}

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.current_pet_id = None
        self.doc_dialog = None
        self.edit_mode = False
        self.photo_textures = []

    def build(self):
        self.load_preferences()
        self.db = DatabaseManager(DB_NAME)
        self.notification_checker = NotificationChecker(self.db, self.show_message)
        if platform == "android":
            try:
                from android.permissions import request_permissions
                request_permissions(["android.permission.POST_NOTIFICATIONS"])
            except Exception as exc:
                print("Notification permission:", exc)
        self.dialog = None
        self.root = Builder.load_file(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui.kv"))
        self.load_pets_from_db()
        Clock.schedule_interval(lambda dt: self.refresh_overview(), 60)
        Clock.schedule_interval(lambda dt: self.load_care_tasks_from_db(), 60)
        Clock.schedule_interval(lambda dt: self.check_local_notifications(), 15)
        Clock.schedule_once(lambda dt: self.check_local_notifications(), 1)
        return self.root

    def check_local_notifications(self): #проверка времени, пока приложение работает

        for pet in self.db.get_all_pets():
            self.notification_checker.check(pet["id"])

    def fit_popup_to_window(self, popup, width=.94, height=.86, max_width=480):
        def fit(*_):
            popup.size_hint = (None, None)
            popup.size = (min(Window.width * width, dp(max_width)),
                          min(Window.height * height, dp(650)))
        Window.bind(size=fit)
        popup.bind(on_dismiss=lambda *_: Window.unbind(size=fit))
        fit()
        return popup

    def responsive_dialog_content(self, content):
        scroll = ScrollView(size_hint=(1, None), do_scroll_x=False,
                            bar_width=dp(3), scroll_type=["content", "bars"])
        content.size_hint_y = None
        scroll.add_widget(content)

        def fit(*_):
            available = max(dp(110), Window.height - dp(210) * max(1, self.font_scale))
            scroll.height = min(content.height, available)
        content.bind(height=fit)
        Window.bind(size=fit)
        scroll.bind(parent=lambda widget, parent: Window.unbind(size=fit) if parent is None else None)
        fit()
        return MDDialogContentContainer(scroll, orientation="vertical")

    def fit_dialog_to_window(self, dialog):
        def fit(*_):
            dialog.size_hint_x = None
            dialog.width = min(dp(490), Window.width * .94)
            # KivyMD calculates dialog height from its children.
        Window.bind(size=fit)
        dialog.bind(on_dismiss=lambda *_: Window.unbind(size=fit))
        fit()
        return dialog

    def show_message(self, message):
        label = MDSnackbarText(text=message)
        label.text_size = (max(dp(120), Window.width * .85 - dp(32)), None)
        label.size_hint_y = None
        label.height = max(dp(40), label.texture_size[1] + dp(12))
        label.bind(texture_size=lambda obj, size: setattr(obj, "height", max(dp(40), size[1] + dp(12))))
        bar = MDSnackbar(label, y=dp(12), pos_hint={"center_x": .5}, size_hint_x=.94)
        bar.open()

    @staticmethod
    def valid_time(value):
        return bool(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value))

    @staticmethod
    def display_date(value):
        if not value:
            return ""
        try:
            return datetime.date.fromisoformat(str(value)).strftime("%d.%m.%Y")
        except ValueError:
            return str(value)

    def refresh_overview(self): #обновляет главную вкладку по реальным данным SQLite."""
        if not self.current_pet_id or not self.root:
            return
        container = self.root.ids.overview_upcoming_container
        container.clear_widgets()
        now = datetime.datetime.now()
        today = now.date()
        tomorrow = today + datetime.timedelta(days=1)
        rows = []
        for event in self.db.get_events_by_pet(self.current_pet_id):
            try:
                event_day = datetime.date.fromisoformat(event['date'])
                event_at = datetime.datetime.combine(event_day, datetime.time.fromisoformat(event['time']))
            except (ValueError, TypeError):
                continue
            autonomous = event['type'] == 'Напоминание (автономное)'
            if autonomous:
                rule = event.get('repeat_rule') or 'Один раз'
                occurs = event_day == today
                if rule in ('Каждый день', 'Ежедневно'):
                    occurs = today >= event_day
                elif rule.startswith('WEEKDAYS:'):
                    try:
                        days = {int(n) for n in rule.split(':', 1)[1].split(',')}
                        occurs = today >= event_day and today.weekday() in days
                    except ValueError:
                        occurs = False
                elif rule.startswith('DATE:'):
                    occurs = rule[5:] == today.isoformat()
                today_at = datetime.datetime.combine(today, event_at.time())
                if event['is_notified'] and occurs and today_at >= now:
                    rows.append((1, today_at, 'Напоминание', event['title'], 'Сегодня • ' + event['time']))
            elif (event_day == tomorrow or event_day == today and event_at >= now):
                subtitle = ('Завтра' if event_day == tomorrow else 'Сегодня') + ' • ' + event['time']
                rows.append((0, event_at, 'Важное событие', event['title'], subtitle))
        for task in self.db.get_care_tasks_by_pet(self.current_pet_id):
            if task['is_completed']:
                continue
            try:
                task_at = datetime.datetime.combine(today, datetime.time.fromisoformat(task['time']))
            except (ValueError, TypeError):
                continue
            if task_at >= now:
                rows.append((1, task_at, 'Уход', task['name'], 'Сегодня • ' + task['time']))
        rows.sort(key=lambda item: (item[0], item[1]))
        if not rows:
            self.add_record(container, 'Ближайших дел пока нет')
        for _, _, category, name, when in rows[:12]:
            icon = 'calendar-star' if category == 'Важное событие' else 'bell-outline' if category == 'Напоминание' else 'paw'
            self.add_record(container, name, f'{category} • {when}', icon)

    def confirm_time_conflict(self, time_value, source, save_callback, exclude_event=None, exclude_task=None): #Предупреждает о совпадениях времени, но разрешает сохранить запись

        matches = []
        for event in self.db.get_events_by_pet(self.current_pet_id):
            if event['id'] == exclude_event or event['time'] != time_value:
                continue
            if event['date'] == datetime.date.today().isoformat():
                matches.append(event['title'])
        for task in self.db.get_care_tasks_by_pet(self.current_pet_id):
            if task['id'] != exclude_task and task['time'] == time_value:
                matches.append(task['name'])
        if not matches:
            save_callback()
            return
        description = ', '.join(matches[:3])
        dialog = MDDialog(
            MDDialogHeadlineText(text=f'На {time_value} уже запланировано: {description}. Всё равно сохранить?'),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text='Отмена'), style='text', on_release=lambda *_: dialog.dismiss()),
                MDButton(MDButtonText(text='Сохранить'), style='text', on_release=lambda *_: (dialog.dismiss(), save_callback())),
                spacing='8dp'))
        dialog.open()

    def record_row(self):
        row = BoxLayout(size_hint_y=None, spacing=dp(3), padding=dp(5))
        with row.canvas.before:
            tint = Color(*self.card_color)
            bg = RoundedRectangle(pos=row.pos, size=row.size, radius=[dp(12)])
        def fit(*_):
            bg.pos, bg.size = row.pos, row.size
        row.bind(pos=fit, size=fit)
        return row

    def record_content(self, title, subtitle='', icon=None, callback=None):
        item = RecordContent(orientation='horizontal', spacing=dp(8), padding=dp(6), size_hint_y=None)
        if callback:
            item.bind(on_release=lambda *_: callback())
        if icon:
            symbol = MDIcon(icon=icon, theme_text_color='Custom', text_color=self.ink,
                            size_hint=(None, None), size=(dp(24),dp(32)), pos_hint={'center_y': .5})
            item.add_widget(symbol)
        texts = BoxLayout(orientation='vertical', spacing=dp(3), size_hint_y=None, pos_hint={'center_y': .5})
        texts.bind(minimum_height=texts.setter('height'))
        for value, size, bold in ((title,14,True),(subtitle,12,False)):
            if not value: continue
            label = Label(text=value, font_size=sp(size)*self.font_scale, bold=bold,
                          color=self.ink, halign='left', valign='middle', size_hint_y=None)
            label.bind(width=lambda w,v: setattr(w,'text_size',(max(1,v),None)))
            label.bind(texture_size=lambda w,v: setattr(w,'height',max(dp(18),v[1]+dp(2))))
            texts.add_widget(label)
        item.add_widget(texts)
        texts.bind(height=lambda _,h: setattr(item,'height',max(dp(48),h+dp(12))))
        item.height = max(dp(48),texts.height+dp(12))
        return item

    def finish_record(self, container, row, item):
        item.bind(height=lambda _,h: setattr(row,'height',max(dp(58),h+dp(10))))
        row.height = max(dp(58),item.height+dp(10))
        container.add_widget(row)

    def add_record(self, container, title, subtitle='', icon=None, callback=None):
        row = self.record_row()
        item = self.record_content(title, subtitle, icon, callback)
        row.add_widget(item)
        self.finish_record(container, row, item)

    def action_button(self, icon, callback): #кнопка действия, не зависит от размеров списка

        symbol = {"Редактировать": "pencil-outline", "Удалить": "delete-outline"}.get(icon)
        if symbol:
            return MDIconButton(icon=symbol, size_hint=(None, None),
                                width=dp(36), height=dp(42), pos_hint={"center_y": .5},
                                on_release=lambda *_: callback())
        return MDButton(MDButtonText(text=icon), style="text", size_hint=(None, None),
                        width=dp(52), height=dp(42), pos_hint={"center_y": .5}, on_release=lambda *_: callback())

    def confirm_record_delete(self, title, callback):
        dialog = MDDialog(
            MDDialogHeadlineText(text=f"Удалить «{title}»?"),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda *_: dialog.dismiss()),
                MDButton(MDButtonText(text="Удалить"), style="text", on_release=lambda *_: (dialog.dismiss(), callback())),
                spacing="8dp"))
        dialog.open()

    def choose_time(self, field):# выбор часов/минут

        current = field.value if self.valid_time(field.value) else "12:00"
        hour, minute = map(int, current.split(":"))
        root = BoxLayout(orientation="vertical", spacing=dp(12), padding=dp(14))
        headline = Label(text="Выберите время", color=self.ink, size_hint_y=None, height=dp(35), font_size=sp(19)*self.font_scale)
        root.add_widget(headline)
        row = BoxLayout(spacing=dp(8))
        selected = [hour, minute]
        for idx, values in enumerate((list(range(24)), list(range(60)))):
            sc = ScrollView(do_scroll_x=False)
            grid = GridLayout(cols=1, spacing=dp(4), padding=dp(4), size_hint_y=None)
            grid.bind(minimum_height=grid.setter("height"))
            def set_value(v, i=idx):
                selected[i] = v
                headline.text = f"Время: {selected[0]:02d}:{selected[1]:02d}"
            for v in values:
                b = Button(text=f"{v:02d}", size_hint_y=None, height=dp(44),
                           background_normal="", background_color=self.soft_color, color=self.ink)
                b.bind(on_release=lambda _b, v=v, i=idx: set_value(v,i))
                grid.add_widget(b)
            sc.add_widget(grid)
            row.add_widget(sc)
        root.add_widget(row)
        actions = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        cancel = Button(text="Отмена", background_normal="", background_color=self.accent, color=self.accent_text_color)
        ok = Button(text="Выбрать", background_normal="", background_color=self.accent, color=self.accent_text_color)
        actions.add_widget(cancel); actions.add_widget(ok); root.add_widget(actions)
        popup = Popup(title="Время", content=root, size_hint=(.82,.76),
                      background="", background_color=self.panel_color, separator_color=self.accent)
        cancel.bind(on_release=lambda *_: popup.dismiss())
        ok.bind(on_release=lambda *_: (setattr(field,"value",f"{selected[0]:02d}:{selected[1]:02d}"),popup.dismiss()))
        self.fit_popup_to_window(popup, .94, .85)
        popup.open()

    def update_repeat_summary(self):
        field = self.rem_content_cls.ids.rem_repeat_field
        names = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
        field.summary = (", ".join(names[i] for i in sorted(self.rem_weekdays)) if field.value == "Выбор дней недели" else self.rem_custom_date.strftime("%d.%m.%Y") if field.value == "Установить дату" and self.rem_custom_date else "")

    def choose_repeat(self, field):# режим напоминания

        modes = ("Один раз", "Выбор дней недели", "Каждый день", "Установить дату")
        root = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(12))
        popup = Popup(title="Когда напоминать", content=root,
                      size_hint=(.94, .78), background="",
                      background_color=self.panel_color)
        root.add_widget(Label(text="Выберите периодичность", color=self.ink,
                              size_hint_y=None, height=dp(32)))
        choices = GridLayout(cols=2, spacing=dp(6), size_hint_y=None, height=dp(120))
        root.add_widget(choices)
        details = BoxLayout(orientation="vertical", spacing=dp(6))
        root.add_widget(details)
        actions = BoxLayout(size_hint_y=None, height=dp(45), spacing=dp(8))
        root.add_widget(actions)
        selected = {"mode": "Один раз", "days": set(self.rem_weekdays),
                    "date": self.rem_custom_date}
        buttons = {}
        days_names = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")

        def styled(text, callback, active=False):
            btn = Button(text=text, background_normal="", background_down="",
                         background_color=self.accent if active else self.soft_color,
                         color=self.accent_text_color if active else self.ink,
                         font_size=sp(13)*self.font_scale)
            btn.bind(size=lambda w, size: setattr(w, "text_size", (max(dp(20), size[0]-dp(8)), None)))
            btn.halign = "center"
            btn.bind(on_release=lambda *_: callback())
            return btn

        def show_mode(mode):
            selected["mode"] = mode
            for name, btn in buttons.items():
                active = name == mode
                btn.background_color=self.accent if active else self.soft_color
                btn.color = self.accent_text_color if active else self.ink
            details.clear_widgets()
            if mode == "Выбор дней недели":
                details.add_widget(Label(text="Выберите нужные дни", color=self.ink,
                                         size_hint_y=None, height=dp(34)))
                days = GridLayout(cols=4, spacing=dp(3), size_hint_y=None, height=dp(86))
                def toggle(i, btn):
                    if i in selected["days"]: selected["days"].remove(i)
                    else: selected["days"].add(i)
                    active = i in selected["days"]
                    btn.background_color=self.accent if active else self.soft_color
                    btn.color = self.accent_text_color if active else self.ink
                for i, day in enumerate(days_names):
                    btn = styled(day, lambda: None, i in selected["days"])
                    btn.bind(on_release=lambda widget, idx=i: toggle(idx, widget))
                    days.add_widget(btn)
                details.add_widget(days)
            elif mode == "Установить дату":
                details.add_widget(Label(text="Дата напоминания: от сегодня до даты события",
                                         color=self.ink, size_hint_y=None, height=dp(50)))
                label = styled(selected["date"].strftime("%d.%m.%Y") if selected["date"] else "Выбрать дату",
                               lambda: self.open_reminder_custom_date_picker(
                                   lambda date: set_date(date)))
                label.size_hint_y = None; label.height = dp(48)
                details.add_widget(label)
                def set_date(date):
                    selected["date"] = date
                    label.text = date.strftime("%d.%m.%Y")
            else:
                details.add_widget(Label(text=("Напоминание сработает один раз" if mode == "Один раз"
                                               else "Повторять ежедневно"), color=self.ink))

        for mode in modes:
            btn = styled(mode, lambda m=mode: show_mode(m))
            buttons[mode] = btn
            choices.add_widget(btn)
        def apply():
            mode = selected["mode"]
            if mode == "Выбор дней недели" and not selected["days"]:
                self.show_message("Выберите хотя бы один день недели")
                return
            if mode == "Установить дату" and selected["date"] is None:
                self.show_message("Сначала выберите дату")
                return
            self.rem_weekdays = set(selected["days"])
            self.rem_custom_date = selected["date"]
            field.value = mode
            self.update_repeat_summary()
            popup.dismiss()
        actions.add_widget(styled("Отмена", popup.dismiss))
        actions.add_widget(styled("Готово", apply, True))
        show_mode(field.value if field.value in modes else "Один раз")
        def fit(*_):
            popup.size = (min(Window.width*.94, dp(460)), min(Window.height*.84, dp(420)))
        Window.bind(on_resize=fit)
        popup.bind(on_dismiss=lambda *_: Window.unbind(on_resize=fit))
        fit(); popup.open()

    def open_reminder_custom_date_picker(self, on_select):#календарь

        today = datetime.date.today()
        event_date = datetime.date.fromisoformat(self.rem_selected_date)
        if event_date < today:
            self.show_message("Событие уже прошло. Выберите будущую дату")
            return
        state = [today.year, today.month]
        body = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(5))
        header = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(5))
        body.add_widget(header)
        scroll = ScrollView()
        grid = GridLayout(cols=7, spacing=dp(3), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        scroll.add_widget(grid); body.add_widget(scroll)
        popup = Popup(title="Дата напоминания", content=body,
                      size_hint=(.94,.75), background="",
                      background_color=self.panel_color)
        def button(text, callback):
            btn = Button(text=text, background_normal="", background_color=self.soft_color,
                         color=self.ink)
            btn.bind(on_release=lambda *_: callback())
            return btn
        def select(day):
            date = datetime.date(state[0], state[1], day)
            if today <= date <= event_date:
                on_select(date); popup.dismiss()
        def move(delta):
            year, month = state
            month += delta
            if month < 1: month=12; year-=1
            if month > 12: month=1; year+=1
            first = datetime.date(year,month,1)
            if first > event_date or (year,month) < (today.year,today.month): return
            state[:] = [year,month]; draw()
        def draw():
            header.clear_widgets(); grid.clear_widgets()
            header.add_widget(button("‹", lambda: move(-1)))
            header.add_widget(Label(text=f"{state[1]:02d}.{state[0]}", color=self.ink))
            header.add_widget(button("›", lambda: move(1)))
            for name in ("Пн","Вт","Ср","Чт","Пт","Сб","Вс"):
                grid.add_widget(Label(text=name, color=self.ink,
                                      size_hint_y=None, height=dp(28)))
            self.fill_calendar_days(grid,state[0],state[1],select,
                                    selected_date=self.rem_custom_date,
                                    min_date=today,max_date=event_date)
        close = button("Закрыть", popup.dismiss)
        close.size_hint_y = None; close.height = dp(44)
        body.add_widget(close)
        draw(); self.fit_popup_to_window(popup, .94, .84); popup.open()

    def choose_event_date(self, field):# существующий календарь с сеткой дней

        try:
            day = datetime.datetime.strptime(field.value, "%d.%m.%Y").date()
        except ValueError:
            day = datetime.date.today()
        box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        header = BoxLayout(size_hint_y=None, height=dp(45))
        grid = GridLayout(cols=7, spacing=dp(2), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        sc = ScrollView()
        sc.add_widget(grid)
        box.add_widget(header); box.add_widget(sc)
        popup = Popup(title="Дата события", content=box, size_hint=(.92,.75),
                      background="", background_color=self.panel_color, title_color=self.ink)
        state=[day.year,day.month]
        close = Button(text="Закрыть", size_hint_y=None, height=dp(44), background_normal="", background_color=self.soft_color, color=self.ink)
        close.bind(on_release=lambda *_: popup.dismiss())
        box.add_widget(close)
        def draw():
            header.clear_widgets(); grid.clear_widgets()
            prev=self.action_button("‹",lambda: shift(-1))
            nxt=self.action_button("›",lambda: shift(1))
            title=self.action_button(f"{state[1]:02d}.{state[0]}",lambda: self.open_responsive_period_picker(state[0],state[1],set_period))
            title.size_hint_x=1
            header.add_widget(prev);header.add_widget(title);header.add_widget(nxt)
            for text in ("Пн","Вт","Ср","Чт","Пт","Сб","Вс"):
                grid.add_widget(Label(text=text,color=self.ink,size_hint_y=None,height=dp(30)))
            self.fill_calendar_days(grid,state[0],state[1],lambda n: pick(n), selected_date=day)
        def shift(delta):
            year=state[0]; month=state[1]+delta
            if month<1: year-=1;month=12
            if month>12: year+=1;month=1
            state[:]=[year,month];draw()
        def set_period(year,month):
            state[:]=[year,month];draw()
        def pick(n):
            field.value=f"{n:02d}.{state[1]:02d}.{state[0]}";popup.dismiss()
        draw();self.fit_popup_to_window(popup, .94, .84);popup.open()

    def load_pets_from_db(self):
        container = self.root.ids.pets_container
        container.clear_widgets()
        pets_from_db = self.db.get_all_pets()
        for pet_data in pets_from_db:
            self.add_record(container, pet_data['name'], f"{pet_data['breed']} • Профиль",
                            'dog-side', lambda pd=pet_data: self.open_pet_profile(pd))

    def set_photo_preview(self, widget, photo_bytes):
        if not photo_bytes:
            widget.texture = None
            widget.opacity = 0
            return
        texture = CoreImage(io.BytesIO(photo_bytes), ext="jpg").texture
        widget.texture = texture
        widget.opacity = 1

    @staticmethod
    def compress_photo(raw_bytes):# размер фотографии до записи в бд

        if not raw_bytes:
            raise ValueError("Пустой файл")
        if len(raw_bytes) > 30 * 1024 * 1024:
            raise ValueError("Исходное изображение превышает 30 МБ")
        with PILImage.open(io.BytesIO(raw_bytes)) as original:
            if original.format not in ("JPEG", "PNG", "WEBP", "BMP", "GIF"):
                raise ValueError("Выберите фотографию JPG, PNG или WebP")
            image = ImageOps.exif_transpose(original)
            image.thumbnail((1200, 1200), PILImage.Resampling.LANCZOS)
            # Прозрачные PNG конвертируем на белом фоне.
            if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
                rgba = image.convert("RGBA")
                background = PILImage.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")
            for quality in (85, 75, 65, 50):
                output = io.BytesIO()
                image.save(output, format="JPEG", quality=quality, optimize=True)
                result = output.getvalue()
                if len(result) <= 10 * 1024 * 1024:
                    return result
        raise ValueError("Не удалось сжать фото до 10 МБ")

    def accept_pet_photo(self, dialog, raw_bytes):
        if dialog is not self.content_cls:
            return  # диалог уже закрыт или заменён.
        try:
            photo = self.compress_photo(raw_bytes)
            dialog.photo_bytes = photo
            self.set_photo_preview(dialog.ids.pet_photo_preview, photo)
        except Exception as error:
            self.show_message(f"Не удалось открыть фотографию: {error}")

    def accept_selected_image(self, dialog, raw_bytes):
        if isinstance(dialog, AddDocDialog):
            self.accept_document_photo(dialog, raw_bytes)
        else:
            self.accept_pet_photo(dialog, raw_bytes)

    def choose_pet_photo(self, dialog):# системный выбор фото;  стандартный диалог файлов

        if platform == "android":
            self._choose_android_photo(dialog)
        else:
            self._choose_desktop_photo(dialog)

    def _choose_desktop_photo(self, dialog):# нативное окно с миниатюрами

        try:
            from tkinter import Tk, filedialog
            window = Tk()
            window.withdraw()
            window.attributes("-topmost", True)
            try:
                path = filedialog.askopenfilename(
                    parent=window,
                    title="Выберите документ" if isinstance(dialog, AddDocDialog) else "Выберите изображение",
                    filetypes=([("PDF и фотографии", "*.pdf *.jpg *.jpeg *.png *.webp *.bmp *.gif")] if isinstance(dialog, AddDocDialog) else []) + [("Фотографии", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"),
                               ("Все файлы", "*.*")],
                )
            finally:
                window.destroy()
            if path:
                if os.path.getsize(path) > 30 * 1024 * 1024:
                    raise ValueError("Файл больше 30 МБ")
                with open(path, "rb") as image_file:
                    self.accept_selected_image(dialog, image_file.read())
        except Exception as error:
            self.show_message(f"Ошибка выбора фото: {error}")

    def _choose_android_photo(self, dialog):
        try:
            from jnius import autoclass
            from android import activity
            Intent = autoclass("android.content.Intent")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            intent = Intent(Intent.ACTION_GET_CONTENT)
            intent.setType("*/*" if isinstance(dialog, AddDocDialog) else "image/*")
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            # системные галерея/файлы.
            self._photo_request_code = 6817
            self._photo_dialog = dialog
            if getattr(self, "_photo_callback", None):
                activity.unbind(on_activity_result=self._photo_callback)
            self._photo_callback = self._on_android_photo_result
            activity.bind(on_activity_result=self._photo_callback)
            PythonActivity.mActivity.startActivityForResult(intent, self._photo_request_code)
        except Exception as error:
            self.show_message(f"Не удалось открыть галерею: {error}")

    def _on_android_photo_result(self, request_code, result_code, intent):
        if request_code != getattr(self, "_photo_request_code", None):
            return
        from android import activity
        activity.unbind(on_activity_result=self._photo_callback)
        self._photo_callback = None
        if result_code != -1 or intent is None:
            return  # пользователь отменил выбор.
        dialog = self._photo_dialog
        try:
            from jnius import autoclass, jarray
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            resolver = PythonActivity.mActivity.getContentResolver()
            uri = intent.getData()  # content:// URI, не путь к файлу
            if uri is None:
                raise ValueError("Фотография не выбрана")
            stream = resolver.openInputStream(uri)
            if stream is None:
                raise ValueError("Нет доступа к изображению")
            try:
                buffer = jarray('b')(8192)
                output = io.BytesIO()
                while True:
                    count = stream.read(buffer)
                    if count == -1:
                        break
                    if count > 0:
                        output.write(bytes((int(value) & 255) for value in buffer[:count]))
                    if output.tell() > 30 * 1024 * 1024:
                        raise ValueError("Исходное изображение больше 30 МБ")
                raw = output.getvalue()
            finally:
                stream.close()
            Clock.schedule_once(lambda _dt: self.accept_selected_image(dialog, raw), 0)
        except Exception as error:
            Clock.schedule_once(lambda _dt, msg=str(error): self.show_message(f"Ошибка загрузки: {msg}"), 0)

    def open_birth_calendar(self, form):#тот же календарь, что во вкладке Календарь, но для даты рождения

        today = datetime.date.today()
        try:
            selected = datetime.datetime.strptime(
                form.ids.pet_birth_field.value.strip(), "%d.%m.%Y"
            ).date()
            if selected > today:
                selected = today
        except ValueError:
            selected = today

        state = {"year": selected.year, "month": selected.month}
        months = ("", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
                  "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь")
        body = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        with body.canvas.before:
            Color(*self.panel_color)
            body_bg = Rectangle(pos=body.pos, size=body.size)
        body.bind(pos=lambda obj, _: setattr(body_bg, "pos", obj.pos),
                  size=lambda obj, _: setattr(body_bg, "size", obj.size))
        header = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(4))
        grid = GridLayout(cols=7, spacing=dp(4), size_hint=(1, None))
        grid.bind(minimum_height=grid.setter("height"))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(grid)
        footer = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        popup = Popup(title="Дата рождения", content=body,
                      size_hint=(None, None), auto_dismiss=True,
                      background="", background_color=self.panel_color,
                      title_color=self.ink,
                      separator_color=self.accent)

        def fit_popup(*_):
            popup.size = (min(Window.width * .94, dp(410)),
                          min(Window.height * .90, dp(465)))

        popup.bind(on_dismiss=lambda *_: Window.unbind(on_resize=fit_popup))
        Window.bind(on_resize=fit_popup)
        fit_popup()

        def make_button(text, callback, style="text"):
            btn = Button(text=text, font_size=sp(15)*self.font_scale, bold=(style == "filled"),
                         background_normal="", background_down="",
                         background_color=self.accent if style == "filled"
                                          else self.soft_color,
                         color=self.accent_text_color if style == "filled"
                               else self.ink)
            btn.bind(on_release=lambda *_: callback())
            return btn

        def select_day(day):
            value = datetime.date(state["year"], state["month"], day)
            if value > today:
                return
            form.ids.pet_birth_field.value = value.strftime("%d.%m.%Y")
            form.ids.pet_birth_field.error = False
            popup.dismiss()

        def change_month(delta):
            y, m = state["year"], state["month"] + delta
            if m == 0:
                y, m = y - 1, 12
            elif m == 13:
                y, m = y + 1, 1
            if 1900 <= y <= today.year and (y, m) <= (today.year, today.month):
                state["year"], state["month"] = y, m
                render()

        def choose_period():
            def apply_period(year, month):
                if (year, month) > (today.year, today.month):
                    self.show_message("Дата рождения не может быть в будущем")
                    return False
                state["year"], state["month"] = year, month
                render()
                return True
            self.open_responsive_period_picker(state["year"], state["month"], apply_period,
                                               title="Месяц и год рождения", min_year=1900,
                                               max_year=today.year)

        prev_btn = make_button("‹", lambda: change_month(-1))
        prev_btn.size_hint_x = .17
        period_btn = make_button("", choose_period)
        period_btn.size_hint_x = .66
        next_btn = make_button("›", lambda: change_month(1))
        next_btn.size_hint_x = .17
        header.add_widget(prev_btn)
        header.add_widget(period_btn)
        header.add_widget(next_btn)

        def render():
            period_btn.text = f"{months[state['month']]} {state['year']}"
            grid.clear_widgets()
            for name in ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"):
                label = Label(text=name, size_hint_y=None, height=dp(30),
                              font_size=sp(12)*self.font_scale, color=self.ink,
                              halign="center", valign="middle")
                label.bind(size=lambda widget, _: setattr(widget, "text_size", widget.size))
                grid.add_widget(label)
            self.fill_calendar_days(
                grid, state["year"], state["month"], select_day,
                selected_date=selected, max_date=today
            )

        today_btn = make_button("Сегодня", lambda: select_today(), "filled")
        cancel_btn = make_button("Отмена", popup.dismiss)
        today_btn.size_hint_x = .5
        cancel_btn.size_hint_x = .5
        footer.add_widget(today_btn)
        footer.add_widget(cancel_btn)

        def select_today():
            state["year"], state["month"] = today.year, today.month
            select_day(today.day)

        body.add_widget(header)
        body.add_widget(scroll)
        body.add_widget(footer)
        render()
        popup.open()

    def open_responsive_period_picker(self, year, month, on_apply,
                                      title="Выберите месяц и год", min_year=1900,
                                      max_year=2100):
        #светлый адаптивный выбор периода для обоих календарей
        state = {"year": year, "month": month}
        months = ("Янв", "Фев", "Мар", "Апр", "Май", "Июн",
                  "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек")
        body = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        with body.canvas.before:
            Color(*self.panel_color)
            bg = Rectangle(pos=body.pos, size=body.size)
        body.bind(pos=lambda obj, _: setattr(bg, "pos", obj.pos),
                  size=lambda obj, _: setattr(bg, "size", obj.size))
        header = BoxLayout(size_hint_y=None, height=dp(45), spacing=dp(5))
        def button(text, callback, selected=False):
            b = Button(text=text, font_size=sp(14)*self.font_scale, bold=selected,
                       background_normal="", background_down="",
                       background_color=self.accent if selected else self.soft_color,
                       color=self.accent_text_color if selected else self.ink)
            b.bind(on_release=lambda *_: callback())
            return b
        year_label = Label(text=str(year), color=self.ink,
                           bold=True, font_size=sp(19)*self.font_scale)
        def change_year(delta):
            state["year"] = max(min_year, min(max_year, state["year"] + delta))
            year_label.text = str(state["year"])
        header.add_widget(button("‹", lambda: change_year(-1)))
        header.add_widget(year_label)
        header.add_widget(button("›", lambda: change_year(1)))
        month_grid = GridLayout(cols=3, spacing=dp(6), size_hint=(1, None))
        month_grid.bind(width=lambda obj, w: setattr(obj, "height", max(dp(128),
                            (w - dp(12)) / 3 * 4 * .54 + dp(18))))
        def pick_month(m):
            state["month"] = m
            render_months()
        def render_months():
            month_grid.clear_widgets()
            for m, name in enumerate(months, 1):
                month_grid.add_widget(button(name, lambda m=m: pick_month(m), m == state["month"]))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(month_grid)
        footer = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        popup = Popup(title=title, content=body, size_hint=(None, None),
                      background="", background_color=self.panel_color,
                      title_color=self.ink,
                      separator_color=self.accent)
        def fit(*_):
            popup.size = (min(Window.width * .94, dp(355)),
                          min(Window.height * .90, dp(370)))
        Window.bind(on_resize=fit)
        popup.bind(on_dismiss=lambda *_: Window.unbind(on_resize=fit))
        def apply():
            if on_apply(state["year"], state["month"]) is not False:
                popup.dismiss()
        footer.add_widget(button("Отмена", popup.dismiss))
        footer.add_widget(button("Применить", apply, True))
        body.add_widget(header)
        body.add_widget(scroll)
        body.add_widget(footer)
        render_months()
        fit()
        popup.open()

    def fill_calendar_days(self, grid, year, month, on_day,
                           selected_date=None, max_date=None, event_days=None, min_date=None):
        # компактные и читаемые ячейки для обоих календарей
        event_days = set(event_days or [])
        # размер ячейки рассчитывается от фактической ширины календаря благодаря этому сетка не вылезает за края узкого окна
        def cell_height(width):
            gap = dp(4) * 6
            return min(dp(44), max(dp(18), (width - gap) / 7))

        for week in calendar.monthcalendar(year, month):
            for day in week:
                if day == 0:
                    button = Button(text="", disabled=True)
                    button.background_normal = ""
                    button.background_disabled_normal = ""
                    button.background_color = (0, 0, 0, 0)
                else:
                    date = datetime.date(year, month, day)
                    is_event = day in event_days
                    is_selected = date == selected_date
                    is_today = date == datetime.date.today()
                    button = Button(text=str(day))
                    button.background_normal = ""
                    button.background_disabled_normal = ""
                    if is_selected:
                        button.background_color=self.accent
                        button.color = self.accent_text_color
                    elif is_event:
                        button.background_color=self.soft_color
                        button.color=self.ink
                    else:
                        button.background_color=self.soft_color
                        button.color=self.ink
                    button.bold = is_today or is_selected
                    button.disabled = ((max_date is not None and date > max_date) or
                                       (min_date is not None and date < min_date))
                    if button.disabled:
                        button.color=self.ink
                        button.background_color=self.soft_color
                    button.bind(on_release=lambda _btn, d=day: on_day(d))
                button.size_hint_y = None
                button.font_size = sp(12 if grid.width < dp(280) else 14)*self.font_scale
                button.height = cell_height(grid.width)
                grid.bind(width=lambda instance, width, btn=button: setattr(
                    btn, "height", cell_height(width)))
                grid.add_widget(button)

    def open_add_pet_dialog(self, editing=False):
        if not editing and len(self.db.get_all_pets()) >= 1:
            self.show_message("В рамках MVP доступен 1 профиль.")
            return
        self.edit_mode = editing
        self.content_cls = AddPetDialog()
        self.content_cls.photo_bytes = None
        if editing:
            pet = self.db.get_pet(self.current_pet_id)
            if not pet:
                return
            self.content_cls.ids.pet_name_field.text = pet["name"]
            self.content_cls.ids.pet_breed_field.text = pet["breed"] or ""
            birth_text = str(pet["birth"])
            try:
                birth_text = datetime.date.fromisoformat(birth_text).strftime("%d.%m.%Y")
            except ValueError:
                pass
            self.content_cls.ids.pet_birth_field.value = birth_text
            self.content_cls.ids.pet_health_field.text = pet["health"] or ""
            self.content_cls.photo_bytes = pet["photo_blob"]
            self.set_photo_preview(self.content_cls.ids.pet_photo_preview, pet["photo_blob"])
        self.dialog = MDDialog(
            MDDialogHeadlineText(text="Редактировать питомца" if editing else "Добавить питомца"),
            self.responsive_dialog_content(self.content_cls),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda *_: self.dialog.dismiss()),
                MDButton(MDButtonText(text="Сохранить" if editing else "Создать"), style="text", on_release=self.save_new_pet),
                spacing="8dp",
            ),
        )
        self.fit_dialog_to_window(self.dialog)
        self.dialog.open()

    def save_new_pet(self, *args):
        fields = self.content_cls.ids
        name = fields.pet_name_field.text.strip()
        breed = fields.pet_breed_field.text.strip()
        birth = fields.pet_birth_field.value.strip()
        health = fields.pet_health_field.text.strip()

        # сначала снимаем старые индикаторы ошибок
        for field in (fields.pet_name_field, fields.pet_breed_field,
                      fields.pet_birth_field, fields.pet_health_field):
            field.error = False

        if not 1 <= len(name) <= 50 or any(ord(ch) < 32 for ch in name):
            fields.pet_name_field.error = True
            self.show_message("Кличка обязательна: от 1 до 50 символов")
            return
        if len(breed) > 100 or any(ord(ch) < 32 for ch in breed):
            fields.pet_breed_field.error = True
            self.show_message("Вид / порода: не более 100 символов")
            return
        if len(health) > 500:
            fields.pet_health_field.error = True
            self.show_message("Особенности: не более 500 символов")
            return
        try:
            born = datetime.datetime.strptime(birth, "%d.%m.%Y").date()
            if born > datetime.date.today():
                raise ValueError("Будущая дата")
        except ValueError:
            fields.pet_birth_field.error = True
            self.show_message("Выберите дату рождения в календаре (не в будущем)")
            return

        photo = self.content_cls.photo_bytes
        if photo is not None and len(photo) > 10 * 1024 * 1024:
            self.show_message("Сжатая фотография превышает 10 МБ")
            return
        try:
            if self.edit_mode:
                self.db.update_pet(self.current_pet_id, name, breed or "Не указана",
                                   born.isoformat(), health or "Особенностей нет", photo)
            else:
                self.current_pet_id = self.db.add_pet(
                    name, "Домашнее животное", breed or "Не указана",
                    born.isoformat(), health or "Особенностей нет", photo)
        except sqlite3.Error as error:
            self.show_message(f"Не удалось сохранить профиль: {error}")
            return
        self.load_pets_from_db()
        self.dialog.dismiss()
        self.open_pet_profile(self.db.get_pet(self.current_pet_id))
        self.show_message("Профиль сохранён")

    def confirm_delete_pet(self):
        if not self.current_pet_id:
            return
        confirm = MDDialog(
            MDDialogHeadlineText(text="Удалить профиль и все связанные документы, события и задачи?"),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda *_: confirm.dismiss()),
                MDButton(MDButtonText(text="Удалить"), style="text", on_release=lambda *_: self.delete_current_pet(confirm)),
                spacing="8dp",
            ),
        )
        confirm.open()

    def delete_current_pet(self, dialog):
        self.db.delete_pet(self.current_pet_id)
        self.current_pet_id = None
        dialog.dismiss()
        self.load_pets_from_db()
        self.root.ids.screen_manager.current = "pets_list_screen"
        self.show_message("Профиль удалён")

    def open_pet_profile(self, pet_data):
        self.current_pet_id = int(pet_data['id'])
        pet_data = self.db.get_pet(self.current_pet_id)
        self.root.ids.profile_title_label.text = f"{pet_data['name']} ({pet_data['breed']})"
        self.root.ids.card_name_label.text = f"Кличка: {pet_data['name']}"
        self.root.ids.card_breed_label.text = f"Порода: {pet_data['breed']}"
        birth_text = str(pet_data['birth'])
        try:
            birth_text = datetime.date.fromisoformat(birth_text).strftime("%d.%m.%Y")
        except ValueError:
            pass
        self.root.ids.card_birth_label.text = f"Дата рождения: {birth_text}"
        self.root.ids.card_health_label.text = f"Особенности: {pet_data['health']}"
        self.set_photo_preview(self.root.ids.profile_photo, pet_data['photo_blob'])
        now = datetime.datetime.now()
        self.cal_year = now.year
        self.cal_month = now.month
        self.selected_date = now.strftime("%Y-%m-%d")
        self.load_docs_from_db()
        self.load_care_tasks_from_db()
        self.load_calendar_grid()
        self.load_reminders_from_db()
        self.refresh_overview()
        self.root.ids.screen_manager.current = 'pet_profile_screen'

    # управление напоминаниями!!
    def load_reminders_from_db(self):
        container = self.root.ids.reminders_container
        container.clear_widgets()
        if not self.current_pet_id:
            return

        events = self.db.get_events_by_pet(self.current_pet_id)
        reminders = [
            e for e in events
            if e['reminder_time']
               or "Напоминание" in e['type']
        ]

        if not reminders:
            empty_item = MDListItem()
            empty_item.add_widget(MDListItemHeadlineText(text="Напоминаний пока нет"))
            empty_item.add_widget(MDListItemSupportingText(text="Нажмите «+», чтобы создать первое"))
            container.add_widget(empty_item)
            return

        for rem in reminders:
            is_on=bool(rem['is_notified'])
            line=self.record_row()
            rule = rem.get('repeat_rule') or 'Один раз'
            if rule.startswith('WEEKDAYS:'):
                names = ('Пн','Вт','Ср','Чт','Пт','Сб','Вс')
                try: rule = 'По дням: ' + ', '.join(names[int(i)] for i in rule.split(':',1)[1].split(','))
                except (ValueError,IndexError): rule = 'По выбранным дням'
            elif rule.startswith('DATE:'): rule = 'Дата: ' + self.display_date(rule.split(':',1)[1])
            rem_time = rem['reminder_time'] or rem['time']
            rem_date = rem['reminder_date'] or rem['date']

            item = self.record_content(
                f"{rem_time} — {rem['title']}",
                f"{self.display_date(rem_date)} • {rule}",
                "bell-ring" if is_on else "bell-off-outline",
                lambda eid=rem['id']: self.open_add_reminder_dialog(edit_id=eid)
            )
            line.add_widget(item)
            line.add_widget(self.action_button("Вкл" if is_on else "Выкл",lambda eid=rem['id'],on=is_on:self.toggle_reminder_active(eid,on)))
            line.add_widget(
                self.action_button(
                    "Удалить",
                    lambda eid=rem['id'], title=rem['title']:
                    self.confirm_record_delete(
                        title,
                        lambda: self.remove_reminder(eid)
                    )
                )
            )
            self.finish_record(container, line, item)

    def remove_reminder(self, event_id):
        self.db.delete_reminder(
            event_id,
            self.current_pet_id
        )

        self.load_reminders_from_db()
        self.load_calendar_grid()
        self.refresh_overview()
    def toggle_reminder_active(self, event_id, is_currently_on):
        new_state = 0 if is_currently_on else 1
        self.db.set_event_reminder(event_id, new_state)
        self.load_reminders_from_db()
        self.refresh_overview()

    def open_add_reminder_dialog(self, preset_date=None, edit_id=None):
        self.rem_content_cls = AddReminderDialog()
        self.edit_reminder_id=edit_id
        self.rem_content_cls.ids.rem_time_field.value=""
        self.rem_content_cls.ids.rem_repeat_field.value=""
        self.rem_weekdays = set()
        self.rem_custom_date = None
        now = datetime.datetime.now()
        self.rem_selected_date = preset_date or now.strftime("%Y-%m-%d")
        if self.rem_selected_date < now.date().isoformat():
            self.rem_selected_date = now.date().isoformat()
        self.rem_cal_year, self.rem_cal_month = map(int, self.rem_selected_date.split("-")[:2])
        self.linked_event_id = None
        if edit_id is not None:
            event=self.db.get_event(edit_id,self.current_pet_id)
            if not event:return
            self.rem_selected_date=max(event[1], datetime.date.today().isoformat())
            self.rem_cal_year,self.rem_cal_month=map(int,self.rem_selected_date.split("-")[:2])
            self.rem_content_cls.ids.rem_title_field.text=event[0]
            if event[3] != "Напоминание (автономное)":
                self.linked_event_id = edit_id
                self.rem_content_cls.ids.rem_time_field.value = event[7] or ""
            else:
                self.rem_content_cls.ids.rem_time_field.value = event[2]
            rule = event[5] or "Разово"
            if rule.startswith("WEEKDAYS:"):
                self.rem_weekdays = {int(n) for n in rule.split(":",1)[1].split(",") if n.isdigit() and 0 <= int(n) <= 6}
                rule = "Выбор дней недели"
            elif rule.startswith("DATE:"):
                try: self.rem_custom_date = datetime.date.fromisoformat(rule.split(":",1)[1])
                except ValueError: self.rem_custom_date = None
                rule = "Установить дату"
            elif rule in ("Разово", "Один раз"): rule = "Один раз"
            elif rule in ("Ежедневно", "Каждый день"): rule = "Каждый день"
            self.rem_content_cls.ids.rem_repeat_field.value = rule
        self.update_repeat_summary()
        self.render_rem_step_calendar()

        self.rem_dialog = MDDialog(
            MDDialogHeadlineText(text="Изменить напоминание" if edit_id else "Новое напоминание"),
            self.responsive_dialog_content(self.rem_content_cls),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda x: self.rem_dialog.dismiss()),
                MDButton(MDButtonText(text="Сохранить"), style="text", on_release=self.save_reminder_from_wizard),
                spacing="8dp",
            ),
        )
        self.fit_dialog_to_window(self.rem_dialog)
        self.rem_dialog.open()

    def render_rem_step_calendar(self):
        self.rem_content_cls.ids.rem_step_title_label.text = f"Шаг 1. Дата: {self.display_date(self.rem_selected_date)}"
        box = self.rem_content_cls.ids.rem_dynamic_content
        box.clear_widgets()

        nav_box = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(4))
        def nav_button(text, callback):
            b = Button(text=text, background_normal="", background_down="",
                       background_color=self.soft_color, color=self.ink,
                       font_size=sp(13)*self.font_scale)
            b.bind(on_release=lambda *_: callback())
            return b
        prev = nav_button("‹", self.rem_prev_month)
        prev.size_hint_x = .16
        title = nav_button(f"{self.rem_cal_month:02d}.{self.rem_cal_year}",
                           lambda: self.open_responsive_period_picker(
                               self.rem_cal_year, self.rem_cal_month,
                               self.set_reminder_period, title="Период напоминания"))
        title.size_hint_x = .68
        nxt = nav_button("›", self.rem_next_month)
        nxt.size_hint_x = .16
        for widget in (prev, title, nxt):
            nav_box.add_widget(widget)
        box.add_widget(nav_box)

        grid = GridLayout(cols=7, spacing=dp(3), size_hint=(1, None))
        grid.bind(minimum_height=grid.setter("height"))
        for day_name in ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"):
            lbl = Label(text=day_name, color=self.ink,
                        font_size=sp(11)*self.font_scale, size_hint_y=None, height=dp(24))
            grid.add_widget(lbl)
        active_days = self.db.get_calendar_event_dates_by_month(
            self.current_pet_id, self.rem_cal_year, self.rem_cal_month)
        try:
            selected = datetime.date.fromisoformat(self.rem_selected_date)
        except ValueError:
            selected = None
        self.fill_calendar_days(
            grid, self.rem_cal_year, self.rem_cal_month,
            lambda day: self.on_rem_date_chosen(
                f"{self.rem_cal_year}-{self.rem_cal_month:02d}-{day:02d}"),
            selected_date=selected, event_days=active_days,
            min_date=datetime.date.today())
        box.add_widget(grid)

        next_step_btn = MDButton(
            MDButtonText(text="Далее"),
            style="filled", size_hint_x=1, size_hint_y=None, height="40dp",
            on_release=lambda x: self.render_rem_step_branch(self.rem_selected_date)
        )
        box.add_widget(next_step_btn)

    def set_reminder_period(self, year, month):
        if (year, month) < (datetime.date.today().year, datetime.date.today().month):
            self.show_message("Прошедшие месяцы недоступны")
            return False
        self.rem_cal_year, self.rem_cal_month = year, month
        self.render_rem_step_calendar()

    def rem_prev_month(self):
        if (self.rem_cal_year, self.rem_cal_month) <= (datetime.date.today().year, datetime.date.today().month):
            return
        self.rem_cal_month -= 1
        if self.rem_cal_month < 1:
            self.rem_cal_month = 12
            self.rem_cal_year -= 1
        self.render_rem_step_calendar()

    def rem_next_month(self):
        self.rem_cal_month += 1
        if self.rem_cal_month > 12:
            self.rem_cal_month = 1
            self.rem_cal_year += 1
        self.render_rem_step_calendar()

    def on_rem_date_chosen(self, date_str):
        if date_str < datetime.date.today().isoformat():
            self.show_message("Прошедшие даты недоступны")
            return
        self.rem_selected_date = date_str
        if self.rem_content_cls.ids.rem_repeat_field.value == "Установить дату":
            self.rem_content_cls.ids.rem_repeat_field.value = "Установить дату"
        if self.rem_custom_date and self.rem_custom_date > datetime.date.fromisoformat(date_str):
            self.rem_custom_date = None
        self.update_repeat_summary()
        self.render_rem_step_calendar()

    def render_rem_step_branch(self, date_str):
        if date_str < datetime.date.today().isoformat():
            self.show_message("Нельзя создать напоминание в прошлом")
            self.render_rem_step_calendar()
            return
        self.rem_content_cls.ids.rem_step_title_label.text = f"Шаг 2. События: {self.display_date(date_str)}"
        box = self.rem_content_cls.ids.rem_dynamic_content
        box.clear_widgets()

        events = self.db.get_calendar_events_by_date(self.current_pet_id, date_str)

        def choice_button(label, callback):
            btn = Button(text=label, size_hint=(1, None), height=dp(86),
                         background_normal="", background_color=self.soft_color,
                         color=self.ink, font_size=sp(14)*self.font_scale,
                         halign="center", valign="middle")
            btn.bind(size=lambda widget, size: setattr(widget, "text_size", (max(dp(40), size[0]-dp(22)), max(dp(45), size[1]-dp(12)))))
            btn.bind(on_release=lambda *_: callback())
            return btn

        if events:
            lbl = MDLabel(text="Найдены события в истории. Выберите нужное:", font_style="Body", role="small", size_hint_y=None, height=dp(65))
            box.add_widget(lbl)
            for ev in events:
                btn = choice_button(f"Привязать: {ev['title']} ({ev['time']})", lambda e=ev: self.select_event_and_back(e))
                box.add_widget(btn)

            free_btn = choice_button("Или создать автономную задачу (без истории)", lambda: self.set_autonomous_mode())
            box.add_widget(free_btn)
        else:
            lbl = MDLabel(text="На этот день нет записей в истории календаря.\nХотите создать событие в истории?", font_style="Body", role="small", size_hint_y=None, height=dp(84))
            box.add_widget(lbl)

            yes_btn = choice_button("Да, создать в календаре (с возвратом)", lambda: self.go_create_event_from_wizard(date_str))
            no_btn = choice_button("Нет, только автономное напоминание", lambda: self.set_autonomous_mode())
            box.add_widget(yes_btn)
            box.add_widget(no_btn)

        back_btn = choice_button("<- Назад к календарю", lambda: self.render_rem_step_calendar())
        box.add_widget(back_btn)

    def select_event_and_back(self, ev):
        self.linked_event_id = ev['id']
        self.rem_content_cls.ids.rem_title_field.text = ev['title']
        self.rem_content_cls.ids.rem_time_field.value = ""
        self.render_rem_step_calendar()
        self.show_message(f"Привязано к: {ev['title']}")

    def set_autonomous_mode(self):
        self.linked_event_id = None
        self.render_rem_step_calendar()
        self.show_message("Выбран режим автономного напоминания")

    def go_create_event_from_wizard(self, date_str):
        self.rem_dialog.dismiss()
        self.open_add_event_dialog(preset_date=date_str, return_to_reminder=True)

    def save_reminder_from_wizard(self, *args):
        title = self.rem_content_cls.ids.rem_title_field.text.strip()
        if not title:
            self.show_message("Введите название напоминания"); return
        time_val = self.rem_content_cls.ids.rem_time_field.value.strip()
        if not self.valid_time(time_val):
            self.show_message("Время напоминания должно быть в формате ЧЧ:ММ")
            return
        if self.rem_selected_date < datetime.date.today().isoformat():
            self.show_message("Дата напоминания не может быть в прошлом")
            return
        if (self.rem_selected_date == datetime.date.today().isoformat() and
            time_val <= datetime.datetime.now().strftime("%H:%M")):
            self.show_message("Время напоминания сегодня должно быть в будущем")
            return
        mode = self.rem_content_cls.ids.rem_repeat_field.value.strip()
        if mode == "Один раз": repeat_val = "Один раз"
        elif mode == "Каждый день": repeat_val = "Каждый день"
        elif mode == "Выбор дней недели":
            if not self.rem_weekdays:
                self.show_message("Выберите хотя бы один день недели"); return
            repeat_val = "WEEKDAYS:" + ",".join(map(str, sorted(self.rem_weekdays)))
        elif mode == "Установить дату":
            if not self.rem_custom_date or not datetime.date.today() <= self.rem_custom_date <= datetime.date.fromisoformat(self.rem_selected_date):
                self.show_message("Дата должна быть от сегодня до даты события"); return
            if (self.rem_custom_date == datetime.date.today() and
                time_val <= datetime.datetime.now().strftime("%H:%M")):
                self.show_message("Время напоминания сегодня должно быть в будущем"); return
            repeat_val = "DATE:" + self.rem_custom_date.isoformat()
        else:
            self.show_message("Выберите периодичность"); return
        # определяем дату напоминания
        reminder_date = self.rem_selected_date

        if mode == "Установить дату":
            reminder_date = self.rem_custom_date.isoformat()

        # проверяем время относительно мероприятия
        if self.linked_event_id:
            event = self.db.get_event(
                self.linked_event_id,
                self.current_pet_id
            )

            if event:
                event_datetime = datetime.datetime.fromisoformat(
                    event[1] + "T" + event[2]
                )

                reminder_datetime = datetime.datetime.fromisoformat(
                    reminder_date + "T" + time_val
                )

                if reminder_datetime >= event_datetime:
                    self.show_message(
                        "Напоминание должно быть раньше мероприятия"
                    )
                    return
        def commit():
            if self.edit_reminder_id:
                event = self.db.get_event(
                    self.edit_reminder_id,
                    self.current_pet_id
                )

                if event[3] == "Напоминание (автономное)":
                    self.db.edit_event(
                        self.edit_reminder_id,
                        self.current_pet_id,
                        title,
                        self.rem_selected_date,
                        time_val,
                        repeat_val
                    )
                else:
                    self.db.set_event_reminder(
                        self.edit_reminder_id,
                        event[4],
                        reminder_time=time_val,
                        reminder_date=reminder_date
                    )

                    with self.db.get_connection() as conn:
                        conn.execute(
                            "UPDATE events SET repeat_rule=? WHERE event_id=? AND pet_id=?",
                            (repeat_val, self.edit_reminder_id, self.current_pet_id)
                        )
            elif self.linked_event_id:
                self.db.set_event_reminder(
                    self.linked_event_id,
                    1,
                    reminder_time=time_val,
                    reminder_date=reminder_date
                )
                with self.db.get_connection() as conn:
                    conn.execute("UPDATE events SET repeat_rule=? WHERE event_id=? AND pet_id=?",(repeat_val,self.linked_event_id,self.current_pet_id))
            else:
                ev_type = "Напоминание (автономное)"
                conn = self.db.get_connection()
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO events (pet_id, title, event_date, event_time, event_type, is_notified, repeat_rule) 
                    VALUES (?, ?, ?, ?, ?, 1, ?);
                """, (self.current_pet_id, self.db.security.encrypt(title), self.rem_selected_date, time_val, ev_type, repeat_val))
                conn.commit()
                conn.close()

            self.load_reminders_from_db()
            self.load_calendar_grid()
            self.refresh_overview()
            self.rem_dialog.dismiss()
            self.show_message(f"Напоминание «{title}» сохранено!")
        self.confirm_time_conflict(time_val, 'Напоминание', commit,
                                   exclude_event=self.edit_reminder_id or self.linked_event_id)


    # документы, календарь, уход
    def load_docs_from_db(self):
        container = self.root.ids.docs_container
        container.clear_widgets()
        if not self.current_pet_id:
            return
        docs = self.db.get_documents_by_pet(self.current_pet_id)
        if not docs:
            self.add_record(container, 'Документов пока нет')
        for doc in docs:
            self.add_record(container, doc['title'],
                            f"Добавлен: {self.display_date(doc['upload_date'])} • Нажмите для просмотра",
                            'image-outline' if doc['has_image'] else 'file-document-outline',
                            lambda did=doc['id']: self.open_document(did))

    def accept_document_photo(self, dialog, raw_bytes):
        if dialog is not getattr(self, "doc_content_cls", None):
            return
        try:
            # Документы с более высоким разрешением, чем для аватара
            if raw_bytes.lstrip().startswith(b"%PDF-"):
                from pdf_export import validate_pdf
                reader = validate_pdf(raw_bytes)
                dialog.pdf_blob = raw_bytes
                dialog.image_blob = None
                self.set_photo_preview(dialog.ids.doc_image_preview, None)
                dialog.ids.doc_format.text = f"PDF • {len(reader.pages)} стр."
                return
            image = self.compress_document_image(raw_bytes)
            dialog.pdf_blob = None
            dialog.ids.doc_format.text = "Фотография"
            dialog.image_blob = image
            self.set_photo_preview(dialog.ids.doc_image_preview, image)
        except Exception as error:
            self.show_message(f"Не удалось открыть документ: {error}")

    @staticmethod
    def compress_document_image(raw_bytes):
        if not raw_bytes or len(raw_bytes) > 30 * 1024 * 1024:
            raise ValueError("Размер исходного изображения должен быть до 30 МБ")
        with PILImage.open(io.BytesIO(raw_bytes)) as original:
            if original.format not in ("JPEG", "PNG", "WEBP", "BMP", "GIF"):
                raise ValueError("Поддерживаются JPG, PNG и WebP")
            if original.width * original.height > 60000000:
                raise ValueError("Слишком большое разрешение изображения")
            image = ImageOps.exif_transpose(original)
            image.thumbnail((2400, 2400), PILImage.Resampling.LANCZOS)
            if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
                rgba = image.convert("RGBA")
                background = PILImage.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")
            for quality in (92, 85, 75, 65, 50):
                out = io.BytesIO()
                image.save(out, format="JPEG", quality=quality, optimize=True)
                if out.tell() <= 10 * 1024 * 1024:
                    return out.getvalue()
        raise ValueError("Изображение не удалось сжать до 10 МБ")

    def open_add_doc_dialog(self, doc_id=None):
        self.edit_doc_id = doc_id
        self.doc_content_cls = AddDocDialog()
        self.doc_content_cls.image_blob = None
        self.doc_content_cls.pdf_blob = None
        if doc_id is not None:
            doc = self.db.get_document(doc_id, self.current_pet_id)
            if not doc:
                self.show_message("Документ не найден")
                return
            self.doc_content_cls.ids.doc_title_field.text = doc["title"]
            if doc["pdf_blob"]:
                self.doc_content_cls.ids.doc_format.text = "PDF (сохранён)"
            if doc["image_blob"]:
                self.set_photo_preview(self.doc_content_cls.ids.doc_image_preview, doc["image_blob"])
        self.doc_dialog = MDDialog(
            MDDialogHeadlineText(text="Изменить документ" if doc_id else "Добавить документ"),
            self.responsive_dialog_content(self.doc_content_cls),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda *_: self.doc_dialog.dismiss()),
                MDButton(MDButtonText(text="Сохранить"), style="text", on_release=self.save_new_doc),
                spacing="8dp",
            ),
        )
        self.fit_dialog_to_window(self.doc_dialog)
        self.doc_dialog.open()

    def save_new_doc(self, *args):
        title = self.doc_content_cls.ids.doc_title_field.text.strip()
        blob = self.doc_content_cls.image_blob
        pdf = self.doc_content_cls.pdf_blob
        if not 1 <= len(title) <= 100:
            self.show_message("Название документа: от 1 до 100 символов")
            return
        if not self.edit_doc_id and not blob and not pdf:
            self.show_message("Выберите фото или PDF")
            return
        try:
            if pdf:
                if self.edit_doc_id:
                    self.db.update_document_pdf(self.edit_doc_id, self.current_pet_id, title, pdf)
                else:
                    self.db.add_document_pdf(self.current_pet_id, title, pdf)
            elif self.edit_doc_id:
                self.db.update_document_image(self.edit_doc_id, self.current_pet_id, title, blob)
            else:
                self.db.add_document_image(self.current_pet_id, title, blob)
        except sqlite3.Error as error:
            self.show_message(f"Ошибка сохранения документа: {error}")
            return
        self.doc_dialog.dismiss()
        self.load_docs_from_db()
        self.show_message("Документ сохранён")

    def open_document(self, doc_id):
        doc=self.db.get_document(doc_id,self.current_pet_id)
        if not doc:
            self.show_message("Документ не найден");return
        content=BoxLayout(orientation="vertical",spacing=dp(8),padding=dp(8))
        if doc["pdf_blob"]:
            try:
                import fitz
                pdf = fitz.open(stream=doc["pdf_blob"], filetype="pdf")
                page_index = [0]
                image = KivyImage(fit_mode="contain")
                content.add_widget(image)
                controls = BoxLayout(size_hint_y=None, height=dp(48))
                counter = Label(color=self.ink)
                def draw(delta=0):
                    page_index[0] = max(0, min(len(pdf)-1, page_index[0]+delta))
                    page = pdf[page_index[0]]
                    scale = min(2, 1800/max(page.rect.width, page.rect.height))
                    pix = page.get_pixmap(matrix=fitz.Matrix(scale,scale))
                    image.texture = CoreImage(io.BytesIO(pix.tobytes("png")), ext="png").texture
                    counter.text = f"{page_index[0]+1} / {len(pdf)}"
                for label, delta in (("‹",-1),("›",1)):
                    btn = Button(text=label)
                    btn.bind(on_release=lambda _, d=delta: draw(d))
                    controls.add_widget(btn)
                    if delta == -1: controls.add_widget(counter)
                content.add_widget(controls)
                draw()
            except Exception as error:
                content.add_widget(Label(text="Не удалось показать PDF: " + str(error), color=self.ink))
        elif doc["image_blob"]:
            texture=CoreImage(io.BytesIO(doc["image_blob"]),ext="jpg").texture
            from kivy.uix.stencilview import StencilView
            viewport=StencilView(size_hint=(1,1))
            scatter=Scatter(do_rotation=False,do_translation=True,do_scale=True,
                            scale_min=.05,scale_max=16,size_hint=(None,None),size=texture.size)
            image=KivyImage(texture=texture,size_hint=(None,None),size=texture.size)
            scatter.add_widget(image);viewport.add_widget(scatter)
            content.add_widget(viewport)
            initial=[1.0]
            def fit(*_):
                if viewport.width<=0 or viewport.height<=0:return
                scale=min(viewport.width/texture.width,viewport.height/texture.height)*.96
                scatter.scale=scale
                scatter.center=viewport.center
                initial[0]=scale
            viewport.bind(size=fit,pos=fit)
            controls=BoxLayout(size_hint_y=None,height=dp(48),spacing=dp(8))
            def zoom(mult):
                new=max(scatter.scale_min,min(scatter.scale_max,scatter.scale*mult))
                center=scatter.center
                scatter.scale=new
                scatter.center=center
            for label,fn in (("−",lambda:zoom(.7)),("По размеру",fit),("+",lambda:zoom(1.4))):
                btn=Button(text=label,background_normal="",background_color=self.soft_color,color=self.ink)
                btn.bind(on_release=lambda _w,fn=fn:fn())
                controls.add_widget(btn)
            content.add_widget(controls)
            Clock.schedule_once(lambda _dt:fit(),0)
        else:
            content.add_widget(Label(text="Документ сохранён только как путь к файлу.\nЗамените его фотографией через редактирование.",
                                     color=self.ink))
        actions=BoxLayout(size_hint_y=None,height=dp(46),spacing=dp(6))
        popup=Popup(title=doc["title"],content=content,size_hint=(.96,.94),
                    background="",background_color=self.panel_color,
                    title_color=self.ink,separator_color=self.accent)
        for label,fn in (("Изменить",lambda:(popup.dismiss(),self.open_add_doc_dialog(doc_id))),
                         ("Удалить",lambda:(popup.dismiss(),self.confirm_delete_document(doc_id))),
                         ("Закрыть",popup.dismiss)):
            btn=Button(text=label,background_normal="",background_color=self.accent,color=self.accent_text_color)
            btn.bind(on_release=lambda _w,fn=fn:fn())
            actions.add_widget(btn)
        content.add_widget(actions)
        popup.open()

    def export_current_pet(self):
        if not self.current_pet_id:
            self.show_message("Сначала откройте профиль питомца")
            return
        try:
            from pdf_export import export_pet
            if platform == "android":
                folder = os.path.join(self.user_data_dir, "exports")
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, "pet_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".pdf")
            else:
                from tkinter import Tk, filedialog
                window = Tk()
                window.withdraw()
                window.attributes("-topmost", True)
                try:
                    path = filedialog.asksaveasfilename(parent=window, defaultextension=".pdf", filetypes=[("PDF", "*.pdf")], initialfile="Любимец.pdf")
                finally:
                    window.destroy()
            if not path:
                return
            export_pet(self.db, self.current_pet_id, path)
            self.show_message("PDF сохранён: " + path)
        except Exception as error:
            self.show_message("Ошибка экспорта: " + str(error))

    def export_database_pdf(self):
        try:
            from pdf_export import export_database
            if platform == "android":
                folder = os.path.join(self.user_data_dir, "exports")
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, "database_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".pdf")
            else:
                from tkinter import Tk, filedialog
                window = Tk()
                window.withdraw()
                window.attributes("-topmost", True)
                try:
                    path = filedialog.asksaveasfilename(parent=window, defaultextension=".pdf", filetypes=[("PDF", "*.pdf")], initialfile="База данных.pdf")
                finally:
                    window.destroy()
            if not path:
                return
            export_database(self.db.db_name, path)
            self.show_message("PDF сохранён: " + path)
        except Exception as error:
            self.show_message("Ошибка экспорта: " + str(error))

    def confirm_delete_document(self, doc_id):
        confirm = MDDialog(
            MDDialogHeadlineText(text="Удалить этот документ без возможности восстановления?"),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda *_: confirm.dismiss()),
                MDButton(MDButtonText(text="Удалить"), style="text",
                         on_release=lambda *_: self.delete_document_confirmed(doc_id, confirm)),
                spacing="8dp",
            ),
        )
        confirm.open()

    def delete_document_confirmed(self, doc_id, dialog):
        self.db.delete_document(doc_id, self.current_pet_id)
        dialog.dismiss()
        self.load_docs_from_db()
        self.show_message("Документ удалён")

    def load_care_tasks_from_db(self):
        container = self.root.ids.care_tasks_container
        container.clear_widgets()
        if not self.current_pet_id: return
        tasks = self.db.get_care_tasks_by_pet(self.current_pet_id)
        now = datetime.datetime.now().strftime("%H:%M")
        tasks.sort(key=lambda t: (bool(t["is_completed"]) or t["time"] < now, t["time"]))
        for task in tasks:
            line = self.record_row()
            is_done = bool(task['is_completed'])
            item = self.record_content(task['name'], f"Время: {task['time']}", "checkbox-marked-circle" if is_done else "checkbox-blank-circle-outline", lambda tid=task['id'], status=is_done: self.toggle_task_status(tid,status))
            if is_done or task["time"] < now:
                item.opacity = .55
            line.add_widget(item)
            line.add_widget(self.action_button("Редактировать",lambda tid=task['id']: self.open_add_care_task_dialog(tid)))
            line.add_widget(self.action_button("Удалить",lambda tid=task['id'], name=task['name']: self.confirm_record_delete(name,lambda: self.remove_care_task(tid))))
            self.finish_record(container, line, item)

    def remove_care_task(self, task_id):
        self.db.delete_care_task(task_id,self.current_pet_id)
        self.load_care_tasks_from_db()
        self.refresh_overview()

    def toggle_task_status(self, task_id, current_status):
        self.db.update_task_status(task_id, 0 if current_status else 1)
        self.load_care_tasks_from_db()
        self.refresh_overview()

    def open_add_care_task_dialog(self, task_id=None):
        self.edit_task_id = task_id
        self.care_content_cls = AddCareTaskDialog()
        if task_id is not None:
            row=self.db.get_care_task(task_id,self.current_pet_id)
            if not row: return
            self.care_content_cls.ids.task_name_field.text=row[0]
            self.care_content_cls.ids.task_time_field.value=row[1]

        self.care_dialog = MDDialog(
            MDDialogHeadlineText(text="Изменить задачу" if task_id else "Добавить задачу ухода"),
            self.responsive_dialog_content(self.care_content_cls),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda x: self.care_dialog.dismiss()),
                MDButton(MDButtonText(text="Сохранить"), style="text", on_release=self.save_new_care_task),
                spacing="8dp"))
        self.fit_dialog_to_window(self.care_dialog)
        self.care_dialog.open()

    def save_new_care_task(self, *args):
        task_name=self.care_content_cls.ids.task_name_field.text.strip()
        task_time=self.care_content_cls.ids.task_time_field.value.strip()
        if not 1<=len(task_name)<=100:
            self.show_message("Введите название задачи (до 100 символов)");return
        if not self.valid_time(task_time):
            self.show_message("Выберите время задачи");return
        def commit():
            if self.edit_task_id:
                self.db.edit_care_task(self.edit_task_id, self.current_pet_id, task_name, task_time)
            else:
                self.db.add_care_task(self.current_pet_id, task_name, task_time)
            self.load_care_tasks_from_db()
            self.refresh_overview()
            self.care_dialog.dismiss()
        self.confirm_time_conflict(task_time, 'Уход', commit, exclude_task=self.edit_task_id)

    def load_calendar_grid(self):
        grid = self.root.ids.calendar_grid
        grid.clear_widgets()
        months_ru = ["", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
                     "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
        self.root.ids.calendar_month_label.text = f"{months_ru[self.cal_month]} {self.cal_year}"

        active_days = self.db.get_calendar_event_dates_by_month(self.current_pet_id, self.cal_year, self.cal_month)
        cal = calendar.monthcalendar(self.cal_year, self.cal_month)
        now = datetime.datetime.now()
        is_current_month = (now.year == self.cal_year and now.month == self.cal_month)

        self.fill_calendar_days(
            grid, self.cal_year, self.cal_month,
            lambda day: self.on_calendar_day_click(
                f"{self.cal_year}-{self.cal_month:02d}-{day:02d}"
            ),
            selected_date=datetime.date.fromisoformat(self.selected_date),
            event_days=active_days,
        )
        self.load_events_for_selected_date()

    def prev_month(self):
        self.cal_month -= 1
        if self.cal_month < 1:
            self.cal_month = 12
            self.cal_year -= 1
        self.load_calendar_grid()

    def next_month(self):
        self.cal_month += 1
        if self.cal_month > 12:
            self.cal_month = 1
            self.cal_year += 1
        self.load_calendar_grid()

    def on_calendar_day_click(self, date_str):
        self.selected_date = date_str
        self.load_calendar_grid()
        events = self.db.get_calendar_events_by_date(self.current_pet_id, date_str)
        if not events:
            self.open_add_event_dialog(preset_date=date_str)

    def load_events_for_selected_date(self):
        container=self.root.ids.day_events_container
        container.clear_widgets()
        self.root.ids.selected_date_label.text=f"События на {self.display_date(self.selected_date)}:"
        events=self.db.get_calendar_events_by_date(self.current_pet_id,self.selected_date)
        if not events:
            item=MDListItem();item.add_widget(MDListItemHeadlineText(text="На этот день ничего не запланировано"))
            container.add_widget(item);return
        for event in events:
            line=self.record_row()
            item=self.record_content(event['title'], f"{event['time']} • {event['type']}")
            line.add_widget(item)
            line.add_widget(self.action_button("Редактировать",lambda eid=event['id']:self.open_add_event_dialog(event_id=eid)))
            line.add_widget(self.action_button("Удалить",lambda eid=event['id'],title=event['title']:self.confirm_record_delete(title,lambda:self.remove_event(eid))))
            self.finish_record(container, line, item)

    def remove_event(self,event_id):
        self.db.delete_event(event_id,self.current_pet_id)
        self.load_calendar_grid();self.load_reminders_from_db();self.refresh_overview()

    def show_action_info(self, action_name):
        self.show_message(f"Действие: {action_name}")

    def open_add_event_dialog(self, preset_date="", return_to_reminder=False, event_id=None):
        self.return_to_reminder = return_to_reminder
        self.edit_event_id=event_id
        self.event_content_cls = AddEventDialog()
        self.event_content_cls.ids.event_time_field.value=""
        if event_id is not None:
            event=self.db.get_event(event_id,self.current_pet_id)
            if not event:return
            self.event_content_cls.ids.event_title_field.text=event[0]
            self.event_content_cls.ids.event_date_field.value=datetime.date.fromisoformat(event[1]).strftime("%d.%m.%Y")
            self.event_content_cls.ids.event_time_field.value=event[2]
        if preset_date:
            parts = preset_date.split('-')
            if len(parts) == 3:
                self.event_content_cls.ids.event_date_field.value = f"{parts[2]}.{parts[1]}.{parts[0]}"

        save_btn_text = "Сохранить и вернуться" if return_to_reminder else "Сохранить"
        self.event_dialog = MDDialog(
            MDDialogHeadlineText(text="Изменить событие" if event_id else "Добавить событие"),
            self.responsive_dialog_content(self.event_content_cls),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="Отмена"), style="text", on_release=lambda x: self.event_dialog.dismiss()),
                MDButton(MDButtonText(text=save_btn_text), style="text", on_release=self.save_new_event),
                spacing="8dp",
            ),
        )
        self.fit_dialog_to_window(self.event_dialog)
        self.event_dialog.open()

    def save_new_event(self, *args):
        title = self.event_content_cls.ids.event_title_field.text.strip()
        if not 1<=len(title)<=100:
            self.show_message("Введите название события (до 100 символов)");return
        raw_date = self.event_content_cls.ids.event_date_field.value.strip()
        time = self.event_content_cls.ids.event_time_field.value.strip()

        try:
            event_date = datetime.datetime.strptime(raw_date, "%d.%m.%Y").date().isoformat()
        except ValueError:
            self.show_message("Дата события должна быть в формате ДД.ММ.ГГГГ")
            return
        if not self.valid_time(time):
            self.show_message("Время события должно быть в формате ЧЧ:ММ")
            return

        if self.current_pet_id:
            if self.edit_event_id:
                self.db.edit_event(self.edit_event_id,self.current_pet_id,title,event_date,time)
            else:
                self.db.add_event(self.current_pet_id, title, event_date, time, "Вет/Уход")
            self.load_calendar_grid()
            self.refresh_overview()
            self.event_dialog.dismiss()
            self.show_message(f"Событие «{title}» добавлено!")

            if getattr(self, "return_to_reminder", False):
                self.return_to_reminder = False
                self.open_add_reminder_dialog(preset_date=event_date)

    def open_month_year_dialog(self):
        def apply(year, month):
            self.cal_year, self.cal_month = year, month
            self.load_calendar_grid()
        self.open_responsive_period_picker(self.cal_year, self.cal_month, apply,
                                           title="Период календаря")



class AddDocDialog(BoxLayout):
    image_blob = None

    def on_image_click(self):
        MDApp.get_running_app().choose_pet_photo(self)
class AddCareTaskDialog(BoxLayout):
    pass
class AddEventDialog(BoxLayout):
    pass
class AddReminderDialog(BoxLayout):
    pass


class CalendarDayButton(MDButton):
    def __init__(self, text="", **kwargs):
        super().__init__(**kwargs)
        self.style = "text"
        self.size_hint_x = 1
        self.size_hint_y = None
        self.height = "44dp"
        self.add_widget(MDButtonText(text=text, theme_text_color="Custom", halign="center"))


class MonthYearDialog(BoxLayout):
    def __init__(self, current_year, current_month, on_select_callback, **kwargs):
        super().__init__(**kwargs)
        self.temp_year = current_year
        self.temp_month = current_month
        self.callback = on_select_callback
        self.update_year_label()
        self.build_months_grid()

    def update_year_label(self):
        if 'dialog_year_label' in self.ids:
            self.ids.dialog_year_label.text = str(self.temp_year)

    def inc_year(self):
        self.temp_year += 1
        self.update_year_label()

    def dec_year(self):
        self.temp_year -= 1
        self.update_year_label()

    def build_months_grid(self):
        grid = self.ids.dialog_months_grid
        grid.clear_widgets()
        months_short = ["Янв", "Фев", "Март", "Апр", "Май", "Июнь",
                        "Июль", "Авг", "Сен", "Окт", "Ноя", "Дек"]
        for idx, m_name in enumerate(months_short, start=1):
            is_selected = (idx == self.temp_month)
            btn = MDButton(
                MDButtonText(text=m_name, theme_text_color="Custom", text_color=[1, 1, 1, 1] if is_selected else [0.2, 0.2, 0.2, 1]),
                style="filled" if is_selected else "outlined",
                size_hint=(1, None), height="40dp",
                on_release=lambda x, m=idx: self.select_month(m)
            )
            grid.add_widget(btn)

    def select_month(self, month_num):
        self.temp_month = month_num
        self.build_months_grid()


if __name__ == "__main__":
    LyubimetsApp().run()