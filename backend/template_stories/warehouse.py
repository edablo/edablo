# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/warehouse.py -- T2663: Larkfen Garden Trade, a made-up wholesaler of
# garden goods: eight people who sell pots, tools, watering, soil and lanterns to garden centres,
# hotels and shops.
#
# The stock is never written down. Every piece that comes in, goes out or changes its place is a
# line of ONE table (moves); a place counts its own lines, an article counts its places. The lines
# of an order and of a delivery are such lines too.
#
# Rules, checked by scripts/test_story_warehouse.py for 400 days in a row: no place and no article
# is ever below zero, on no day of the year; what is shipped has left the shelf and what is open
# has not; three articles are low and nobody has ordered them, others are low
# with a delivery on its way; one order is late because it waits for a delivery.
#
# How the year is made: first the orders, then the deliveries that make them possible (a delivery
# comes on the day the shelf would run low), then the last deliveries are trimmed so that today
# looks as wanted. Every day is an open day, so the demo is full on a Sunday too. PURE.

import datetime as dt
import random
from collections import defaultdict

from .clinic import LANGS, MONTHS, T, join, person, phone, same

NAMES_FROM = 489                # the service demo ends before, production starts at 520
AHEAD = 8

# ------------------------------------------------------------------------------ team --

# name, role; the first one installs the template
TEAM = [
    (T('Judith Fennick', 'Judyta Fenik', 'Judith Fennig', 'Judit Fenollar', 'Giuditta Fenici'), 'manager'),
    (T('Marcus Tolley', 'Marek Tolak', 'Markus Tolle', 'Marcos Tolosa', 'Marco Tolli'), 'sales'),
    (T('Leila Harrowby', 'Lena Harasim', 'Leila Harrer', 'Leila Haro', 'Leila Arrighi'), 'purchasing'),
    (T('Walter Brisco', 'Walenty Brzoza', 'Walter Brisch', 'Gualterio Brisa', 'Walter Brisi'), 'warehouse'),
    (T('Tilda Marrick', 'Tilda Marciniak', 'Tilda Marrig', 'Matilde Marrero', 'Tilde Marrone'), 'warehouse'),
    (T('Owen Pellew', 'Olgierd Pelc', 'Ole Pellmann', 'Omar Pellicer', 'Omar Pelliccia'), 'warehouse'),
    (T('Gareth Stobart', 'Gerard Stobiecki', 'Gerd Stober', 'Gerardo Estopa', 'Gerardo Stoppa'), 'driver'),
    (T('Ruth Ambler', 'Ruta Ambroziak', 'Ruth Amberg', 'Rut Ambrona', 'Ruth Ambrogi'), 'driver'),
]
PICKERS, DRIVERS = (3, 4, 5), (6, 7)

# ------------------------------------------------------------------------- partners --

# name, days from order to delivery
SUPPLIERS = [('Claymarsh Pottery Works', 9), ('Ironfold Tools', 6), ('Raincroft Watering', 7), ('Peatholm Soils', 4),
             ('Brightwick Lanterns', 12), ('Willowstrand Baskets', 10), ('Oakenshaw Timber Goods', 8), ('Seedlow and Sons', 5)]
CLAY, IRON, RAIN, PEAT, BRIGHT, WILLOW, OAK, SEED = range(8)

# name, kind, size of its orders
CUSTOMERS = [
    ('Thistlecombe Garden Centre', 'centre', 3), ('Marlowdene Garden Centre', 'centre', 3), ('Pennyroyd Garden Centre', 'centre', 2), ('Applethwick Garden Centre', 'centre', 3), ('Kettlemoor Home and Garden', 'centre', 2),
    ('Hollinbrake Nursery', 'nursery', 2), ('Moorwick Lane Nursery', 'nursery', 1), ('Wexmarsh Landscapes', 'landscape', 2), ('Stonehurl Landscapes', 'landscape', 2), ('Greengarrow Gardens', 'landscape', 1),
    ('Hotel Amberlyne', 'hotel', 1), ('Quayhollow Hotel', 'hotel', 1), ('Larchmarrow House Hotel', 'hotel', 1), ('Cloverhythe Campsite', 'hotel', 1),
    ('Rosenfell Flowers', 'shop', 1), ('Tansybrook Florist', 'shop', 1), ('Pottingdale Shop', 'shop', 2), ('Brindlecote Farm Shop', 'shop', 1), ('Oxlade Green Farm Shop', 'shop', 1), ('Wickerholt Interiors', 'shop', 1),
    ('Dunnowmere Town Council', 'public', 2), ('Ivelstone Parks', 'public', 2),
]
STREETS = T('12 Mill Lane|4 Orchard Road|27 Station Road|9 Harbour Street|31 Church Lane|6 Meadow Way|18 Bridge Street|2 Old Brewery Yard', 'ul. Młyńska 12|ul. Sadowa 4|ul. Dworcowa 27|ul. Portowa 9|ul. Kościelna 31|ul. Łąkowa 6|ul. Mostowa 18|ul. Browarna 2',
            'Mühlweg 12|Obstgartenstraße 4|Bahnhofstraße 27|Hafenstraße 9|Kirchgasse 31|Wiesenweg 6|Brückenstraße 18|Brauhof 2',
            'Calle del Molino 12|Camino del Huerto 4|Calle de la Estación 27|Calle del Puerto 9|Calle de la Iglesia 31|Camino del Prado 6|Calle del Puente 18|Patio de la Cervecería 2',
            'Via del Mulino 12|Via del Frutteto 4|Via della Stazione 27|Via del Porto 9|Via della Chiesa 31|Via del Prato 6|Via del Ponte 18|Cortile della Birreria 2')

