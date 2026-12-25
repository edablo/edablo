# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/clinic.py -- T2593 C1: Willow Lane Dental, a made-up dental
# practice with four rooms: three weeks back and two ahead as rows, twelve months as
# monthly figures, all from one story.
#
# Rules, checked by scripts/test_story_clinic.py for 400 days in a row: nobody and no room
# is booked twice at once; a visit belongs to a person who works that day, is not absent
# and does that service; only a finished visit has an invoice; stock is the sum of its
# movements and never below zero; the monthly figures count the same visits.
#
# No medical record: no diagnosis, no treatment note, no date of birth. PURE.

import datetime as dt
import random
from collections import defaultdict

LANGS = ('en', 'pl', 'de', 'es', 'it')
DAY = dt.timedelta(days=1)
BACK, AHEAD = 21, 14
NOON, AFTER = 12 * 60 + 30, 13 * 60 + 15
LAST_DONE = 11 * 60             # "now" of the story: visits before eleven are over


def T(en, pl, de, es, it):
    return {'en': en, 'pl': pl, 'de': de, 'es': es, 'it': it}


def same(text):
    return {x: text for x in LANGS}


def join(a, sep, b):
    return {x: f'{a[x]}{sep}{b[x]}' for x in LANGS}


# ------------------------------------------------------------------ the practice --

# key, name, role, usual room (index), weekdays
TEAM = [
    ('ellen', T('Ellen Marsh', 'Elena Marczak', 'Ellen Marsch', 'Elena Marín', 'Elena Marchi'), 'dentist', 0, (0, 1, 2, 3, 4)),
    ('tom', T('Tom Reyes', 'Tomasz Rejman', 'Tom Reiss', 'Tomás Reyes', 'Tommaso Rei'), 'dentist', 1, (0, 1, 2, 3)),
    ('nadia', T('Nadia Brandt', 'Nadia Brandt', 'Nadja Brandt', 'Nadia Blanco', 'Nadia Brandi'), 'dentist', 2, (1, 2, 3, 4, 5)),
    ('ivy', T('Ivy Cole', 'Iwona Kolec', 'Iva Kohl', 'Iria Coll', 'Ivana Colli'), 'hygienist', 3, (0, 1, 2, 3, 4)),
    ('jonas', T('Jonas Keller', 'Jonasz Keller', 'Jonas Keller', 'Jonás Calero', 'Giona Celli'), 'assistant', None, (0, 1, 2, 3, 4)),
    ('mara', T('Mara Quinn', 'Marta Kwiatek', 'Mara Quint', 'Mara Quintana', 'Mara Quinti'), 'assistant', None, (1, 2, 3, 4, 5)),
    ('rosa', T('Rosa Delgado', 'Róża Delikat', 'Rosa Delius', 'Rosa Delgado', 'Rosa Delgado'), 'reception', None, (0, 1, 2, 3, 4)),
    ('helen', T('Helen Ward', 'Helena Warta', 'Helen Warth', 'Elena Guarda', 'Elena Guardi'), 'manager', None, (0, 1, 2, 3, 4)),
]
WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat')
WHO = {t[0]: i for i, t in enumerate(TEAM)}

# name, minutes, price, done by, weight, next visit after (months), category
SERVICES = [
    (T('Check-up', 'Przegląd', 'Kontrolle', 'Revisión', 'Controllo'), 30, 55, 'dentist', 30, 6, 'checkup'),
    (T('Hygiene visit', 'Wizyta higienizacyjna', 'Prophylaxe', 'Higiene', 'Igiene'), 45, 95, 'hygienist', 100, 6, 'hygiene'),
    (T('Consultation', 'Konsultacja', 'Beratung', 'Consulta', 'Consulenza'), 30, 45, 'dentist', 14, 0, 'other'),
    (T('Treatment visit, short', 'Wizyta zabiegowa, krótka', 'Behandlung, kurz', 'Tratamiento, corto', 'Trattamento, breve'),
     45, 130, 'dentist', 26, 0, 'treatment'),
    (T('Treatment visit, long', 'Wizyta zabiegowa, długa', 'Behandlung, lang', 'Tratamiento, largo', 'Trattamento, lungo'),
     90, 260, 'dentist', 13, 0, 'treatment'),
    (T('Follow-up', 'Wizyta kontrolna', 'Nachkontrolle', 'Seguimiento', 'Visita di controllo'), 15, 0, 'dentist', 9, 0, 'checkup'),
    (T('Whitening', 'Wybielanie', 'Aufhellung', 'Blanqueamiento', 'Sbiancamento'), 60, 290, 'dentist', 3, 0, 'other'),
    (T('First visit', 'Pierwsza wizyta', 'Erster Besuch', 'Primera visita', 'Prima visita'), 45, 60, 'dentist', 9, 6, 'checkup'),
]
FIRST_VISIT = 7
SEASON = {1: .86, 2: .84, 3: .88, 4: .82, 5: .84, 6: .80, 7: .66, 8: .62, 9: .86, 10: .88, 11: .88, 12: .70}
MONTHS = {
    'en': 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(),
    'pl': 'sty lut mar kwi maj cze lip sie wrz paź lis gru'.split(),
    'de': 'Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez'.split(),
    'es': 'ene feb mar abr may jun jul ago sep oct nov dic'.split(),
    'it': 'gen feb mar apr mag giu lug ago set ott nov dic'.split(),
}

