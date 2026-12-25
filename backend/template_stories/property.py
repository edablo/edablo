# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/property.py -- T2619: Tallowmere Property, a made-up manager of
# 45 units in six buildings: flats, two offices, two shops and a yard of garages.
#
# Twelve months of rent and the month ahead. Small stories: two tenants pay late, one flat is
# being renovated, one tenant moves out this week, a pipe burst this morning, one lift
# inspection is overdue, one empty flat has three open enquiries.
#
# Rules, checked by scripts/test_story_property.py for 400 days in a row: a unit has one lease
# at a time; its status fits its lease; rent is due only inside a lease; money and finished
# work are never in the future; nobody shows two flats or hands over two at once.
#
# About a tenant the story holds a name, a phone number and an address, nothing else. PURE.

import random

from .clinic import DAY, T, add_months, join, person, phone, same

NAMES_FROM = 770                # the retreats use the made-up names before this one
RENT_DAY = 3                    # rent is due on the third of the month
TOWN = 'Tallowmere'

# ------------------------------------------------------------------- team and owners --

# key, name, role; the first one is the person who installs the template
PEOPLE = [
    ('grace', T('Grace Holloway', 'Grażyna Holender', 'Greta Hollmann', 'Gracia Olmedo', 'Grazia Olivieri'), 'manager'),
    ('owen', T('Owen Pike', 'Olaf Pieka', 'Ole Pieper', 'Óscar Pico', 'Oscar Picchi'), 'office'),
    ('nina', T('Nina Frost', 'Nina Mróz', 'Nina Frost', 'Nina Nieves', 'Nina Neve'), 'office'),
    ('walter', T('Walter Boone', 'Walenty Bonk', 'Walter Bohn', 'Valterio Bono', 'Walter Boni'), 'caretaker'),
    ('sam', T('Sam Ridley', 'Szymon Rydel', 'Samuel Riedl', 'Samuel Ridao', 'Samuele Ridolfi'), 'caretaker'),
    ('thorne', T('Margaret Thorne', 'Małgorzata Cierń', 'Margarete Dorn', 'Margarita Espino', 'Margherita Spina'), 'owner'),
    ('ashcombe', T('Philip Ashcombe', 'Filip Jesionowski', 'Philipp Eschner', 'Felipe Fresno', 'Filippo Frassini'), 'owner'),
    ('whitlock', T('Dana Whitlock', 'Dana Białek', 'Dana Weißhaupt', 'Dana Blanco', 'Dana Bianchi'), 'owner'),
]
WHO = {p[0]: i for i, p in enumerate(PEOPLE)}

# ------------------------------------------------------------------------ the houses --