# ------------------------------------------------------------------------- articles --

WARM = (.4, .6, 1.2, 1.7, 1.8, 1.4, 1.0, .8, .8, .6, .4, .3)         # January to December
EVEN = (.8, .8, 1.1, 1.2, 1.2, 1.1, 1.0, 1.0, 1.0, 1.0, .9, .9)
DARK = (.5, .4, .4, .4, .5, .6, .6, .8, 1.4, 1.9, 2.2, 1.9)

# key, name, group, picture, supplier, buying price, selling price, half of the minimum, pieces in a box, season, how often it is asked for, area, second place
ITEMS = [
    ('terra14', T('Terracotta pot 14 cm', 'Doniczka z terakoty 14 cm', 'Terrakottatopf 14 cm', 'Maceta de terracota 14 cm', 'Vaso in terracotta 14 cm'), 'pots', 'pot-terracotta', CLAY, 1.1, 2.4, 240, 24, WARM, 9, 'A', True),
    ('terra20', T('Terracotta pot 20 cm', 'Doniczka z terakoty 20 cm', 'Terrakottatopf 20 cm', 'Maceta de terracota 20 cm', 'Vaso in terracotta 20 cm'), 'pots', 'pot-terracotta', CLAY, 2.1, 4.4, 240, 24, WARM, 10, 'A', True),
    ('terra30', T('Terracotta pot 30 cm', 'Doniczka z terakoty 30 cm', 'Terrakottatopf 30 cm', 'Maceta de terracota 30 cm', 'Vaso in terracotta 30 cm'), 'pots', 'pot-terracotta', CLAY, 5.2, 10.9, 96, 12, WARM, 7, 'A', True),
    ('glazed24', T('Glazed pot 24 cm', 'Doniczka szkliwiona 24 cm', 'Glasierter Topf 24 cm', 'Maceta esmaltada 24 cm', 'Vaso smaltato 24 cm'), 'pots', 'pot-glazed', CLAY, 7.4, 15.9, 72, 12, EVEN, 6, 'A', True),
    ('saucer', T('Terracotta saucer 20 cm', 'Podstawka z terakoty 20 cm', 'Terrakotta-Untersetzer 20 cm', 'Plato de terracota 20 cm', 'Sottovaso in terracotta 20 cm'), 'pots', 'pot-saucer', CLAY, .9, 2.1, 192, 24, WARM, 6, 'A', False),
    ('zinc80', T('Zinc planter 80 cm', 'Donica cynkowa 80 cm', 'Zinkkasten 80 cm', 'Jardinera de zinc 80 cm', 'Fioriera in zinco 80 cm'), 'pots', 'pot-zinc', IRON, 19, 38, 24, 4, WARM, 5, 'Y', False),
    ('hanging', T('Hanging basket 35 cm', 'Kosz wiszący 35 cm', 'Hängekorb 35 cm', 'Cesta colgante 35 cm', 'Cesto da appendere 35 cm'), 'pots', 'pot-hanging', WILLOW, 4.6, 9.9, 60, 12, WARM, 5, 'A', False),
    ('trowel', T('Hand trowel', 'Łopatka ogrodowa', 'Handschaufel', 'Pala de mano', 'Paletta da giardino'), 'tools', 'tool-trowel', IRON, 3.4, 7.9, 72, 12, WARM, 6, 'S', False),
    ('shears', T('Pruning shears', 'Sekator', 'Gartenschere', 'Tijera de podar', 'Cesoia da potatura'), 'tools', 'tool-shears', IRON, 8.2, 17.9, 60, 10, EVEN, 7, 'S', False),
    ('hedge', T('Hedge shears', 'Nożyce do żywopłotu', 'Heckenschere', 'Tijera cortasetos', 'Cesoia per siepi'), 'tools', 'tool-hedge', IRON, 13.5, 27.9, 30, 6, EVEN, 4, 'S', False),
    ('spade', T('Garden spade', 'Szpadel ogrodowy', 'Gartenspaten', 'Laya de jardín', 'Vanga da giardino'), 'tools', 'tool-spade', IRON, 14.2, 29.9, 36, 6, EVEN, 5, 'A', False),
    ('rake', T('Leaf rake', 'Grabie do liści', 'Laubrechen', 'Rastrillo para hojas', 'Rastrello per foglie'), 'tools', 'tool-rake', IRON, 8.9, 18.9, 36, 6, DARK, 5, 'A', False),
    ('gloves_m', T('Garden gloves, size M', 'Rękawice ogrodowe, rozmiar M', 'Gartenhandschuhe, Größe M', 'Guantes de jardín, talla M', 'Guanti da giardino, taglia M'), 'tools', 'tool-gloves', SEED, 1.9, 4.5, 120, 12, EVEN, 6, 'S', False),
    ('gloves_l', T('Garden gloves, size L', 'Rękawice ogrodowe, rozmiar L', 'Gartenhandschuhe, Größe L', 'Guantes de jardín, talla L', 'Guanti da giardino, taglia L'), 'tools', 'tool-gloves', SEED, 1.9, 4.5, 120, 12, EVEN, 6, 'S', False),
    ('can', T('Watering can 9 litres', 'Konewka 9 litrów', 'Gießkanne 9 Liter', 'Regadera 9 litros', 'Annaffiatoio 9 litri'), 'water', 'water-can', RAIN, 9.8, 21, 48, 6, WARM, 6, 'A', True),
    ('hose20', T('Garden hose 20 m', 'Wąż ogrodowy 20 m', 'Gartenschlauch 20 m', 'Manguera 20 m', 'Tubo da giardino 20 m'), 'water', 'water-hose', RAIN, 13.9, 28.9, 36, 6, WARM, 6, 'A', False),
    ('hose50', T('Garden hose 50 m', 'Wąż ogrodowy 50 m', 'Gartenschlauch 50 m', 'Manguera 50 m', 'Tubo da giardino 50 m'), 'water', 'water-hose', RAIN, 29, 59, 12, 4, WARM, 3, 'A', False),
    ('nozzle', T('Spray nozzle', 'Końcówka zraszająca', 'Gartenbrause', 'Pistola de riego', 'Pistola per irrigazione'), 'water', 'water-nozzle', RAIN, 3.1, 7.2, 72, 12, WARM, 5, 'S', False),
    ('barrel', T('Rain barrel 210 litres', 'Beczka na deszczówkę 210 litrów', 'Regentonne 210 Liter', 'Barril de lluvia 210 litros', 'Botte per l’acqua piovana 210 litri'), 'water', 'water-barrel', RAIN, 34, 69, 16, 4, WARM, 4, 'Y', False),
    ('soil40', T('Potting soil 40 litres', 'Ziemia do kwiatów 40 litrów', 'Blumenerde 40 Liter', 'Sustrato 40 litros', 'Terriccio 40 litri'), 'soil', 'soil-bag', PEAT, 3.2, 6.9, 240, 30, WARM, 10, 'Y', True),
    ('soil20', T('Herb soil 20 litres', 'Ziemia do ziół 20 litrów', 'Kräutererde 20 Liter', 'Sustrato para hierbas 20 litros', 'Terriccio per erbe 20 litri'), 'soil', 'soil-bag', PEAT, 2.4, 5.2, 120, 30, WARM, 6, 'Y', False),
    ('bark', T('Bark mulch 60 litres', 'Kora ogrodowa 60 litrów', 'Rindenmulch 60 Liter', 'Corteza 60 litros', 'Corteccia 60 litri'), 'soil', 'soil-bark', PEAT, 3.9, 8.4, 120, 30, EVEN, 7, 'Y', True),
    ('clay', T('Clay granules 10 litres', 'Keramzyt 10 litrów', 'Blähton 10 Liter', 'Arcilla expandida 10 litros', 'Argilla espansa 10 litri'), 'soil', 'soil-clay', PEAT, 3.3, 7.1, 80, 20, EVEN, 5, 'Y', False),
    ('lantern_s', T('Lantern, small', 'Lampion mały', 'Laterne, klein', 'Farol pequeño', 'Lanterna piccola'), 'light', 'light-lantern', BRIGHT, 8.9, 18.9, 48, 6, DARK, 6, 'A', True),
    ('lantern_l', T('Lantern, large', 'Lampion duży', 'Laterne, groß', 'Farol grande', 'Lanterna grande'), 'light', 'light-lantern', BRIGHT, 16.5, 34.9, 36, 6, DARK, 5, 'A', True),
    ('string', T('String lights 10 m', 'Girlanda świetlna 10 m', 'Lichterkette 10 m', 'Guirnalda de luces 10 m', 'Filo di luci 10 m'), 'light', 'light-string', BRIGHT, 7.2, 15.9, 60, 12, DARK, 7, 'S', False),
    ('candle', T('Outdoor candle', 'Świeca ogrodowa', 'Gartenkerze', 'Vela de exterior', 'Candela da esterno'), 'light', 'light-candle', BRIGHT, 2.9, 6.4, 96, 12, DARK, 6, 'S', False),
    ('basket_s', T('Willow basket, small', 'Kosz wiklinowy mały', 'Weidenkorb, klein', 'Cesta de mimbre pequeña', 'Cesto di vimini piccolo'), 'home', 'home-basket', WILLOW, 5.2, 11.5, 48, 8, EVEN, 5, 'A', False),
    ('basket_l', T('Willow basket, large', 'Kosz wiklinowy duży', 'Weidenkorb, groß', 'Cesta de mimbre grande', 'Cesto di vimini grande'), 'home', 'home-basket', WILLOW, 9.4, 19.9, 40, 8, EVEN, 5, 'A', False),
    ('twine', T('Jute twine 100 m', 'Sznurek jutowy 100 m', 'Juteschnur 100 m', 'Cordel de yute 100 m', 'Spago di iuta 100 m'), 'home', 'home-twine', SEED, 1.6, 3.9, 96, 12, EVEN, 5, 'S', False),
    ('labels', T('Wooden plant labels, 25 pieces', 'Drewniane etykiety do roślin, 25 sztuk', 'Pflanzschilder aus Holz, 25 Stück', 'Etiquetas de madera, 25 piezas', 'Etichette in legno, 25 pezzi'), 'home', 'home-labels', SEED, 1.2, 3.1, 96, 12, WARM, 4, 'S', False),
    ('birdhouse', T('Bird house', 'Budka dla ptaków', 'Nistkasten', 'Casita para pájaros', 'Casetta per uccelli'), 'home', 'home-birdhouse', OAK, 7.1, 15.5, 36, 6, EVEN, 5, 'A', False),
    ('feeder', T('Bird feeder', 'Karmnik dla ptaków', 'Vogelfutterhaus', 'Comedero para pájaros', 'Mangiatoia per uccelli'), 'home', 'home-feeder', OAK, 9.8, 21.5, 30, 6, DARK, 5, 'A', False),
    ('apron', T('Garden apron', 'Fartuch ogrodowy', 'Gartenschürze', 'Delantal de jardín', 'Grembiule da giardino'), 'home', 'home-apron', SEED, 9.2, 19.9, 20, 5, WARM, 3, 'S', False),
]
ITEM = {x[0]: n for n, x in enumerate(ITEMS)}
AREAS = {'A': 'hall', 'S': 'small', 'Y': 'yard', 'B': 'high'}
BUY, MINIMUM, BOX = [x[5] for x in ITEMS], [2 * x[7] for x in ITEMS], [x[8] for x in ITEMS]