SUPPLIERS = [
    (T('Clearwater Dental Supply', 'Czysta Woda Zaopatrzenie', 'Klarwasser Dentalbedarf', 'Agua Clara Suministros', 'Acquachiara Forniture'),
     T('Owen Hart', 'Olaf Hartman', 'Owe Hartmann', 'Óscar Duarte', 'Oscar Duranti')),
    (T('Birch & Bell Hygiene', 'Brzoza Higiena', 'Birke Hygiene', 'Abedul Higiene', 'Betulla Igiene'),
     T('Lena Birch', 'Lena Brzozowska', 'Lena Birke', 'Lena Abedul', 'Lena Betulli')),
    (T('Stonebridge Instruments', 'Kamienny Most Instrumenty', 'Steinbrück Instrumente', 'Puente Alto Instrumental', 'Pontevecchio Strumenti'),
     T('Marcus Stone', 'Marek Kamiński', 'Markus Steiner', 'Marcos Piedra', 'Marco Pietra')),
    (T('Paper Lane Office', 'Papierowa Aleja Biuro', 'Papierweg Bürobedarf', 'Calle Papel Oficina', 'Via Carta Ufficio'),
     T('Ruth Lane', 'Renata Aleksy', 'Ruth Wegener', 'Ruth Calle', 'Rita Strada')),
]
PACK, BOX, PIECE, BOTTLE, ROLL = (
    T('pack', 'opakowanie', 'Packung', 'paquete', 'confezione'), T('box', 'pudełko', 'Karton', 'caja', 'scatola'),
    T('piece', 'sztuka', 'Stück', 'unidad', 'pezzo'), T('bottle', 'butelka', 'Flasche', 'botella', 'flacone'),
    T('roll', 'rolka', 'Rolle', 'rollo', 'rotolo'))