# key, name, short name, kind, address, year, owner, office, caretaker, photos, description
BUILDINGS = [
    ('park', 'Park House', 'Park House', 'homes', '14 Linden Walk', 2016, 'thorne', 'owen', 'walter', ('building-park-house', 'flat-balcony'),
     T('Ten flats with large balconies opposite the park. Lift, bicycle room and heating from the district network.',
       'Dziesięć mieszkań z dużymi balkonami naprzeciw parku. Winda, rowerownia i ogrzewanie miejskie.',
       'Zehn Wohnungen mit großen Balkonen gegenüber dem Park. Aufzug, Fahrradraum und Fernwärme.',
       'Diez pisos con grandes balcones frente al parque. Ascensor, cuarto de bicicletas y calefacción urbana.',
       'Dieci appartamenti con grandi balconi di fronte al parco. Ascensore, deposito biciclette e teleriscaldamento.')),
    ('market', 'Market Row', 'Market Row', 'mixed', '7 Market Row', 1908, 'ashcombe', 'nina', 'sam', ('building-old-town', 'staircase'),
     T('An old town house with two shops on the ground floor and six flats above. The staircase is protected.',
       'Kamienica z dwoma sklepami na parterze i sześcioma mieszkaniami wyżej. Klatka schodowa jest pod ochroną.',
       'Ein Altstadthaus mit zwei Läden im Erdgeschoss und sechs Wohnungen darüber. Das Treppenhaus steht unter Denkmalschutz.',
       'Una casa antigua con dos locales en la planta baja y seis pisos encima. La escalera está protegida.',
       'Una casa del centro storico con due negozi al piano terra e sei appartamenti sopra. La scala è tutelata.')),
    ('canal', 'Canal Works', 'Canal Works', 'homes', '3 Towpath Lane', 1931, 'whitlock', 'owen', 'walter', ('building-riverside', 'flat-attic'),
     T('A former brick mill at the water, turned into eight flats with high windows. Lift and shared terrace.',
       'Dawny ceglany młyn nad wodą, przebudowany na osiem mieszkań z wysokimi oknami. Winda i wspólny taras.',
       'Eine frühere Backsteinmühle am Wasser, umgebaut zu acht Wohnungen mit hohen Fenstern. Aufzug und gemeinsame Terrasse.',
       'Un antiguo molino de ladrillo junto al agua, convertido en ocho pisos con ventanas altas. Ascensor y terraza común.',
       'Un vecchio mulino di mattoni sull’acqua, trasformato in otto appartamenti con finestre alte. Ascensore e terrazza comune.')),
    ('court', 'Chestnut Court', 'Chestnut Court', 'homes', '22 Orchard Street', 1954, 'thorne', 'nina', 'sam', ('building-courtyard', 'staircase'),
     T('Nine flats around a green courtyard with an old chestnut tree. Own gas boiler, no lift.',
       'Dziewięć mieszkań wokół zielonego dziedzińca ze starym kasztanowcem. Własna kotłownia gazowa, bez windy.',
       'Neun Wohnungen um einen grünen Hof mit einer alten Kastanie. Eigene Gasheizung, kein Aufzug.',
       'Nueve pisos alrededor de un patio verde con un viejo castaño. Caldera de gas propia, sin ascensor.',
       'Nove appartamenti attorno a un cortile verde con un vecchio castagno. Caldaia a gas propria, senza ascensore.')),
    ('birch', 'Birch Point', 'Birch Point', 'offices', '1 Station Square', 2009, 'ashcombe', 'owen', 'walter', ('building-office', 'office-inside'),
     T('A small office building near the station, one tenant on each floor. Lift and twelve parking spaces.',
       'Mały budynek biurowy przy dworcu, jeden najemca na piętrze. Winda i dwanaście miejsc parkingowych.',
       'Ein kleines Bürohaus am Bahnhof, ein Mieter pro Etage. Aufzug und zwölf Parkplätze.',
       'Un pequeño edificio de oficinas junto a la estación, un inquilino por planta. Ascensor y doce plazas de aparcamiento.',
       'Una piccola palazzina di uffici vicino alla stazione, un inquilino per piano. Ascensore e dodici posti auto.')),
    ('fir', 'Fir Lane', 'Fir Lane', 'garages', '30 Fir Lane', 1988, 'whitlock', 'nina', 'sam', ('building-garages',),
     T('Eight lock-up garages two streets from Chestnut Court, with light in the yard.',
       'Osiem zamykanych garaży dwie ulice od Chestnut Court, z oświetlonym placem.',
       'Acht abschließbare Garagen zwei Straßen von Chestnut Court entfernt, mit beleuchtetem Hof.',
       'Ocho garajes cerrados a dos calles de Chestnut Court, con patio iluminado.',
       'Otto box chiusi a due strade da Chestnut Court, con cortile illuminato.')),
]
HOUSE = {b[0]: i for i, b in enumerate(BUILDINGS)}

# building -> kind and units: (number, floor, square metres, rooms)
UNITS = {
    'park': ('flat', [(1, 0, 74, 3), (2, 0, 58, 2), (3, 1, 74, 3), (4, 1, 82, 3), (5, 1, 46, 1), (6, 2, 74, 3), (7, 2, 82, 3), (8, 2, 46, 1), (9, 3, 96, 4), (10, 3, 88, 3)]),
    'market': ('flat', [(1, 1, 68, 2), (2, 1, 52, 2), (3, 2, 68, 2), (4, 2, 52, 2), (5, 3, 61, 2), (6, 3, 38, 1)]),
    'shops': ('shop', [(1, 0, 64, 1), (2, 0, 78, 2)]),
    'canal': ('flat', [(1, 0, 59, 2), (2, 0, 63, 2), (3, 1, 77, 3), (4, 1, 63, 2), (5, 2, 77, 3), (6, 2, 63, 2), (7, 3, 71, 2), (8, 3, 94, 3)]),
    'court': ('flat', [(1, 0, 55, 2), (2, 0, 61, 2), (3, 0, 42, 1), (4, 1, 55, 2), (5, 1, 61, 2), (6, 1, 42, 1), (7, 2, 70, 3), (8, 2, 61, 2), (9, 2, 42, 1)]),
    'birch': ('office', [(1, 1, 185, 6), (2, 2, 185, 6)]),
    'fir': ('garage', [(n, 0, 16, 1) for n in range(1, 9)]),
}
KIND_WORD = {'flat': T('flat', 'mieszkanie', 'Wohnung', 'piso', 'appartamento'), 'shop': T('shop', 'sklep', 'Laden', 'local', 'negozio'),
             'office': T('office', 'biuro', 'Büro', 'oficina', 'ufficio'), 'garage': T('garage', 'garaż', 'Garage', 'garaje', 'box')}
PER_METRE = {'park': 15.5, 'market': 14, 'shops': 19, 'canal': 16.5, 'court': 12.5, 'birch': 14.5, 'fir': 5.5}
SERVICE = {'flat': 2.6, 'shop': 3, 'office': 3.4, 'garage': .5}
EQUIPMENT = {'park': ('balcony', 'lift', 'kitchen', 'bicycle'), 'market': ('kitchen', 'cellar'), 'shops': ('cellar',), 'canal': ('lift', 'kitchen', 'terrace'),
             'court': ('cellar', 'garden', 'bicycle'), 'birch': ('lift', 'parking', 'kitchen'), 'fir': ()}