# what today looks like: how much is FREE of an article, as a share of its minimum
LOW = {'gloves_l': .5, 'candle': .75, 'twine': .4}                                  # nobody has ordered it yet
COMING = {'terra20': .5, 'soil40': .6, 'basket_l': .6, 'can': .5}                   # low, a delivery is on its way
SHORT = {'string': -.4}                                                             # more is promised than there is
ASKED = {'feeder': .6}                                                              # the order to the supplier is written, not sent
WANTED = {**LOW, **COMING, **SHORT, **ASKED}
ASLEEP = ('hose50', 'apron')                                                        # nobody has bought it for months

# the orders that are open today: day to ship, status, who picks (None = nobody yet), lines, the kind of the first line
OPEN = [
    (-1, 'picking', 3, 3, 'string'), (0, 'packed', 4, 3, None), (0, 'picking', 0, 4, None), (0, 'picking', 5, 3, None), (1, 'picking', 4, 2, None), (1, 'new', 0, 3, 'string'), (1, 'new', None, 3, 'terra20'), (2, 'new', None, 2, None),
    (2, 'new', 3, 3, 'soil40'), (3, 'new', None, 3, None), (4, 'new', None, 2, 'can'), (5, 'new', None, 3, None), (6, 'new', None, 2, None), (8, 'new', None, 2, None),
]
# the deliveries still to come: supplier, expected, status, articles
DUE = [(CLAY, 0, 'confirmed', ('terra20', 'saucer')), (RAIN, -2, 'ordered', ('can', 'nozzle')), (BRIGHT, 1, 'confirmed', ('string',)), (PEAT, 0, 'confirmed', ('soil40',)), (WILLOW, 4, 'confirmed', ('basket_l', 'hanging')), (IRON, 7, 'ordered', ('spade', 'rake')), (OAK, 9, 'request', ('feeder',))]