# key (also the name of its picture), name, category, unit, supplier, price, minimum, left today, use a week, best before (days)
SUPPLIES = [
    ('gloves', T('Nitrile gloves', 'Rękawiczki nitrylowe', 'Nitrilhandschuhe', 'Guantes de nitrilo', 'Guanti in nitrile'), 'protection', BOX, 0, 8.9, 20, 9, 7, 400),
    ('masks', T('Face masks', 'Maseczki', 'Gesichtsmasken', 'Mascarillas', 'Mascherine'), 'protection', BOX, 0, 6.5, 10, 26, 4, 500),
    ('glasses', T('Safety glasses', 'Okulary ochronne', 'Schutzbrillen', 'Gafas protectoras', 'Occhiali protettivi'), 'protection', PIECE, 0, 7.2, 4, 11, 1, None),
    ('bibs', T('Patient bibs', 'Serwety dla pacjentów', 'Patientenservietten', 'Baberos', 'Bavaglini'), 'protection', PACK, 0, 11.4, 6, 17, 3, None),
    ('gowns', T('Disposable gowns', 'Fartuchy jednorazowe', 'Einwegkittel', 'Batas desechables', 'Camici monouso'), 'protection', PACK, 0, 14.8, 5, 12, 2, 700),
    ('shields', T('Face shields', 'Przyłbice', 'Gesichtsschilde', 'Pantallas faciales', 'Visiere'), 'protection', PIECE, 0, 5.6, 4, 9, 1, None),
    ('handgel', T('Hand sanitiser', 'Płyn do dezynfekcji rąk', 'Händedesinfektion', 'Gel de manos', 'Gel per le mani'), 'hygiene', BOTTLE, 1, 4.9, 8, 19, 4, 45),
    ('surface', T('Surface cleaner', 'Płyn do powierzchni', 'Flächenreiniger', 'Limpiador de superficies', 'Detergente per superfici'), 'hygiene', BOTTLE, 1, 9.3, 6, 13, 3, 210),
    ('wipes', T('Cleaning wipes', 'Chusteczki czyszczące', 'Reinigungstücher', 'Toallitas de limpieza', 'Salviette detergenti'), 'hygiene', PACK, 1, 5.2, 10, 6, 5, 130),
    ('pouches', T('Sterilisation pouches', 'Torebki do sterylizacji', 'Sterilisationsbeutel', 'Bolsas de esterilización', 'Buste per sterilizzazione'), 'hygiene', BOX, 1, 18.5, 4, 0, 2, 600),
    ('towels', T('Paper towels', 'Ręczniki papierowe', 'Papierhandtücher', 'Toallas de papel', 'Asciugamani di carta'), 'hygiene', PACK, 1, 12.6, 6, 15, 3, None),
    ('binbags', T('Waste bags', 'Worki na odpady', 'Müllbeutel', 'Bolsas de basura', 'Sacchi per rifiuti'), 'hygiene', ROLL, 1, 3.4, 8, 22, 4, None),
    ('mirrors', T('Mouth mirrors', 'Lusterka stomatologiczne', 'Mundspiegel', 'Espejos dentales', 'Specchietti dentali'), 'instruments', PIECE, 2, 3.8, 20, 48, 2, None),
    ('tweezers', T('Dental tweezers', 'Pęsety stomatologiczne', 'Dentalpinzetten', 'Pinzas dentales', 'Pinzette dentali'), 'instruments', PIECE, 2, 6.9, 12, 31, 1, None),
    ('trays', T('Instrument trays', 'Tace na instrumenty', 'Instrumententabletts', 'Bandejas', 'Vassoi per strumenti'), 'instruments', PIECE, 2, 9.9, 8, 18, 1, None),
    ('suction', T('Suction tips', 'Końcówki ssaka', 'Absaugkanülen', 'Cánulas de aspiración', 'Cannule di aspirazione'), 'instruments', PACK, 2, 7.7, 10, 24, 5, 300),
    ('cotton', T('Cotton rolls', 'Wałeczki z waty', 'Watterollen', 'Rollos de algodón', 'Rulli di cotone'), 'instruments', PACK, 2, 4.2, 10, 28, 5, 52),
    ('brushes', T('Polishing brushes', 'Szczoteczki do polerowania', 'Polierbürsten', 'Cepillos de pulido', 'Spazzolini per lucidatura'), 'instruments', BOX, 2, 15.6, 4, 9, 1, None),
    ('cards', T('Appointment cards', 'Karteczki wizyt', 'Terminkarten', 'Tarjetas de cita', 'Biglietti appuntamento'), 'office', PACK, 3, 8.4, 3, 7, 1, None),
    ('paper', T('Printer paper', 'Papier do drukarki', 'Druckerpapier', 'Papel de impresora', 'Carta per stampante'), 'office', PACK, 3, 5.1, 5, 3, 2, None),
    ('labels', T('Label rolls', 'Etykiety w rolce', 'Etikettenrollen', 'Rollos de etiquetas', 'Rotoli di etichette'), 'office', ROLL, 3, 6.2, 4, 10, 1, None),
    ('receipts', T('Receipt rolls', 'Rolki paragonowe', 'Bonrollen', 'Rollos de recibos', 'Rotoli per ricevute'), 'office', ROLL, 3, 2.3, 6, 16, 2, None),
    ('envelopes', T('Envelopes', 'Koperty', 'Briefumschläge', 'Sobres', 'Buste'), 'office', PACK, 3, 4.6, 3, 8, 1, None),
    ('pens', T('Pens', 'Długopisy', 'Kugelschreiber', 'Bolígrafos', 'Penne'), 'office', BOX, 3, 7.9, 2, 5, 1, None),
]