LARGE = ('flat-living', 'flat-kitchen', 'flat-bedroom', 'flat-dining', 'flat-bathroom')

# (group, number) of the units with a story of their own
RENOVATED, MOVING, LEAVING = ('market', 3), ('park', 4), ('court', 7)
EMPTY_FLAT, EMPTY_SHOP, EMPTY_GARAGE = ('canal', 8), ('shops', 2), ('fir', 6)
LATE, PART_PAID, BURST = ('court', 4), ('market', 5), ('court', 2)
ENDING_SOON = (('park', 8), ('canal', 2), ('court', 9))
ENDED = {RENOVATED: -3, EMPTY_FLAT: -1, EMPTY_SHOP: -2, EMPTY_GARAGE: 0}      # the lease ended with the month before this one, counted from now
FIRMS = {('shops', 1): 'Marrowby Books', ('shops', 2): 'Tansywick Flowers', ('birch', 1): 'Fennimoor Design', ('birch', 2): 'Quillfeather Studio'}
NEIGHBOUR = {('fir', 1): ('court', 1), ('fir', 2): ('court', 5), ('fir', 3): ('court', 8), ('fir', 5): ('market', 1)}     # a garage let to a tenant of a flat

# --------------------------------------------------------------- firms and their work --

FIRM_LIST = [           # key, name, trade, rating
    ('plumber', T('Brookgate Plumbing', 'Hydraulika Brodek', 'Bachtor Sanitär', 'Fontanería Arroyal', 'Idraulica Ruscelli'), 'plumbing', 5),
    ('heating', T('Emberline Heating', 'Ciepło Żarek', 'Glutner Heizung', 'Calefacción Brasal', 'Termica Bracieri'), 'heating', 4),
    ('electric', T('Voltmere Electrics', 'Elektryka Prądnik', 'Stromberger Elektro', 'Electricidad Voltes', 'Elettrica Lampieri'), 'electrics', 5),
    ('glass', T('Clearpane Windows', 'Okna Szybiński', 'Scheibner Fenster', 'Ventanas Cristel', 'Vetreria Lastrini'), 'windows', 4),
    ('lift', T('Upwell Lifts', 'Windy Wznios', 'Hochwart Aufzüge', 'Ascensores Altamar', 'Ascensori Altieri'), 'lifts', 3),
    ('lock', T('Keystead Locks', 'Zamki Kluczyk', 'Schlüsselmann Schlösser', 'Cerrajería Llaveral', 'Serrature Chiavelli'), 'locks', 5),
    ('safety', T('Amberwatch Fire Safety', 'Ochrona Iskierka', 'Funkenwart Brandschutz', 'Seguridad Ascuas', 'Antincendio Favilla'), 'safety', 4),
    ('builder', T('Sandpiper Interiors', 'Wnętrza Biegus', 'Uferläufer Ausbau', 'Reformas Correlimos', 'Interni Piovanello'), 'building', 4),
]
FIRM = {f[0]: i for i, f in enumerate(FIRM_LIST)}