ORDER_NOTES = [T('Please deliver before ten in the morning.', 'Prosimy o dostawę przed dziesiątą rano.', 'Bitte vor zehn Uhr morgens liefern.', 'Entregar antes de las diez de la mañana.', 'Consegnare prima delle dieci del mattino.'),
               T('Use the entrance on the yard side.', 'Wjazd od strony podwórza.', 'Bitte die Einfahrt am Hof benutzen.', 'Entrar por el lado del patio.', 'Usare l’ingresso dal cortile.'),
               T('Call half an hour before you arrive.', 'Prosimy o telefon pół godziny przed przyjazdem.', 'Bitte eine halbe Stunde vorher anrufen.', 'Llamar media hora antes de llegar.', 'Telefonare mezz’ora prima dell’arrivo.')]
BROKEN = T('One box was damaged on the way: four pots are broken. The supplier replaces them.', 'Jeden karton uszkodzony w transporcie: cztery doniczki pęknięte. Dostawca je wymieni.', 'Ein Karton wurde unterwegs beschädigt: vier Töpfe sind zerbrochen. Der Lieferant ersetzt sie.',
           'Una caja se dañó en el transporte: cuatro macetas rotas. El proveedor las repone.', 'Una scatola si è danneggiata nel trasporto: quattro vasi rotti. Il fornitore li sostituisce.')
