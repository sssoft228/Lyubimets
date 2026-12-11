#Формирование отчёта
import io
import datetime
from xml.sax.saxutils import escape


def validate_pdf(data):
    from pypdf import PdfReader
    if not data or len(data) > 10 * 1024 * 1024:
        raise ValueError('PDF должен быть не больше 10 МБ')
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted or not len(reader.pages):
        raise ValueError('PDF защищён паролем или не содержит страниц')
    return reader


def export_pet(db, pet_id, path):
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle, KeepTogether
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib import colors
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.pagesizes import A4
    from pypdf import PdfWriter
    from kivy.resources import resource_find

    font = resource_find('data/fonts/Roboto-Regular.ttf')
    if not font:
        raise RuntimeError('Не найден шрифт Roboto')
    pdfmetrics.registerFont(TTFont('PetFont', font))
    accent = colors.HexColor('#28685F')
    pale = colors.HexColor('#EAF3F0')
    ink = colors.HexColor('#24332F')
    normal = ParagraphStyle('normal', fontName='PetFont', fontSize=10, leading=14, textColor=ink)
    heading = ParagraphStyle('heading', parent=normal, fontSize=15, leading=20, textColor=accent, spaceBefore=15, spaceAfter=7, keepWithNext=True)
    title = ParagraphStyle('title', parent=heading, fontSize=23, leading=29, spaceBefore=0)
    small = ParagraphStyle('small', parent=normal, fontSize=9, leading=12)
    white = ParagraphStyle('white', parent=small, textColor=colors.white)
    width = A4[0] - 80
    page_number = 0

    def para(value, style=normal):
        return Paragraph(escape(str(value if value is not None else '—')).replace('\n', '<br/>'), style)

    def date(value):
        try:
            return datetime.date.fromisoformat(value).strftime('%d.%m.%Y')
        except (ValueError, TypeError):
            return value or '—'

    def photo(data, max_width, max_height):
        image = Image(io.BytesIO(data))
        image._restrictSize(max_width, max_height)
        return image

    def table(headers, rows, widths):
        data = [[para(h, white) for h in headers]]
        data.extend([[para(v, small) for v in row] for row in rows])
        if not rows:
            data.append([para('Нет записей', small)] + [''] * (len(headers)-1))
        result = Table(data, colWidths=widths, repeatRows=1, hAlign='LEFT')
        result.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), accent),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, pale]),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('TOPPADDING', (0,0), (-1,-1), 6),
            ('BOTTOMPADDING', (0,0), (-1,-1), 6),
            ('LINEBELOW', (0,1), (-1,-1), .35, colors.HexColor('#DCE5E1')),
        ]))
        return result

    def footer(canvas, doc):
        nonlocal page_number
        page_number += 1
        canvas.setStrokeColor(accent)
        canvas.line(40, 35, A4[0]-40, 35)
        canvas.setFont('PetFont', 9)
        canvas.setFillColor(accent)
        canvas.drawString(40, 21, 'Отчёт о питомце')
        canvas.drawRightString(A4[0]-40, 21, str(page_number))

    pet = db.get_pet(pet_id)
    if not pet:
        raise ValueError('Питомец не найден')
    story = [para('Любимец', title),
             para('Дата формирования: ' + date(datetime.date.today().isoformat()), small),
             Spacer(1, 16), para('Карточка питомца', heading)]
    details = []
    for key, label in [('name','Кличка'), ('species','Вид'), ('breed','Порода'), ('birth','Дата рождения')]:
        details.extend([para(label, small), para(date(pet[key]) if key == 'birth' else pet[key] or '—'), Spacer(1, 6)])
    if pet['photo_blob']:
        profile = Table([[photo(pet['photo_blob'], 135, 155), details]], colWidths=[155, width-155])
        profile.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'), ('BACKGROUND',(0,0),(-1,-1),pale), ('TOPPADDING',(0,0),(-1,-1),10), ('BOTTOMPADDING',(0,0),(-1,-1),10)]))
        story.append(profile)
    else:
        story.extend(details)
    story.extend([Spacer(1,8), para('Особенности здоровья: ' + str(pet['health'] or '—'))])
    events = db.get_events_by_pet(pet_id)
    calendar = [e for e in events if e['type'] != 'Напоминание (автономное)']
    story.extend([para('1. Календарь мероприятий', heading), table(['Дата','Время','Мероприятие','Тип'], [[date(e['date']),e['time'],e['title'],e['type']] for e in calendar], [75,52,width-227,100])])
    reminders = []
    for e in events:
        if not e['reminder_time'] and e['type'] != 'Напоминание (автономное)':
            continue
        rule = e['repeat_rule'] or 'Один раз'
        if rule.startswith('DATE:'):
            rule = 'Дата: ' + date(rule[5:])
        elif rule.startswith('WEEKDAYS:'):
            rule = 'Дни: ' + ', '.join(('Пн','Вт','Ср','Чт','Пт','Сб','Вс')[int(i)] for i in rule[9:].split(',') if i.isdigit() and int(i)<7)
        reminders.append([date(e['reminder_date'] or e['date']),e['reminder_time'] or e['time'],e['title'],rule,'Включено' if e['is_notified'] else 'Выключено'])
    story.extend([para('2. Напоминания', heading), table(['Дата','Время','Название','Повтор','Статус'], reminders, [75,50,width-310,110,75])])
    tasks = db.get_care_tasks_by_pet(pet_id)
    story.extend([para('3. Ежедневный уход', heading), table(['Время','Задача','Статус'], [[t['time'],t['name'],'Выполнено' if t['is_completed'] else 'Не выполнено'] for t in tasks], [65,width-180,115])])
    docs = db.get_documents_by_pet(pet_id)
    story.extend([para('4. Ветеринарные документы', heading), table(['№','Название','Дата загрузки'], [[i,d['title'],date(d['upload_date'])] for i,d in enumerate(docs,1)], [35,width-145,110])])
    writer = PdfWriter()

    def append_story(items):
        buffer = io.BytesIO()
        SimpleDocTemplate(buffer, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=50).build(items, onFirstPage=footer, onLaterPages=footer)
        buffer.seek(0)
        writer.append(buffer)

    append_story(story)
    for i, d in enumerate(docs, 1):
        doc = db.get_document(d['id'], pet_id)
        items = [para('Приложение ' + str(i), title), para(doc['title'], heading), para('Добавлен: ' + date(doc['upload_date']), small), Spacer(1,15)]
        if doc['image_blob']:
            items.append(photo(doc['image_blob'], width-12, 590))
        elif doc['pdf_blob']:
            items.append(para('Оригинал документа приведён на следующих страницах.'))
        else:
            items.append(para('Содержимое отсутствует'))
        append_story(items)
        if doc['pdf_blob']:
            reader = validate_pdf(doc['pdf_blob'])
            writer.append(reader)
            page_number += len(reader.pages)
    with open(path, 'wb') as output:
        writer.write(output)
    writer.close()


