#Шифрование
import os
import sqlite3
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FIELDS = {
    'pets': ('pet_id', ('name','species','breed','birth_date','health','photo_path','photo_blob')),
    'documents': ('doc_id', ('title','file_path','image_blob','pdf_blob')),
    'events': ('event_id', ('title',)),
    'care_tasks': ('task_id', ('task_name',)),
}
PREFIX = b'LYAES1:'

class DataSecurity:
    def __init__(self, db_name):
        path = Path(str(db_name) + '.key')
        if not path.exists():
            with sqlite3.connect(db_name) as conn:
                for table, (_, fields) in FIELDS.items():
                    columns = {r[1] for r in conn.execute(f'PRAGMA table_info({table})')}
                    for field in fields:
                        if field in columns and conn.execute(f'SELECT 1 FROM {table} WHERE substr({field},1,7)=? LIMIT 1', (PREFIX,)).fetchone():
                            raise RuntimeError('Ключ шифрования отсутствует. Восстановите файл .key.')
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as file:
                file.write(AESGCM.generate_key(bit_length=256))
        self.cipher = AESGCM(path.read_bytes())

    def encrypt(self, value):
        if value is None:
            return None
        data = b'T' + value.encode('utf-8') if isinstance(value, str) else b'B' + bytes(value)
        nonce = os.urandom(12)
        return PREFIX + nonce + self.cipher.encrypt(nonce, data, None)

    def decrypt(self, value):
        if not isinstance(value, bytes) or not value.startswith(PREFIX):
            return value
        data = self.cipher.decrypt(value[7:19], value[19:], None)
        return data[1:].decode('utf-8') if data[:1] == b'T' else data[1:]

    def row(self, cursor, row):
        return tuple(self.decrypt(value) for value in row)

    def migrate(self, db_name):
        # служебные даты и идентификаторы остаются открытыми для фильтров.
        with sqlite3.connect(db_name) as conn:
            conn.execute('PRAGMA secure_delete=ON')
            conn.execute('BEGIN IMMEDIATE')
            changed = False
            for table, (pk, fields) in FIELDS.items():
                for row in conn.execute(f'SELECT {pk}, '+','.join(fields)+f' FROM {table}').fetchall():
                    for field, value in zip(fields, row[1:]):
                        if value is None or (field in ('file_path','photo_path') and value == ''):
                            continue
                        if isinstance(value, bytes) and value.startswith(PREFIX):
                            self.decrypt(value)  # проверка ключа до завершения миграции.
                        else:
                            conn.execute(f'UPDATE {table} SET {field}=? WHERE {pk}=?', (self.encrypt(value), row[0]))
                            changed = True
        if changed:
            with sqlite3.connect(db_name) as conn:
                conn.execute('VACUUM')