JOBS = {                # what, firm, urgency, cost from-to, who pays, photo before, photo after
    'pipe': (T('Burst pipe under the kitchen sink', 'Pęknięta rura pod zlewem', 'Rohrbruch unter der Spüle', 'Tubería rota bajo el fregadero', 'Tubo rotto sotto il lavello'), 'plumber', 'urgent', 180, 420, 'insurance', 'repair-pipe', 'repair-pipe-done'),
    'drain': (T('Leaking drain in the kitchen', 'Cieknący odpływ w kuchni', 'Undichter Abfluss in der Küche', 'Desagüe con fuga en la cocina', 'Scarico che perde in cucina'), 'plumber', 'soon', 90, 180, 'owner', 'repair-pipe', 'repair-pipe-done'),
    'tap': (T('Dripping tap in the bathroom', 'Kapiący kran w łazience', 'Tropfender Hahn im Bad', 'Grifo que gotea en el baño', 'Rubinetto che gocciola in bagno'), 'plumber', 'normal', 60, 120, 'owner', None, None),
    'radiator': (T('Radiator valve leaks', 'Cieknie zawór grzejnika', 'Heizkörperventil undicht', 'La válvula del radiador pierde agua', 'La valvola del radiatore perde'), 'heating', 'soon', 90, 210, 'owner', 'repair-heating', None),
    'cold': (T('Heating stays cold', 'Nie grzeje ogrzewanie', 'Heizung bleibt kalt', 'La calefacción no calienta', 'Il riscaldamento resta freddo'), 'heating', 'urgent', 120, 340, 'owner', 'repair-heating', None),
    'window': (T('Cracked window pane', 'Pęknięta szyba', 'Fensterscheibe gesprungen', 'Cristal de ventana agrietado', 'Vetro della finestra incrinato'), 'glass', 'soon', 140, 290, 'insurance', 'repair-window', None),
    'lock': (T('Front door lock sticks', 'Zacina się zamek w drzwiach', 'Türschloss klemmt', 'La cerradura se atasca', 'La serratura si inceppa'), 'lock', 'normal', 70, 150, 'tenant', 'repair-lock', None),
    'socket': (T('Socket has no power', 'Gniazdko nie działa', 'Steckdose ohne Strom', 'Un enchufe no funciona', 'Una presa non funziona'), 'electric', 'soon', 60, 130, 'owner', None, None),
    'light': (T('Light on the stairs is out', 'Nie świeci lampa na klatce', 'Licht im Treppenhaus defekt', 'No funciona la luz de la escalera', 'Luce delle scale guasta'), 'electric', 'normal', 50, 110, 'owner', 'repair-lamp', None),
    'lift': (T('Lift has stopped', 'Winda nie działa', 'Aufzug steht', 'El ascensor no funciona', 'L’ascensore è fermo'), 'lift', 'urgent', 320, 780, 'owner', 'repair-lift', None),
    'gate': (T('Garage door is stuck', 'Zacięła się brama garażu', 'Garagentor klemmt', 'La puerta del garaje no abre', 'La porta del box è bloccata'), 'lock', 'normal', 80, 190, 'owner', 'garage-door', None),
    'works': (T('Renovation: wiring, plaster, floors', 'Remont: instalacja, tynki, podłogi', 'Renovierung: Elektrik, Putz, Böden', 'Reforma: electricidad, yeso, suelos', 'Ristrutturazione: impianti, intonaco, pavimenti'), 'builder', 'normal', 0, 0, 'owner', 'flat-renovation', None),
}
# open today: job, unit or building, status, reported days ago, planned (days, minutes), cost
OPEN = [
    ('pipe', BURST, 'in_work', 0, (0, 7 * 60 + 30), None), ('radiator', ('court', 5), 'planned', 2, (0, 14 * 60), None), ('window', ('park', 7), 'planned', 3, (1, 10 * 60), None),
    ('light', 'market', 'reported', 1, None, None), ('gate', ('fir', 2), 'reported', 0, None, None), ('socket', ('court', 8), 'reported', 1, None, None),
    ('lift', 'birch', 'waiting', 4, (5, 8 * 60), None), ('lock', ('park', 9), 'waiting', 6, (2, 13 * 60), None), ('tap', ('canal', 3), 'planned', 5, (3, 11 * 60), None),
    ('works', RENOVATED, 'in_work', 48, (-20, 8 * 60), None)]
WINTER = (10, 11, 12, 1, 2, 3)

DUTIES = {              # kind of inspection -> words, firm
    'lift': (T('Lift', 'Winda', 'Aufzug', 'Ascensor', 'Ascensore'), 'lift'),
    'fire': (T('Fire extinguishers', 'Gaśnice', 'Feuerlöscher', 'Extintores', 'Estintori'), 'safety'),
    'gas': (T('Gas system', 'Instalacja gazowa', 'Gasanlage', 'Instalación de gas', 'Impianto a gas'), 'heating'),
    'chimney': (T('Chimneys', 'Kominy', 'Schornsteine', 'Chimeneas', 'Camini'), 'heating'),
    'electric': (T('Electrical system', 'Instalacja elektryczna', 'Elektrische Anlage', 'Instalación eléctrica', 'Impianto elettrico'), 'electric'),
}
NEXT_CHECK = [          # building, kind, next check in so many days, status
    ('canal', 'lift', -9, 'planned'), ('park', 'fire', 6, 'booked'), ('court', 'gas', 12, 'booked'), ('market', 'chimney', 25, 'planned'), ('birch', 'lift', 38, 'planned'),
    ('market', 'fire', 64, 'planned'), ('park', 'lift', 97, 'planned'), ('canal', 'fire', 118, 'planned'), ('court', 'chimney', 142, 'planned'), ('court', 'fire', 171, 'planned'),
    ('birch', 'fire', 205, 'planned'), ('market', 'gas', 233, 'planned'), ('fir', 'electric', 268, 'planned'), ('birch', 'electric', 301, 'planned')]

# enquiries: unit, stage, days ago, source
ENQUIRIES = [
    (EMPTY_FLAT, 'offer', 9, 'portal'), (EMPTY_FLAT, 'viewing', 4, 'portal'), (EMPTY_FLAT, 'enquiry', 1, 'website'), (EMPTY_FLAT, 'lost', 16, 'portal'),
    (EMPTY_SHOP, 'viewing', 6, 'sign'), (EMPTY_GARAGE, 'enquiry', 0, 'recommended'), (MOVING, 'contract', 24, 'portal'), (MOVING, 'lost', 27, 'website'),
    (LEAVING, 'viewing', 5, 'recommended'), (LEAVING, 'enquiry', 2, 'portal'), (EMPTY_SHOP, 'lost', 33, 'sign'), (EMPTY_FLAT, 'lost', 21, 'website'),
    (LEAVING, 'lost', 8, 'portal'), (EMPTY_SHOP, 'lost', 10, 'website'), (EMPTY_FLAT, 'lost', 9, 'portal'), (LEAVING, 'lost', 11, 'website'), (EMPTY_FLAT, 'lost', 10, 'recommended'), (EMPTY_SHOP, 'lost', 12, 'portal')]