def export_database(db_name, path):#Выгрузка исходных значений

    import sqlite3
    from contextlib import closing
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from kivy.resources import resource_find

    font = resource_find('data/fonts/Roboto-Regular.ttf')
    if not font:
        raise RuntimeError('Не найден шрифт Roboto')
    pdfmetrics.registerFont(TTFont('DBFont', font))
    normal = ParagraphStyle('DBNormal', fontName='DBFont', fontSize=9, leading=13, splitLongWords=True)
    heading = ParagraphStyle('DBHeading', parent=normal, fontSize=15, leading=20, spaceBefore=12, spaceAfter=8, keepWithNext=True)

    def para(value):
        return Paragraph(escape(str(value)), normal)

    story = [Paragraph('База данных приложения «Любимец»', heading),
             para(datetime.datetime.now().strftime('%d.%m.%Y %H:%M')),
             para('Исходные значения SQLite. BLOB представлены в HEX; длинные значения сокращены. Префикс LYAES1 обозначает формат AES-256-GCM.'), Spacer(1, 10)]
    with closing(sqlite3.connect(db_name)) as conn:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('BEGIN')
        for name in ('pets', 'documents', 'events', 'care_tasks'):
            story.append(Paragraph('Таблица: ' + name, heading))
            cursor = conn.execute(f'SELECT * FROM {name}')
            columns = [c[0] for c in cursor.description]
            count = 0
            for count, row in enumerate(cursor, 1):
                story.append(Paragraph(f'Запись № {count}', heading))
                data = [[para('Атрибут'), para('Значение')]]
                for column, value in zip(columns, row):
                    if isinstance(value, bytes):
                        text = value[:96].hex().upper()
                        if len(value) > 96:
                            text += f'… (всего {len(value)} байт)'
                    else:
                        text = 'NULL' if value is None else str(value)
                    data.append([para(column), para(text)])
                table = Table(data, colWidths=[120, 375], repeatRows=1)
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#B8DAD3')),
                    ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#F1F5F4')]),
                    ('GRID', (0,0), (-1,-1), .4, colors.lightgrey),
                    ('VALIGN', (0,0), (-1,-1), 'TOP'),
                    ('TOPPADDING', (0,0), (-1,-1), 5),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 5)]))
                story.extend([table, Spacer(1, 10)])
            if not count:
                story.append(para('Нет записей'))
    SimpleDocTemplate(path, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=40).build(story)
