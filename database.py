import sqlite3
import datetime
from security import DataSecurity

class DatabaseManager:#для управления бд

    def __init__(self, db_name):
        self.db_name = db_name
        self.security = DataSecurity(db_name)
        self.init_database()
        self.security.migrate(db_name)

    def get_connection(self):
        conn = sqlite3.connect(self.db_name)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA secure_delete=ON")
        conn.row_factory = self.security.row
        return conn

    def init_database(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pets (
                pet_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                species TEXT NOT NULL,
                breed TEXT,
                birth_date TEXT NOT NULL,
                photo_path TEXT
            );
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                doc_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pet_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                file_path TEXT NOT NULL,
                upload_date TEXT NOT NULL,
                FOREIGN KEY (pet_id) REFERENCES pets(pet_id) ON DELETE CASCADE
            );
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pet_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                event_date TEXT NOT NULL,
                event_time TEXT NOT NULL,
                event_type TEXT NOT NULL,
                is_notified INTEGER DEFAULT 0,
                FOREIGN KEY (pet_id) REFERENCES pets(pet_id) ON DELETE CASCADE
            );
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS care_tasks (
                task_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pet_id INTEGER NOT NULL,
                task_name TEXT NOT NULL,
                task_time TEXT NOT NULL,
                is_completed INTEGER DEFAULT 0,
                completed_at TEXT,
                FOREIGN KEY (pet_id) REFERENCES pets(pet_id) ON DELETE CASCADE
            );
        """)

        # миграция старой базы без потери существующих данных.
        columns = {row[1] for row in cursor.execute("PRAGMA table_info(pets)")}
        if "health" not in columns:
            cursor.execute("ALTER TABLE pets ADD COLUMN health TEXT DEFAULT ''")
            cursor.execute("UPDATE pets SET health = COALESCE(photo_path, ''), photo_path = NULL")
        if "photo_blob" not in columns:
            cursor.execute("ALTER TABLE pets ADD COLUMN photo_blob BLOB")
        event_columns = {row[1] for row in cursor.execute("PRAGMA table_info(events)")}
        if "repeat_rule" not in event_columns:
            cursor.execute("ALTER TABLE events ADD COLUMN repeat_rule TEXT DEFAULT 'Разово'")
        if "reminder_date" not in event_columns:
            cursor.execute("ALTER TABLE events ADD COLUMN reminder_date TEXT")

        if "reminder_time" not in event_columns:
            cursor.execute("ALTER TABLE events ADD COLUMN reminder_time TEXT")
        doc_columns = {row[1] for row in cursor.execute("PRAGMA table_info(documents)")}
        if "image_blob" not in doc_columns:
            cursor.execute("ALTER TABLE documents ADD COLUMN image_blob BLOB")
        if "pdf_blob" not in doc_columns:
            cursor.execute("ALTER TABLE documents ADD COLUMN pdf_blob BLOB")
        conn.commit()
        conn.close()

    def get_pet(self, pet_id):
        with self.get_connection() as conn:
            row = conn.execute("SELECT pet_id, name, species, breed, birth_date, health, photo_blob FROM pets WHERE pet_id=?", (pet_id,)).fetchone()
        if row is None:
            return None
        return dict(zip(("id", "name", "species", "breed", "birth", "health", "photo_blob"), row))

    def update_pet(self, pet_id, name, breed, birth_date, health, photo_blob):
        with self.get_connection() as conn:
            conn.execute("UPDATE pets SET name=?, breed=?, birth_date=?, health=?, photo_blob=? WHERE pet_id=?", (self.security.encrypt(name), self.security.encrypt(breed), self.security.encrypt(birth_date), self.security.encrypt(health), self.security.encrypt(photo_blob), pet_id))

    def delete_pet(self, pet_id):
        with self.get_connection() as conn:
            conn.execute("DELETE FROM pets WHERE pet_id=?", (pet_id,))

    def add_care_task(self, pet_id, task_name, task_time):
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO care_tasks (pet_id, task_name, task_time, is_completed) 
            VALUES (?, ?, ?, 0);
        """, (pet_id, self.security.encrypt(task_name), task_time))
        conn.commit()
        conn.close()

    def get_care_tasks_by_pet(self, pet_id):
        conn = self.get_connection()
        conn.execute("UPDATE care_tasks SET is_completed=0, completed_at=NULL WHERE pet_id=? AND is_completed=1 AND (completed_at IS NULL OR substr(completed_at,1,10) != ?)", (pet_id, datetime.date.today().isoformat()))
        conn.commit()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT task_id, task_name, task_time, is_completed, completed_at 
            FROM care_tasks 
            WHERE pet_id = ? 
            ORDER BY is_completed ASC, task_time ASC;
        """, (pet_id,))
        rows = cursor.fetchall()
        conn.close()

        tasks_list = []
        for row in rows:
            tasks_list.append({
                "id": row[0], "name": row[1], "time": row[2],
                "is_completed": row[3], "completed_at": row[4]
            })
        return tasks_list

    def update_task_status(self, task_id, is_completed):
        conn = self.get_connection()
        cursor = conn.cursor()
        completed_at = datetime.datetime.now().isoformat(timespec="seconds") if is_completed else None
        cursor.execute("UPDATE care_tasks SET is_completed = ?, completed_at = ? WHERE task_id = ?;",
                       (is_completed, completed_at, task_id))
        conn.commit()
        conn.close()

    def add_pet(self, name, species, breed, birth_date, health="", photo_blob=None):
        with self.get_connection() as conn:
            cursor = conn.execute("INSERT INTO pets (name, species, breed, birth_date, health, photo_blob) VALUES (?, ?, ?, ?, ?, ?)", tuple(self.security.encrypt(v) for v in (name, species, breed, birth_date, health, photo_blob)))
            return cursor.lastrowid

    def get_all_pets(self):
        with self.get_connection() as conn:
            rows = conn.execute("SELECT pet_id, name, species, breed, birth_date, health FROM pets").fetchall()
        return [dict(zip(("id", "name", "species", "breed", "birth", "health"), row)) for row in rows]

    def add_document_image(self, pet_id, title, image_blob):
        with self.get_connection() as conn:
            conn.execute("""INSERT INTO documents (pet_id, title, file_path, upload_date, image_blob)
                            VALUES (?, ?, '', ?, ?)""",
                         (pet_id, self.security.encrypt(title), datetime.date.today().isoformat(), self.security.encrypt(image_blob)))

    def update_document_image(self, doc_id, pet_id, title, image_blob=None):
        with self.get_connection() as conn:
            if image_blob is None:
                conn.execute("UPDATE documents SET title=? WHERE doc_id=? AND pet_id=?",
                             (self.security.encrypt(title), doc_id, pet_id))
            else:
                conn.execute("""UPDATE documents SET title=?, image_blob=?, pdf_blob=NULL, file_path=''
                                WHERE doc_id=? AND pet_id=?""",
                             (self.security.encrypt(title), self.security.encrypt(image_blob), doc_id, pet_id))

    def add_document_pdf(self, pet_id, title, pdf_blob):
        with self.get_connection() as conn:
            conn.execute("""INSERT INTO documents (pet_id, title, file_path, upload_date, pdf_blob)
                            VALUES (?, ?, '', ?, ?)""",
                         (pet_id, self.security.encrypt(title), datetime.date.today().isoformat(), self.security.encrypt(pdf_blob)))

    def update_document_pdf(self, doc_id, pet_id, title, pdf_blob):
        with self.get_connection() as conn:
            conn.execute("""UPDATE documents SET title=?, pdf_blob=?, image_blob=NULL, file_path=''
                            WHERE doc_id=? AND pet_id=?""",
                         (self.security.encrypt(title), self.security.encrypt(pdf_blob), doc_id, pet_id))

    def delete_document(self, doc_id, pet_id):
        with self.get_connection() as conn:
            conn.execute("DELETE FROM documents WHERE doc_id=? AND pet_id=?", (doc_id, pet_id))

    def get_document(self, doc_id, pet_id):
        with self.get_connection() as conn:
            row = conn.execute("""SELECT doc_id, title, file_path, upload_date, image_blob, pdf_blob
                                  FROM documents WHERE doc_id=? AND pet_id=?""",
                               (doc_id, pet_id)).fetchone()
        return dict(zip(("id", "title", "file_path", "upload_date", "image_blob", "pdf_blob"), row)) if row else None

    def get_documents_by_pet(self, pet_id):
        with self.get_connection() as conn:
            rows = conn.execute("""SELECT doc_id, title, file_path, upload_date,
                                  image_blob IS NOT NULL, pdf_blob IS NOT NULL FROM documents
                                  WHERE pet_id=? ORDER BY doc_id DESC""", (pet_id,)).fetchall()
        return [dict(zip(("id", "title", "file_path", "upload_date", "has_image", "has_pdf"), row)) for row in rows]

    def get_care_task(self, task_id, pet_id):
        with self.get_connection() as conn:
            return conn.execute("SELECT task_name, task_time FROM care_tasks WHERE task_id=? AND pet_id=?", (task_id, pet_id)).fetchone()

    def edit_care_task(self, task_id, pet_id, name, time):
        with self.get_connection() as conn:
            conn.execute("UPDATE care_tasks SET task_name=?, task_time=? WHERE task_id=? AND pet_id=?", (self.security.encrypt(name), time, task_id, pet_id))

    def delete_care_task(self, task_id, pet_id):
        with self.get_connection() as conn:
            conn.execute("DELETE FROM care_tasks WHERE task_id=? AND pet_id=?", (task_id, pet_id))

    def get_event(self, event_id, pet_id):
        with self.get_connection() as conn:
            return conn.execute("""
                SELECT title, event_date, event_time,
                       event_type, is_notified, repeat_rule,
                       reminder_date, reminder_time
                FROM events
                WHERE event_id = ? AND pet_id = ?
            """, (event_id, pet_id)).fetchone()
    def edit_event(self, event_id, pet_id, title, date, time, repeat_rule=None):
        with self.get_connection() as conn:
            if repeat_rule is None:
                conn.execute("UPDATE events SET title=?,event_date=?,event_time=? WHERE event_id=? AND pet_id=?", (self.security.encrypt(title),date,time,event_id,pet_id))
            else:
                conn.execute("UPDATE events SET title=?,event_date=?,event_time=?,repeat_rule=? WHERE event_id=? AND pet_id=?", (self.security.encrypt(title),date,time,repeat_rule,event_id,pet_id))

    def delete_event(self, event_id, pet_id):
        with self.get_connection() as conn:
            conn.execute("DELETE FROM events WHERE event_id=? AND pet_id=?", (event_id,pet_id))

    def add_event(self, pet_id, title, event_date, event_time, event_type):
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO events (pet_id, title, event_date, event_time, event_type, is_notified) 
            VALUES (?, ?, ?, ?, ?, 0);
        """, (pet_id, self.security.encrypt(title), event_date, event_time, event_type))
        conn.commit()
        conn.close()

    def get_events_by_pet(self, pet_id):
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT event_id, title, event_date, event_time, event_type, is_notified, repeat_rule, reminder_date, reminder_time
            FROM events 
            WHERE pet_id = ? 
            ORDER BY event_date ASC, event_time ASC;
        """, (pet_id,))
        rows = cursor.fetchall()
        conn.close()

        events_list = []

        for row in rows:
            events_list.append({
                "id": row[0],
                "title": row[1],
                "date": row[2],
                "time": row[3],
                "type": row[4],
                "is_notified": row[5],
                "repeat_rule": row[6],
                "reminder_date": row[7],
                "reminder_time": row[8]
            })

        return events_list

    def get_calendar_events_by_date(self, pet_id, date_str):
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT event_id, title, event_time, event_type, is_notified 
            FROM events 
            WHERE pet_id = ? AND event_date = ? AND event_type != 'Напоминание (автономное)'
            ORDER BY event_time ASC;
        """, (pet_id, date_str))
        rows = cursor.fetchall()
        conn.close()
        return [{"id": r[0], "title": r[1], "time": r[2], "type": r[3], "is_notified": r[4]} for r in rows]

    def get_calendar_event_dates_by_month(self, pet_id, year, month):
        conn = self.get_connection()
        cursor = conn.cursor()
        month_str = f"{year}-{month:02d}"
        cursor.execute("""
            SELECT event_date FROM events 
            WHERE pet_id = ? AND event_date LIKE ? AND event_type != 'Напоминание (автономное)';
        """, (pet_id, f"{month_str}%"))
        rows = cursor.fetchall()
        conn.close()
        days = []
        for row in rows:
            try:
                parts = row[0].split('-')
                if len(parts) == 3:
                    days.append(int(parts[2]))
            except Exception:
                pass
        return days

    def set_event_reminder(self, event_id, is_active,
                           reminder_time=None, reminder_date=None):
        conn = self.get_connection()
        cursor = conn.cursor()

        if reminder_time is not None:
            cursor.execute("""
                UPDATE events
                SET is_notified = ?,
                    reminder_time = ?,
                    reminder_date = ?
                WHERE event_id = ?
            """, (is_active, reminder_time, reminder_date, event_id))

        else:
            cursor.execute("""
                UPDATE events
                SET is_notified = ?
                WHERE event_id = ?
            """, (is_active, event_id))

        conn.commit()
        conn.close()

    def delete_reminder(self, event_id, pet_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT event_type FROM events
            WHERE event_id = ? AND pet_id = ?
        """, (event_id, pet_id))

        event = cursor.fetchone()

        if event:
            if event[0] == "Напоминание (автономное)":
                cursor.execute("""
                    DELETE FROM events
                    WHERE event_id = ? AND pet_id = ?
                """, (event_id, pet_id))
            else:
                cursor.execute("""
                    UPDATE events
                    SET is_notified = 0,
                        reminder_date = NULL,
                        reminder_time = NULL,
                        repeat_rule = 'Разово'
                    WHERE event_id = ? AND pet_id = ?
                """, (event_id, pet_id))

        conn.commit()
        conn.close()
