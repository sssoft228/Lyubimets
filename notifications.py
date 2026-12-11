import datetime as dt
try:
    from plyer import notification
except ImportError:
    notification = None

class NotificationChecker:
    def __init__(self, database, fallback=None):
        self.db = database
        self.fallback = fallback
        self.sent = set()

    def _notify(self, title, message):
        try:
            if notification is None:
                raise RuntimeError('Plyer not installed')
            notification.notify(title=title, message=message, app_name='Любимец', timeout=10)
            print('Notification requested:', title, message)
            return True
        except Exception as exc:
            print('Notification error:', exc)
            if self.fallback:
                self.fallback(title + ': ' + message)
                return True
            return False

    @staticmethod
    def _matches(event, today):
        rule = event.get('repeat_rule') or 'Один раз'
        try:
            start = dt.date.fromisoformat(event['date'])
            if rule.startswith('DATE:'):
                return today == dt.date.fromisoformat(rule[5:])
            if today < start:
                return False
            if rule in ('Каждый день', 'Ежедневно'):
                return True
            if rule.startswith('WEEKDAYS:'):
                return str(today.weekday()) in rule.split(':', 1)[1].split(',')
            return today == start
        except (ValueError, TypeError):
            return False

    def check(self, pet_id, now=None):
        if not pet_id:
            return
        now = now or dt.datetime.now()
        today = now.date()
        prefix = today.isoformat()
        self.sent = {key for key in self.sent if key[0] == prefix}
        minute = now.replace(second=0, microsecond=0)
        for task in self.db.get_care_tasks_by_pet(pet_id):
            try:
                time = dt.time.fromisoformat(task['time'])
            except (ValueError, TypeError):
                continue
            for day in (today, today + dt.timedelta(days=1)):
                scheduled = dt.datetime.combine(day, time)
                if scheduled - dt.timedelta(hours=1) != minute:
                    continue
                if day == today and task['is_completed']:
                    continue
                key = (prefix, pet_id, 'care', task['id'], task['time'])
                if key not in self.sent and self._notify('Скоро уход за питомцем', f"Через час: {task['name']} ({task['time']})"):
                    self.sent.add(key)
        for event in self.db.get_events_by_pet(pet_id):
            if not event['is_notified'] or not self._matches(event, today) or event['time'] != now.strftime('%H:%M'):
                continue
            key = (prefix, pet_id, 'reminder', event['id'], event['time'])
            if key not in self.sent and self._notify('Напоминание «Любимец»', f"{event['title']} — {today:%d.%m.%Y}, {event['time']}"):
                self.sent.add(key)