FIRST = {
    'en': 'Anna Ben Clara David Emma Frank Grace Henry Iris Jack Kate Liam Mia Noah Olivia Peter Ruby Sam Tessa Victor '
          'Wendy Adam Bella Carl Daisy Eric Fiona George Hannah Ian'.split(),
    'pl': 'Anna Bartosz Celina Dawid Ewa Filip Gabriela Henryk Irena Jacek Katarzyna Leon Monika Norbert Oliwia Piotr Renata Stefan '
          'Teresa Wiktor Weronika Adam Beata Karol Dorota Eryk Felicja Grzegorz Hanna Igor'.split(),
    'de': 'Anna Ben Clara David Emma Frank Greta Heinrich Iris Jakob Katrin Lukas Mia Noah Olivia Peter Renate Stefan Tessa Viktor '
          'Wiebke Adam Bettina Karl Doris Erik Franziska Georg Hannah Ingo'.split(),
    'es': 'Ana Benito Clara David Emma Francisco Gloria Hugo Irene Javier Carmen Leo Marta Nicolás Olivia Pedro Raquel Samuel '
          'Teresa Víctor Verónica Adán Beatriz Carlos Diana Eric Flora Jorge Inés Iván'.split(),
    'it': 'Anna Benito Clara Davide Emma Franco Grazia Enrico Irene Giacomo Caterina Leo Mia Nicola Olivia Pietro Rita Samuele '
          'Teresa Vittorio Vera Adamo Beatrice Carlo Diana Enzo Flavia Giorgio Ilaria Ivano'.split(),
}
LAST = {
    'en': 'Berg Archer Bishop Carter Dawson Ellis Foster Grant Hayes Irving Jensen Knight Lawson Mercer Norris Osborn Palmer Reed '
          'Sawyer Turner Vance Walsh Young Abbott Barnes Collins Dalton Emerson Fletcher'.split(),
    'pl': 'Wrona Adamczyk Baran Cichoń Duda Dudek Fijak Gajda Hajduk Jasik Jurek Kozak Lis Mazur Nowak Olszak Pawlak Rybak '
          'Sikora Tomczak Wrona Walczak Zając Bąk Bednarz Cieślak Domagała Ptak Frączek'.split(),
    'de': 'Berg Arndt Bischof Carstens Dahlke Ebert Förster Graf Hansen Ihde Jensen Koch Lorenz Mertens Neumann Otto Pohl Richter '
          'Sauer Thiele Vogt Weber Ziegler Albrecht Busch Conrad Dietrich Engel Fischer'.split(),
    'es': 'Montes Arias Benítez Castro Domínguez Espinosa Fuentes Gil Herrera Ibáñez Jiménez Lara León Mendoza Navarro Ortega Prieto Ramos '
          'Santos Torres Vargas Vega Zamora Aguilar Bravo Campos Delgado Esteban Flores'.split(),
    'it': 'Monti Amato Basile Conti Donati Esposito Fontana Greco Lombardi Innocenti Longo Leone Lupo Marino Neri Orlando Palumbo Riva '
          'Sala Testa Valenti Villa Zanetti Amici Bruno Caruso De-Luca Ferri Ferrara'.split(),
}
# Nobody's numbers: the ranges Ofcom and the Bundesnetzagentur keep free for films. Poland, Spain and
# Italy have no such range, so they show the English one.
_UK = '+44 20 7946 0{:03d}'
PHONE = T(_UK, _UK, '+49 30 23125 {:03d}', _UK, _UK)


def person(n):
    """The n-th made-up name; 870 of them before one repeats."""
    return {x: f'{FIRST[x][n % 30]} {LAST[x][(n + n // 30 * 7) % 29]}' for x in LANGS}


def phone(n):
    return {x: p.format(n % 1000) for x, p in PHONE.items()}


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return dt.date(d.year + y, m + 1, min(d.day, 28))


# ------------------------------------------------------------------- the calendar --

def absences(today):
    """[(who, first day, last day, kind, status, title)]"""
    monday = today - today.weekday() * DAY
    hol, course = T('Holiday', 'Urlop', 'Urlaub', 'Vacaciones', 'Ferie'), T('Course', 'Szkolenie', 'Fortbildung', 'Curso', 'Corso')
    other = T('Day off', 'Dzień wolny', 'Freier Tag', 'Día libre', 'Giorno libero')
    return [(WHO[who], monday + a * DAY, monday + b * DAY, kind, status, text) for who, a, b, kind, status, text in (
        ('tom', -21, -18, 'holiday', 'approved', hol), ('mara', -13, -11, 'course', 'approved', course),
        ('rosa', -7, -7, 'other', 'approved', other), ('nadia', 8, 11, 'course', 'approved', course),
        ('jonas', 9, 11, 'holiday', 'approved', hol), ('ivy', 28, 39, 'holiday', 'requested', hol),
        ('ellen', 35, 46, 'holiday', 'approved', hol), ('helen', 21, 22, 'course', 'approved', course),
        ('mara', 18, 18, 'other', 'requested', other))]