# viewings: enquiry, days from today, start, who shows
VIEWINGS = [
    (0, -6, 16 * 60, 'owen'), (3, -11, 10 * 60 + 30, 'owen'), (6, -17, 15 * 60, 'owen'), (7, -20, 9 * 60 + 30, 'nina'), (10, -26, 14 * 60, 'nina'), (11, -15, 17 * 60, 'owen'),
    (1, 0, 9 * 60 + 30, 'owen'), (0, 0, 13 * 60, 'owen'), (4, 0, 15 * 60 + 30, 'nina'), (8, 1, 11 * 60, 'nina'), (2, 2, 16 * 60, 'owen'), (9, 4, 10 * 60, 'nina'), (5, 5, 12 * 60, 'nina')]
# what is over in this week, Monday to Saturday: enquiry, start, who shows
WEEK = [
    ((12, 9 * 60, 'nina'), (10, 14 * 60 + 30, 'nina')), ((13, 11 * 60 + 30, 'nina'),), ((14, 10 * 60, 'owen'), (11, 17 * 60 + 30, 'owen')),
    ((15, 14 * 60, 'nina'),), ((16, 9 * 60, 'owen'), (10, 13 * 60, 'nina')), ((17, 10 * 60, 'nina'),)]


def month_start(today, n=0):
    return add_months(today.replace(day=1), n)


def workday(d):
    """The day itself, or the Monday after a Sunday."""
    return d + DAY if d.weekday() == 6 else d


# ------------------------------------------------------------------------- the rows --