LATE_NOTE = T('The supplier says: two days later than promised.', 'Dostawca informuje: dwa dni później niż obiecano.', 'Der Lieferant meldet: zwei Tage später als zugesagt.', 'El proveedor avisa: dos días más tarde de lo previsto.', 'Il fornitore avvisa: due giorni più tardi del previsto.')
WORDS = {'move': T('Refill', 'Uzupełnienie', 'Nachfüllen', 'Reposición', 'Rifornimento'), 'damage': T('Broken', 'Uszkodzone', 'Bruch', 'Roto', 'Rotto'), 'count': T('Count', 'Inwentaryzacja', 'Inventur', 'Recuento', 'Inventario'),
         'return': T('Return', 'Zwrot', 'Rückgabe', 'Devolución', 'Reso')}


def day(n):
    return f'@today{n:+d}' if n else '@today'


def ean(n):
    """A 13-digit number from the range shops use inside their own house only (it starts with 2)."""
    d = f'20{4100000 + n * 137:010d}'
    return d + str(-sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(d)) % 10)


def boxes(pieces, n):
    """`pieces` rounded up to whole boxes of article n."""
    return -(-int(pieces) // BOX[n]) * BOX[n]


# ------------------------------------------------------------------------- the year --

def _past_orders(R, today, start):
    """Orders shipped from `start` to today: [{customer, day, ship_by, ordered, lines {article: pieces}}]"""
    out, due = [], 0.0
    for d in range(start, 0):
        month = (today + dt.timedelta(days=d)).month - 1
        due += R.uniform(.4, 1.6) * (.75 + .3 * WARM[month])
        while due >= 1:
            due -= 1
            c = R.choices(range(len(CUSTOMERS)), [x[2] for x in CUSTOMERS])[0]
            out.append({'customer': c, 'day': d, 'ship_by': d - (R.random() < .06), 'ordered': d - R.randint(1, 5), 'lines': _basket(R, c, month, d, R.choice((2, 3, 3, 4)))})
    recent = [o for o in out if -60 < o['day'] < -4]             # everything but the two sleepers was sold lately
    for i, x in enumerate(ITEMS):
        if x[0] not in ASLEEP and not any(i in o['lines'] for o in recent):
            R.choice(recent)['lines'][i] = BOX[i]
    for _ in range(2):                                          # two have left this morning
        c = R.randrange(5)
        out.append({'customer': c, 'day': 0, 'ship_by': 0, 'ordered': -3, 'lines': _basket(R, c, today.month - 1, 0, 3)})
    return out


def _basket(R, customer, month, d, n):
    free = [i for i, x in enumerate(ITEMS) if not (x[0] in ASLEEP and d > -130) and not (x[0] in WANTED and d >= 0)]
    lines = {}
    while len(lines) < n:
        i = R.choices(free, [ITEMS[i][10] * ITEMS[i][9][month] for i in free])[0]
        lines[i] = BOX[i] * max(1, round(MINIMUM[i] / BOX[i] * R.uniform(.2, .5) * (1 + CUSTOMERS[customer][2]) / 2))
    return lines


def _arrivals(out_by_day, start, reserved):
    """{article: {day: pieces}} and the opening stock: a delivery comes on the day the shelf would run low."""
    came, opening = [defaultdict(int) for _ in ITEMS], [boxes(1.6 * m, n) for n, m in enumerate(MINIMUM)]
    stock = opening[:]
    for d in range(start, 1):
        need = out_by_day.get(d) or {}
        dry = {ITEMS[i][4] for i, q in need.items() if stock[i] - q < .35 * MINIMUM[i]}
        for i, x in enumerate(ITEMS):
            # who delivers brings the other articles that are getting low as well
            if x[4] in dry and stock[i] - need.get(i, 0) < .9 * MINIMUM[i] and d < 0 and not (x[0] in ASLEEP and d > -130):
                came[i][d] += boxes(1.8 * MINIMUM[i], i)
                stock[i] += came[i][d]
            elif d == 0 and stock[i] < need.get(i, 0):
                came[i][-1] += boxes(need[i], i)
                stock[i] += boxes(need[i], i)
            stock[i] -= need.get(i, 0)
    # today: trim (or raise) the last deliveries until what is free is what the story wants
    for i, x in enumerate(ITEMS):
        free = stock[i] - reserved.get(i, 0)
        if x[0] in WANTED:
            extra = free - round(WANTED[x[0]] * MINIMUM[i])
        else:
            extra = min(0, free - round(1.15 * MINIMUM[i]))
        if extra < 0:
            last = max((d for d in came[i] if d >= -40), default=None)
            if last is None:
                last = -3 - i % 9
            came[i][last] += boxes(-extra, i)
        while extra >= BOX[i]:
            last = max(came[i], default=None)
            cut = min(extra // BOX[i] * BOX[i], opening[i] if last is None else came[i][last])
            if last is None:
                opening[i] -= cut
                break
            came[i][last] -= cut
            extra -= cut
            if not came[i][last]:
                del came[i][last]
    return came, opening


def _places():
    """[(name, area, article or None)], and {article: (place to pick from, second place or None)}"""
    rows, where, count = [], {}, defaultdict(int)

    def add(area, i):
        count[area] += 1
        rows.append((f'{area}-{count[area]:02d}', area, i))
        return len(rows) - 1
    for area in 'ASY':
        for i, x in enumerate(ITEMS):
            if x[11] == area:
                where[i] = [add(area, i), None]
        add(area, None)                                          # one free place in every area
    for i, x in enumerate(ITEMS):
        if x[12]:
            where[i][1] = add('B', i)
    add('B', None)
    return rows, where


def rows(today):
    R = random.Random(2663)
    first = dt.date(today.year - 1, today.month, 1)             # the twelve finished months, and the one that runs
    start = (first - today).days
    past = _past_orders(R, today, start)

    # ---- the open orders of today
    month, open_orders, reserved, out_by_day = today.month - 1, [], defaultdict(int), defaultdict(lambda: defaultdict(int))
    busy = R.sample(range(len(CUSTOMERS)), len(OPEN))
    for (ship, status, who, n, special), c in zip(OPEN, busy):
        lines = _basket(R, c, month, 1, n - bool(special))
        if special:
            i = ITEM[special]
            lines = {i: boxes(.35 * MINIMUM[i], i), **lines}
        done = {'packed': n, 'picking': n // 2}.get(status, 0)
        if special == 'string' and ship < 0:
            lines, done = dict(reversed(lines.items())), n - 1   # everything is picked but the one that is missing
        open_orders.append({'customer': c, 'ship_by': ship, 'ordered': min(ship, 0) - 1 - (c % 3), 'status': status, 'picker': who, 'lines': lines, 'done': done})
        for k, (i, q) in enumerate(lines.items()):
            if k < done:
                out_by_day[0][i] += q
            else:
                reserved[i] += q

    # ---- small things: something breaks, a count finds a difference
    small = []                                                  # (day, kind, article, pieces out of the stock)
    for k in range(18):
        d, i = R.randint(start + 5, -9), R.choice([ITEM[x] for x in ('terra14', 'terra20', 'terra30', 'glazed24', 'saucer', 'lantern_s', 'candle', 'string', 'gloves_m', 'nozzle')])
        small.append((d, 'damage' if ITEMS[i][3].startswith(('pot', 'light')) and k % 3 else 'count', i, R.randint(1, 4)))
    for d, _k, i, q in small:
        out_by_day[d][i] += q
    for o in past:
        for i, q in o['lines'].items():
            out_by_day[o['day']][i] += q
    came, opening = _arrivals(out_by_day, start, reserved)

    # ---- deliveries
    names = [x[1] for x in ITEMS]
    arrived = defaultdict(dict)                                 # (supplier, day) -> {article: pieces}
    for i, by_day in enumerate(came):
        for d, q in by_day.items():
            arrived[ITEMS[i][4], d][i] = q
    deliveries = []
    for (s, d), lines in arrived.items():
        late = R.random() < .1
        deliveries.append({'supplier': s, 'ordered': d - SUPPLIERS[s][1] - R.randint(0, 2) - 2 * late, 'expected': d - 2 * late, 'arrived': d, 'status': 'arrived', 'lines': lines})
    for s, d, status, keys in DUE:
        deliveries.append({'supplier': s, 'ordered': None if status == 'request' else min(d, 0) - SUPPLIERS[s][1] + max(0, min(d, SUPPLIERS[s][1] - 1)), 'expected': d, 'status': status, 'lines': {ITEM[k]: boxes(1.8 * MINIMUM[ITEM[k]], ITEM[k]) for k in keys}})
    deliveries.sort(key=lambda x: (x['ordered'] is None, x['ordered'] or 0, x['expected'], x['supplier']))
    orders = sorted([{**o, 'status': 'shipped', 'picker': R.choice(PICKERS)} for o in past] + open_orders, key=lambda o: (o['ordered'], o['ship_by'], o['customer']))

    # ---- every line, day by day, with the place it leaves and the place it goes to
    place_rows, where = _places()
    held = [0] * len(place_rows)
    size = {i: boxes(max(1.4 * MINIMUM[i], max((out_by_day[d].get(i, 0) for d in out_by_day), default=0)), i) for i in where}
    for i, (pick, second) in where.items():
        held[pick] = opening[i] if second is None else min(opening[i], size[i])
        if second is not None:
            held[second] = opening[i] - held[pick]
    begin, peak = held[:], held[:]
    todo = defaultdict(list)
    for n, x in enumerate(deliveries):
        for i, q in x['lines'].items():
            todo[x['arrived'] if x['status'] == 'arrived' else 99].append((0, 'delivery', i, q, n, None))
    for n, o in enumerate(orders):
        for k, (i, q) in enumerate(o['lines'].items()):
            done = o['status'] == 'shipped' or k < o['done']
            todo[(o['day'] if o['status'] == 'shipped' else 0) if done else 98].append((1, 'issue', i, q, None, n))
    for d, kind, i, q in small:
        todo[d].append((2, kind, i, q, None, None))
    moves, stock_at, count = [], {}, defaultdict(int)

    def line(d, kind, i, q, done=True, into=None, out=None, delivery=None, order=None, who=None):
        if order is not None:
            head = same(f'SO-{2001 + order}')
        elif delivery is not None:
            head = same(f'PO-{501 + delivery}')
        else:
            count[kind] += 1
            head = {x: f'{WORDS[kind][x]} {count[kind]}' for x in LANGS}
        row = {'name': join(head, ' · ', names[i]), 'kind': kind, 'item': [i], 'quantity': q, 'status': 'done' if done else 'open', 'day': day(d)}
        for key, v in (('into', into), ('out_of', out), ('delivery', delivery), ('order', order), ('person', who)):
            if v is not None:
                row[key] = [v]
        moves.append(row)
        if done:
            if into is not None:
                held[into] += q
                peak[into] = max(peak[into], held[into])
            if out is not None:
                held[out] -= q

    ends = {(dt.date(first.year + (first.month + k) // 12, (first.month + k) % 12 + 1, 1) - today).days - 1: k for k in range(12)}
    for d in list(range(start, 1)) + [98, 99]:
        for _rank, kind, i, q, delivery, order in sorted(todo.get(d, []), key=lambda x: x[0]):
            pick, second = where[i]
            if kind == 'delivery':
                x = deliveries[delivery]
                line(d if d < 50 else x['expected'], kind, i, q, d < 50, into=pick if second is None else second, delivery=delivery, who=PICKERS[(delivery + i) % 3] if d < 50 else None)
                continue
            if d < 50 and held[pick] < q:                         # the shelf is refilled from the second place first
                n = min(held[second], max(q, size[i]) - held[pick])
                line(d, 'move', i, n, into=pick, out=second, who=PICKERS[i % 3])
            o = orders[order] if order is not None else None
            who = PICKERS[i % 3] if o is None else o['picker']
            line(d if d < 50 else o['ship_by'], kind, i, q, d < 50, out=pick, order=order, who=who)
        if d in ends:
            stock_at[ends[d]] = sum(held[p] * BUY[i] for i, two in where.items() for p in two if p is not None)
    for i in sorted(where, key=lambda i: held[where[i][0]] / size[i]):    # two shelves to refill today, still open
        if where[i][1] is not None and held[where[i][1]] >= BOX[i] and count['open'] < 2:
            count['open'] += 1
            line(0, 'move', i, min(held[where[i][1]], boxes(.5 * size[i], i)), False, into=where[i][0], out=where[i][1], who=(0, 4)[count['open'] - 1])

    # ---- the rows
    people = [{'name': n, 'role': role, 'photo': [f'team-{k + 1}.jpg'], 'phone': phone(860 + k), 'email': '@me.email' if k == 0 else f'person{k + 1}@larkfen.example'} for k, (n, role) in enumerate(TEAM)]
    customers = []
    for k, (n, kind, _size) in enumerate(CUSTOMERS):
        customers.append({'name': same(n), 'kind': kind, 'contact': person(NAMES_FROM + k), 'phone': phone(870 + k), 'email': f"{n.split()[0 if n.split()[0] != 'Hotel' else 1].lower()}@customer.example",
                          'address': {x: STREETS[x].split('|')[k % 8] + (f' {"ABC"[k // 8]}' if k > 7 else '') for x in LANGS}})
    suppliers = [{'name': same(n), 'days': days, 'contact': person(NAMES_FROM + len(CUSTOMERS) + k), 'phone': phone(895 + k), 'email': f'{n.split()[0].lower()}@supplier.example'} for k, (n, days) in enumerate(SUPPLIERS)]
    items = [{'name': x[1], 'photo': [f'{x[3]}.jpg'], 'code': ean(n), 'group': x[2], 'supplier': [x[4]], 'buy': x[5], 'price': x[6], 'minimum': MINIMUM[n], 'lot': boxes(1.8 * MINIMUM[n], n), 'box': x[8]} for n, x in enumerate(ITEMS)]
    places = []
    for k, (name, area, i) in enumerate(place_rows):
        row = {'name': same(name), 'tag': name, 'photo': [f'place-{dict(S="small", Y="yard").get(area, "hall")}.jpg'], 'area': AREAS[area], 'opening': begin[k], 'fits': 0 if i is None else boxes(1.05 * max(peak[k], 1), i)}
        if i is None:
            row['fits'] = 200
        else:
            row.update(item=[i], counted_on=day(-(k * 7 % 80) - 3 if k % 11 != 5 else -97 - k))
        places.append(row)
    out_orders = []
    for n, o in enumerate(orders):
        row = {'name': same(f'SO-{2001 + n}'), 'customer': [o['customer']], 'status': o['status'], 'ordered_on': day(o['ordered']), 'ship_by': day(o['ship_by']), 'way': ('van', 'van', 'carrier', 'collect')[(n + o['customer']) % 4]}
        if o['picker'] is not None:
            row['picker'] = [o['picker']]
        if o['status'] == 'shipped':
            row['shipped_on'] = day(o['day'])
        if row['way'] == 'van' and (o['status'] == 'shipped' or o['ship_by'] < 2):
            row['driver'] = [DRIVERS[n % 2]]
        if n % 4 == 1:
            row['note'] = ORDER_NOTES[n // 4 % 3]
        out_orders.append(row)
    out_deliveries, broken = [], max((n for n, x in enumerate(deliveries) if x['status'] == 'arrived' and x['supplier'] == CLAY), key=lambda n: deliveries[n]['arrived'])
    for n, x in enumerate(deliveries):
        row = {'name': same(f'PO-{501 + n}'), 'supplier': [x['supplier']], 'status': x['status'], 'expected': day(x['expected'])}
        if x['ordered'] is not None:
            row['ordered_on'] = day(x['ordered'])
        if x['status'] == 'arrived':
            row['arrived_on'] = day(x['arrived'])
        if n == broken:
            row.update(photo=['delivery-broken.jpg'], note=BROKEN)
        elif x['status'] == 'arrived' and x['arrived'] >= -20:
            row['photo'] = ['delivery-pallet.jpg']
        elif x['status'] == 'ordered' and x['expected'] < 0:
            row['note'] = LATE_NOTE
        out_deliveries.append(row)
    months = []
    for k in range(12):
        y, m = first.year + (first.month - 1 + k) // 12, (first.month - 1 + k) % 12
        mine = [o for o in past if (lambda x: (x.year, x.month - 1) == (y, m))(today + dt.timedelta(days=o['day']))]
        months.append({'name': {x: f'{MONTHS[x][m]} {y}' for x in LANGS}, 'month': day((dt.date(y, m + 1, 1) - today).days), 'orders': len(mine), 'on_time': sum(o['day'] <= o['ship_by'] for o in mine),
                       'revenue': round(sum(q * ITEMS[i][6] for o in mine for i, q in o['lines'].items())), 'cost': round(sum(q * BUY[i] for o in mine for i, q in o['lines'].items())), 'stock_value': round(stock_at[k])})
    return {'people': people, 'customers': customers, 'suppliers': suppliers, 'items': items, 'places': places, 'orders': out_orders, 'deliveries': out_deliveries, 'moves': moves, 'months': months}