def visits(today):
    """Every visit of the last 12 months and the next two weeks, and the minutes each
    month had to give so far: ([{day, start, end, who, room, service, status}], {month: minutes})"""
    R = random.Random(2593)
    away = {(who, a + i * DAY) for who, a, b, _k, st, _t in absences(today) if st == 'approved' for i in range((b - a).days + 1)}
    closed_room = today - today.weekday() * DAY - 6 * DAY                 # room 3, last Tuesday
    out, room_for = [], defaultdict(int)
    begin = dt.date(today.year - 1, today.month, 1)                       # twelve whole months
    for k in range((begin - today).days, AHEAD + 1):
        d = today + k * DAY
        for who, (key, _name, role, room, days) in enumerate(TEAM):
            if room is None or (who, d) in away or (room == 2 and d == closed_room):
                continue
            # the practice is never closed on the day somebody looks at it
            extra = k == 0 and d.weekday() >= 5 and key in ('ellen', 'ivy')
            if d.weekday() not in days and not extra:
                continue
            short = d.weekday() >= 5
            t, close = 9 * 60, (13 if short else 17) * 60
            if k <= 0:
                room_for[d.year, d.month] += close - t - (0 if short else AFTER - NOON)
            # today is always a busy day, in August too
            fill = max(.9, SEASON[d.month]) if k == 0 else SEASON[d.month] * (1 if k < 0 else max(.25, 1 - k / 36))
            while t < close:
                stop = close if short or t >= AFTER else NOON
                pool = [i for i, s in enumerate(SERVICES) if s[3] == role and t + s[1] <= stop]
                if not pool:
                    if stop == close:
                        break
                    t = AFTER
                elif R.random() > fill:
                    t = AFTER if stop == NOON and t + 30 >= NOON else t + 30
                else:
                    s = R.choices(pool, [SERVICES[i][4] for i in pool])[0]
                    r = R.random()
                    if k < 0 or (k == 0 and t + SERVICES[s][1] <= LAST_DONE):
                        status = 'missed' if r < .04 else 'cancelled' if r < .09 else 'done'
                    elif k == 0:
                        status = 'confirmed'
                    else:
                        status = 'confirmed' if k <= 3 and r < .7 else 'booked'
                    out.append({'day': d, 'start': t, 'end': t + SERVICES[s][1], 'who': who, 'room': room, 'service': s, 'status': status})
                    t += SERVICES[s][1]
    now = [v for v in out if v['day'] == today and v['status'] == 'confirmed']
    now.sort(key=lambda v: (v['start'], v['who']))
    if now:
        now[0]['status'] = 'arrived'                                      # one patient is waiting
    for v in now[-2:] if len(now) > 2 else []:
        v['status'] = 'booked'                                            # two have not confirmed
    return out, room_for


# ----------------------------------------------------------------------- the rows --