def rows(today):
    def day(d):
        n = (d - today).days
        return '@today' + (f'{n:+d}' if n else '')

    def at(d, minutes):
        return f'{day(d)}T{minutes // 60:02d}:{minutes % 60:02d}'

    def moment(plus, minutes):                  # a planned hour: never on a Sunday, except today
        return at(today + plus * DAY if plus == 0 else workday(today + plus * DAY), minutes)

    rnd = random.Random(2619)

    # ---- units
    units, where = [], {}
    for group, (kind, many) in UNITS.items():
        house = HOUSE['market' if group == 'shops' else group]
        turn = house            # so that neighbours do not show the same picture
        for n, floor, area, rooms in many:
            key = (group, n)
            where[key] = len(units)
            small = kind == 'flat' and rooms == 1
            if key == RENOVATED:
                photos = ['flat-renovation']
            elif key == EMPTY_FLAT:
                photos = ['flat-attic', 'flat-kitchen', 'flat-bathroom']
            elif small:
                photos = ['flat-living-small', 'flat-bathroom']
            elif kind == 'flat':
                show = LARGE[:4] + (('flat-balcony',) if group == 'park' else ())
                photos = [*show[turn % len(show):], *show[:turn % len(show)], LARGE[4]]
                turn += 1
                if key == MOVING:       # it stands beside LEAVING among the units to let
                    photos = ['flat-living', *(p for p in photos if p != 'flat-living')]
            else:
                photos = [{'shop': 'shop-inside', 'office': 'office-inside-2' if n == 2 else 'office-inside', 'garage': 'building-garages'}[kind]]
            status = 'renovation' if key == RENOVATED else 'free' if key in ENDED else 'notice' if key in (MOVING, LEAVING) else 'let'
            units.append({'name': join(same(f'{BUILDINGS[house][2]}, '), '', join(KIND_WORD[kind], ' ', same(str(n)))), 'building': [house], 'number': same(str(n)), 'floor': floor, 'kind': kind,
                          'area': area, 'rooms': rooms, 'rent': round(area * PER_METRE[group] / 5) * 5, 'service': round(area * SERVICE[kind]), 'status': status,
                          'photos': [f'{p}.jpg' for p in photos], 'equipment': list(EQUIPMENT[group]),
                          'meters': same('' if kind == 'garage' else f'W-{house + 1}{n:02d}-{310 + 7 * n}, E-{house + 1}{n:02d}-{820 + 3 * n}')})
            if kind == 'garage':
                del units[-1]['rooms'], units[-1]['meters']

    # ---- leases and tenants
    tenants, leases, lease_of, tenant_of, spans = [], [], {}, {}, []

    def tenant(key):
        if key in NEIGHBOUR:
            return tenant_of[NEIGHBOUR[key]]
        n = len(tenants)
        tenants.append({'name': same(FIRMS[key]) if key in FIRMS else person(NAMES_FROM + n), 'phone': phone(800 + n), 'email': f'tenant{n + 1}@mail.example'})
        return n

    for key, u in where.items():
        first = month_start(today)
        if key in ENDED:
            end, status = month_start(today, ENDED[key]) - DAY, 'ended'
            start = add_months(end + DAY, -12 * (2 + u % 2))
        elif key == MOVING:
            end, status, start = workday(today + 3 * DAY), 'notice', add_months(first, -27)
        else:
            ahead = 2 if key == LEAVING or key in ENDING_SOON else rnd.randrange(5, 31)
            end, status = add_months(first, ahead) - DAY, 'notice' if key == LEAVING else 'active'
            years = ahead // 12 + 1 + (rnd.randrange(0, 4) if ahead > 4 else 2)
            start = add_months(end + DAY, -12 * years)
        who = tenant(key)
        tenant_of[key], lease_of[key] = who, len(leases)
        rent, service = units[u]['rent'], units[u]['service']
        row = {'name': join(tenants[who]['name'], ' - ', units[u]['name']), 'tenant': [who], 'unit': [u], 'start': day(start), 'end': day(end),
               'rent': rent, 'service': service, 'deposit': rent * (1 if units[u]['kind'] == 'garage' else 3), 'status': status}
        if status == 'notice':
            row['notice_on'] = day(today - (58 if key == MOVING else 21) * DAY)
        if status == 'active':                  # the rent is looked at on every anniversary
            review = next(d for d in (add_months(start, 12 * k) for k in range(1, 40)) if d > today)
            if review < end:
                row['review_on'] = day(review)
        leases.append(row)
        spans.append((start, end))

    # ---- rent: the last twelve months and the next one
    rents = []
    for key, n in lease_of.items():
        start, end = spans[n]
        amount = leases[n]['rent'] + leases[n]['service']
        for k in range(-11, 2):
            month = month_start(today, k)
            if month < start or month > end:
                continue
            due = month + (RENT_DAY - 1) * DAY
            got = due - rnd.randrange(0, 6) * DAY
            paid = amount if got < today else 0
            if key == LATE and k >= -1:
                paid = 0
            elif key == PART_PAID and k == -1:
                paid = 400
            row = {'name': leases[n]['name'], 'lease': [n], 'month': day(month), 'due': day(due), 'amount': amount, 'paid': paid,
                   'status': 'paid' if paid == amount else 'late' if due < today else 'expected'}
            if paid:
                row['received_on'] = day(got)
            rents.append(row)

    # ---- repairs: what is open, then the finished ones of twelve months
    repairs = []
    caretaker = [WHO[b[8]] for b in BUILDINGS]

    def repair(job, place, status, reported, planned=None, done=None, cost=None):
        what, firm, urgency, low, high, payer, before, after = JOBS[job]
        unit = where.get(place) if isinstance(place, tuple) else None
        house = units[unit]['building'][0] if unit is not None else HOUSE[place]
        row = {'name': what, 'building': [house], 'urgency': urgency, 'status': status, 'reported': reported, 'caretaker': [caretaker[house]]}
        if unit is not None:
            row['unit'] = [unit]
            if place in tenant_of and units[unit]['status'] in ('let', 'notice'):
                row.update(reported_by=tenants[tenant_of[place]]['name'], phone=tenants[tenant_of[place]]['phone'])
        if job == 'pipe' and not done:
            row['description'] = T('Water ran into the cupboard. The tenant turned off the valve and put a bucket underneath.', 'Woda zalała szafkę. Najemca zakręcił zawór i podstawił wiadro.',
                                   'Wasser lief in den Schrank. Der Hahn ist zugedreht, ein Eimer steht darunter.', 'El agua entró en el armario. La llave está cerrada y hay un cubo debajo.',
                                   'L’acqua è finita nel mobile. Il rubinetto è chiuso e sotto c’è un secchio.')
        if before:
            row['before'] = f'{before}.jpg'
        if status != 'reported':
            row.update(contractor=[FIRM[firm]], payer=payer)
        if planned:
            row['planned'] = planned
        if done:
            row.update(done_on=day(done), cost=cost if cost is not None else round(rnd.randrange(low, high) / 5) * 5)
            if after:
                row['after'] = f'{after}.jpg'
        repairs.append(row)

    for job, place, status, ago, planned, cost in OPEN:
        repair(job, place, status, day(today - ago * DAY), moment(*planned) if planned else None, None, cost)
    homes = [k for k in where if k[0] in ('park', 'market', 'canal', 'court') and k not in (RENOVATED, EMPTY_FLAT)]
    ago = 9
    while ago < 350:
        d = today - ago * DAY
        cold = d.month in WINTER
        job = rnd.choices(['cold', 'radiator', 'drain', 'pipe', 'tap', 'window', 'lock', 'socket', 'light', 'lift', 'gate'],
                          [9 if cold else 0, 6 if cold else 1, 4, 1, 4, 3, 4, 4, 3, 2, 2])[0]
        place = rnd.choice(('park', 'canal', 'birch')) if job == 'lift' else rnd.choice(('market', 'court')) if job == 'light' else ('fir', rnd.randrange(1, 6)) if job == 'gate' else rnd.choice(homes)
        took = {'urgent': 1, 'soon': 3, 'normal': 6}[JOBS[job][2]] + rnd.randrange(0, 2)
        when = workday(d + took * DAY)
        repair(job, place, 'done', day(d), at(when, 60 * rnd.randrange(8, 16)), when)
        ago += rnd.randrange(5, 12)

    # ---- inspections: the next one of each kind and the one before it
    checks = []
    for house, kind, plus, status in NEXT_CHECK:
        text, firm = DUTIES[kind]
        due = today + plus * DAY
        name, base = join(text, ' - ', same(BUILDINGS[HOUSE[house]][2])), {'building': [HOUSE[house]], 'kind': kind, 'contractor': [FIRM[firm]]}
        checks.append({'name': name, **base, 'due': day(due), 'status': status})
        checks.append({'name': name, **base, 'due': day(due - 365 * DAY), 'done_on': day(due - (365 + 3) * DAY), 'status': 'done'})

    # ---- letting
    enquiries = []
    for n, (key, stage, ago, source) in enumerate(ENQUIRIES):
        enquiries.append({'name': person(NAMES_FROM + 60 + n), 'unit': [where[key]], 'phone': phone(900 + n), 'email': f'enquiry{n + 1}@mail.example', 'stage': stage, 'source': source,
                          'received': day(today - ago * DAY)})
    viewings = []
    this_week = [(n, wd - today.weekday(), start, who) for wd, shown in enumerate(WEEK) if wd < today.weekday() for n, start, who in shown]
    for n, plus, start, who in VIEWINGS + this_week:
        over = plus < 0         # today's stay planned, so that the day fits at any hour
        viewings.append({'name': join(enquiries[n]['name'], ' - ', units[enquiries[n]['unit'][0]]['name']), 'enquiry': [n], 'unit': enquiries[n]['unit'], 'start': moment(plus, start), 'end': moment(plus, start + 30),
                         'shown_by': [WHO[who]], 'status': 'done' if over else 'planned'})

    # ---- hand-overs: the one of this week, the new tenant after it, and those of the last year
    handovers = []

    def handover(key, kind, d, minutes, with_lease=True):
        u, done = where[key], d < today
        house = units[u]['building'][0]
        words = T('Moving in', 'Wprowadzenie', 'Einzug', 'Entrada', 'Ingresso') if kind == 'in' else T('Moving out', 'Wyprowadzka', 'Auszug', 'Salida', 'Uscita')
        row = {'name': join(words, ' - ', units[u]['name']), 'unit': [u], 'kind': kind, 'at': at(d, minutes), 'by': [caretaker[house]], 'status': 'done' if done else 'planned'}
        if with_lease:
            row['lease'] = [lease_of[key]]
        if done:
            row.update(keys=2 if units[u]['kind'] in ('garage', 'shop') else 3, photos=['keys-handover.jpg'],
                       condition=T('Clean and empty, no damage.', 'Czysto i pusto, bez uszkodzeń.', 'Sauber und leer, keine Schäden.', 'Limpio y vacío, sin daños.', 'Pulito e vuoto, senza danni.') if kind == 'out'
                       else T('Handed over in good order.', 'Przekazano w dobrym stanie.', 'In gutem Zustand übergeben.', 'Entregado en buen estado.', 'Consegnato in buono stato.'))
            if units[u]['kind'] != 'garage':
                row.update(water=140 + 11 * u, electricity=5200 + 137 * u, photos=['keys-handover.jpg', 'meter-water.jpg'])
        handovers.append(row)

    leaving_on = spans[lease_of[MOVING]][1]
    handover(MOVING, 'out', leaving_on, 10 * 60)
    handover(MOVING, 'in', workday(leaving_on + 5 * DAY), 15 * 60, with_lease=False)
    handover(LEAVING, 'out', spans[lease_of[LEAVING]][1], 9 * 60)
    for slot, key in enumerate(ENDED):          # two may end on the same day: one hour each
        handover(key, 'out', spans[lease_of[key]][1], 9 * 60 + 90 * slot)
    for slot, (key, n) in enumerate(lease_of.items()):
        if today - 365 * DAY < spans[n][0]:
            handover(key, 'in', spans[n][0], 8 * 60 + 60 * (slot % 9))

    # ---- water meters, read once a year
    readings = []
    read = workday(today - 24 * DAY)
    for (group, n), u in where.items():
        if units[u]['kind'] == 'flat':
            before = 210 + 17 * u
            used = 0 if (group, n) == RENOVATED else 28 * units[u]['rooms'] + rnd.randrange(0, 22)
            readings.append({'name': units[u]['name'], 'unit': [u], 'kind': 'water', 'read_on': day(read), 'previous': before, 'value': before + used, 'photo': 'meter-water.jpg'})

    # ---- tasks
    tasks = []

    def task(text, who, plus, status, key=None):
        tasks.append({'name': text, 'person': [WHO[who]], 'due': day(today + plus * DAY), 'status': status, **({'lease': [lease_of[key]]} if key else {})})

    left = (leaving_on - today).days
    for text, who, plus, status in zip(NOTICE_TASKS, ('owen', 'walter', 'owen', 'owen', 'grace'), (-50, -30, -26, left + 14, left + 30), ('done', 'done', 'done', 'todo', 'todo')):
        task(text, who, plus, status, MOVING)
    gone = (spans[lease_of[LEAVING]][1] - today).days
    for text, who, plus, status in zip(NOTICE_TASKS, ('nina', 'sam', 'nina', 'nina', 'grace'), (-15, 2, -8, gone + 14, gone + 30), ('done', 'doing', 'done', 'todo', 'todo')):
        task(text, who, plus, status, LEAVING)
    task(T('Call about the late rent', 'Zadzwonić w sprawie zaległego czynszu', 'Wegen der offenen Miete anrufen', 'Llamar por el alquiler atrasado', 'Chiamare per l’affitto in ritardo'), 'nina', 0, 'todo', LATE)
    task(T('Agree how the balance is paid', 'Ustalić spłatę reszty', 'Zahlung des Rests vereinbaren', 'Acordar el pago del resto', 'Concordare il pagamento del saldo'), 'nina', 1, 'todo', PART_PAID)
    task(T('Book the lift inspection', 'Umówić przegląd windy', 'Aufzugsprüfung vereinbaren', 'Reservar la inspección del ascensor', 'Prenotare il controllo dell’ascensore'), 'walter', -1, 'doing')
    for key, plus in zip(ENDING_SOON, (0, 3, 6)):
        task(T('Offer a new lease', 'Zaproponować nową umowę', 'Neuen Vertrag anbieten', 'Ofrecer un contrato nuevo', 'Proporre un nuovo contratto'), 'owen', plus, 'todo', key)

    # ---- documents: every current lease has its agreement, some an insurance certificate
    documents = []
    for key, n in lease_of.items():
        if leases[n]['status'] == 'ended':
            continue
        documents.append({'name': join(T('Lease', 'Umowa najmu', 'Mietvertrag', 'Contrato', 'Contratto'), ' - ', units[where[key]]['name']), 'lease': [n], 'kind': 'lease', 'dated': day(spans[n][0]), 'valid_until': day(spans[n][1]), 'file': 'sample-lease.pdf'})
        if units[where[key]]['kind'] in ('shop', 'office'):
            documents.append({'name': join(T('Insurance', 'Ubezpieczenie', 'Versicherung', 'Seguro', 'Assicurazione'), ' - ', units[where[key]]['name']), 'lease': [n], 'kind': 'insurance', 'dated': day(today - 320 * DAY), 'valid_until': day(today + 45 * DAY)})

    return {
        'people': [{'name': name, 'role': role, 'phone': phone(980 + n), 'email': (f'{key}@owner.example' if role == 'owner' else f'{key}@tallowmere.example') if n else '@me.email'} for n, (key, name, role) in enumerate(PEOPLE)],
        'buildings': [{'name': same(name), 'kind': kind, 'address': same(f'{address}, {TOWN}'), 'year': year, 'owner': [WHO[owner]], 'manager': [WHO[office]], 'caretaker': [WHO[care]],
                       'photos': [f'{p}.jpg' for p in photos], 'description': text} for _k, name, _s, kind, address, year, owner, office, care, photos, text in BUILDINGS],
        'units': units, 'tenants': tenants, 'leases': leases, 'rents': rents,
        'contractors': [{'name': name, 'trade': trade, 'contact': person(NAMES_FROM + 80 + n), 'phone': phone(940 + n), 'email': f'firm{n + 1}@trade.example', 'rating': stars} for n, (_k, name, trade, stars) in enumerate(FIRM_LIST)],
        'repairs': repairs, 'inspections': checks, 'enquiries': enquiries, 'viewings': viewings, 'handovers': handovers, 'readings': readings, 'tasks': tasks, 'documents': documents,
    }


NOTICE_TASKS = [
    T('Confirm the notice in writing', 'Potwierdzić wypowiedzenie na piśmie', 'Kündigung schriftlich bestätigen', 'Confirmar el preaviso por escrito', 'Confermare la disdetta per iscritto'),
    T('Look at the flat before the move', 'Obejrzeć mieszkanie przed wyprowadzką', 'Wohnung vor dem Auszug ansehen', 'Ver el piso antes de la mudanza', 'Vedere l’appartamento prima del trasloco'),
    T('Advertise the flat', 'Wystawić ogłoszenie', 'Wohnung inserieren', 'Anunciar el piso', 'Pubblicare l’annuncio'),
    T('Settle the service charge', 'Rozliczyć opłaty', 'Nebenkosten abrechnen', 'Liquidar los gastos', 'Conguagliare le spese'),
    T('Return the deposit', 'Zwrócić kaucję', 'Kaution zurückzahlen', 'Devolver la fianza', 'Restituire la cauzione'),
]