def rows(today):
    def day(d):
        n = (d - today).days
        return '@today' + (f'{n:+d}' if n else '')

    def at(d, minutes):
        return f'{day(d)}T{minutes // 60:02d}:{minutes % 60:02d}'

    every, room_for = visits(today)
    window = sorted((v for v in every if v['day'] >= today - BACK * DAY), key=lambda v: (v['day'], v['start'], v['who']))
    R = random.Random(1)

    # one patient missed two visits: the second is at least six days after the first
    past = [v for v in window if v['day'] < today and v['service'] != FIRST_VISIT]
    twice = [past[0], next(v for v in past if (v['day'] - past[0]['day']).days >= 6)]
    for v in twice:
        v['status'] = 'missed'

    seen, people = {}, []                       # patient -> last day; patient = index
    for v in window:
        old = ([p for p, d in seen.items() if (v['day'] - d).days >= 6 and p != people.index('twice')]
               if v['service'] != FIRST_VISIT and R.random() < .25 and 'twice' in people else [])
        if v in twice and 'twice' in people:
            p = people.index('twice')
        elif old:
            p = R.choice(old)
        else:
            p = len(people)
            people.append('twice' if v is twice[0] else 'one')
        v['patient'] = p
        seen[p] = v['day']

    visits_of = defaultdict(list)
    for v in window:
        visits_of[v['patient']].append(v)
    patients = []
    for p in range(len(people) + 14):           # the last 14 no longer come
        mine = visits_of.get(p, [])
        first = next((v for v in mine if v['service'] == FIRST_VISIT), None)
        done = [v for v in mine if v['status'] == 'done' and SERVICES[v['service']][5]]
        doctor = next((v for v in mine if SERVICES[v['service']][3] == 'dentist'), None)
        ahead = any(v['day'] > today for v in mine)
        row = {'name': person(p), 'phone': phone(p), 'email': f'patient{p + 1}@mail.example',
               'reminder': R.choices(['sms', 'email', 'none'], [5, 4, 1])[0],
               'status': 'active' if mine else 'inactive',
               'since': day(first['day'] if first else today - R.randrange(200, 3600) * DAY),
               'practitioner': [doctor['who'] if doctor else R.randrange(3)]}
        if done:
            row['next_due'] = day(add_months(done[-1]['day'], SERVICES[done[-1]['service']][5]))
        elif mine and not ahead:
            row['next_due'] = day(today + R.randrange(-25, 120) * DAY)
        patients.append(row)

    appointments, invoices = [], []
    for n, v in enumerate(window):
        name, minutes, price = SERVICES[v['service']][:3]
        wants = patients[v['patient']]['reminder'] != 'none'
        k = (v['day'] - today).days
        sent = k <= 0 or (k == 1 and n % 3 == 0)
        appointments.append({
            'name': join(patients[v['patient']]['name'], ' - ', name), 'patient': [v['patient']], 'practitioner': [v['who']],
            'room': [v['room']], 'service': [v['service']], 'start': at(v['day'], v['start']), 'end': at(v['day'], v['end']),
            'status': v['status'], 'booked_by': R.choices(['phone', 'web', 'desk'], [5, 3, 4])[0],
            'reminder_state': 'not_wanted' if not wants or v['status'] == 'cancelled' else 'sent' if sent else 'to_send',
            'price': price})
        if v['status'] == 'done' and price:
            invoices.append({'n': n, 'v': v, 'price': price})

    # an invoice is due after 14 days; exactly three are late
    bills, old = [], [i for i in invoices if (today - i['v']['day']).days > 14]
    late = {id(i) for i in old[1::max(1, len(old) // 3)][:3]}
    for i in invoices:
        d = i['v']['day']
        age = (today - d).days
        row = {'name': join(T('Invoice', 'Faktura', 'Rechnung', 'Factura', 'Fattura'), ' - ', patients[i['v']['patient']]['name']),
               'appointment': [i['n']], 'patient': [i['v']['patient']], 'issued': day(d), 'due': day(d + 14 * DAY), 'amount': i['price']}
        if id(i) in late:
            row['status'] = 'overdue'
        elif age <= 14 and R.random() < .22:
            row['status'] = 'issued'
        else:
            how = R.choices(['card', 'cash', 'transfer'], [6, 2, 2])[0]
            row.update(status='paid', paid_by=how, paid_on=day(min(today, d + (R.randrange(1, 9) if how == 'transfer' else 0) * DAY)))
        bills.append(row)

    supplies, movements = [], []
    words = {'delivery': T('Delivery', 'Dostawa', 'Lieferung', 'Entrega', 'Consegna'), 'use': T('Used', 'Zużycie', 'Verbrauch', 'Consumo', 'Consumo'),
             'count': T('Stock count', 'Spis', 'Inventur', 'Recuento', 'Inventario')}

    def move(d, s, kind, qty, who):
        movements.append((d, {'name': join(words[kind], ' - ', SUPPLIES[s][1]), 'supply': [s], 'kind': kind, 'quantity': qty,
                              'day': day(d), 'by': [WHO[who]]}))

    for s, (key, name, cat, unit, supplier, price, minimum, left, week, best) in enumerate(SUPPLIES):
        row = {'name': name, 'photo': f'supply-{key}.jpg', 'category': cat, 'unit': unit, 'supplier': [supplier], 'price': price, 'minimum': minimum}
        if best is not None:
            row['use_before'] = day(today + best * DAY)
        supplies.append(row)
        used = [2 * week, 2 * week, week, week]                          # eight, six, three and one week ago
        delivered = 0 if left < minimum else 3 * week
        start = left + sum(used) - delivered
        move(today - (63 + s % 5) * DAY, s, 'count', start, 'helen')
        for q, (ago, who) in zip(used, ((49, 'jonas'), (35, 'mara'), (17, 'jonas'), (4, 'mara'))):
            move(today - (ago + s % 4) * DAY, s, 'use', q, who)
        if delivered:
            move(today - (24 + s % 6) * DAY, s, 'delivery', delivered, 'rosa')
    movements.sort(key=lambda m: m[0])

    months = []
    for back in range(12, -1, -1):
        y, m = divmod(today.year * 12 + today.month - 1 - back, 12)
        mine = [v for v in every if (v['day'].year, v['day'].month) == (y, m + 1) and v['day'] <= today and v['status'] != 'cancelled']
        over = [v for v in mine if v['status'] == 'done']
        months.append({
            'name': {x: f'{MONTHS[x][m]} {y}' for x in LANGS}, 'month': day(dt.date(y, m + 1, 1)), 'visits': len(over),
            'missed': sum(v['status'] == 'missed' for v in mine), 'revenue': sum(SERVICES[v['service']][2] for v in over),
            'booked_minutes': sum(v['end'] - v['start'] for v in mine),
            'open_minutes': room_for[y, m + 1]})

    web = [n for n, v in enumerate(window) if v['day'] > today]
    requests, base = [], len(patients)
    taken = [web[(len(web) * i) // 5] for i in range(5)] if len(web) >= 5 else web
    for i, (status, ago) in enumerate((('new', 0), ('new', 0), ('new', 1), ('new', 2), ('called', 1), ('called', 2), ('called', 3),
                                       ('booked', 3), ('booked', 4), ('booked', 5), ('booked', 7), ('booked', 9), ('closed', 8), ('closed', 12))):
        row = {'name': person(base + i), 'phone': phone(base + i), 'email': f'request{i + 1}@mail.example',
               'service': [(0, 1, 7, 2)[i % 4]], 'preferred': day(today + (3 + i % 6) * DAY), 'part': 'morning' if i % 3 else 'afternoon',
               'status': status, 'received': day(today - ago * DAY)}
        if status == 'booked' and i - 7 < len(taken):
            n = taken[i - 7]
            who = patients[window[n]['patient']]
            appointments[n]['booked_by'] = 'web'
            row.update(name=who['name'], phone=who['phone'], email=who['email'], service=[window[n]['service']],
                       preferred=day(window[n]['day']), part='morning' if window[n]['start'] < 12 * 60 else 'afternoon', appointment=[n])
        requests.append(row)

    room = T('Room', 'Gabinet', 'Raum', 'Sala', 'Sala')
    return {
        'patients': patients,
        'practitioners': [{'name': name, 'photo': f'team-{key}.jpg', 'role': role, 'email': f'{key}@willowlane.example' if i else '@me.email', 'phone': phone(900 + i), 'active': True,
                           'days': [WEEKDAYS[d] for d in days], **({} if r is None else {'room': [r]})}
                          for i, (key, name, role, r, days) in enumerate(TEAM)],
        'rooms': [{'name': join(room, ' ', same(str(i + 1))), 'photo': f'room-{i + 1}.jpg', 'state': 'cleaning' if i == 1 else 'in_use'} for i in range(4)],
        'services': [{'name': s[0], 'minutes': s[1], 'price': s[2], 'category': s[6], 'done_by': s[3], 'offered': True,
                      **({'next_after': s[5]} if s[5] else {})} for s in SERVICES],
        'appointments': appointments, 'invoices': bills, 'supplies': supplies, 'movements': [m for _d, m in movements],
        'suppliers': [{'name': name, 'contact': who, 'phone': phone(950 + i), 'email': f'orders@supplier{i + 1}.example'}
                      for i, (name, who) in enumerate(SUPPLIERS)],
        'absences': [{'name': join(text, ' - ', TEAM[who][1]), 'person': [who], 'first_day': day(a), 'last_day': day(b), 'kind': kind, 'status': status}
                     for who, a, b, kind, status, text in absences(today)],
        'requests': requests, 'months': months,
    }
