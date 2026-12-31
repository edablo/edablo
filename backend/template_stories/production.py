# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/production.py -- T2626: Marrowdale Furniture, a made-up workshop of
# fourteen people that builds chairs, stools, benches and tables of oak and steel.
#
# Twelve months, 120 orders. Fourteen are open today: two are late, one stands still because its
# fabric arrives tomorrow, one is a rush order of 24 chairs for a cafe that opens next week. One
# machine is in service, one person is on holiday.
#
# The workshop is open seven days a week and everybody works five of them, so a week plan is full
# on a Sunday too. The story's "now" is eleven o'clock.
#
# Rules, checked by scripts/test_story_production.py for 400 days in a row: nobody and no machine
# does two jobs at once; nobody works on a day off; no job on a machine in service; a job starts
# after the one it waits for; a part is not used before it has arrived; an order's status, its jobs
# and its parts say the same thing.
#
# About a person the story holds a name, a phone number, skills and working days. PURE.

import random
from collections import defaultdict

from .clinic import T, join, person, phone, same

NAMES_FROM = 520
NOW = 11 * 60
OPENS, CLOSES = 7 * 60, 15 * 60 + 30
DAY_MIN = 1440
OPS = ('cut', 'turn', 'weld', 'glue', 'sand', 'paint', 'upholster', 'assemble', 'check', 'pack')
OP = {
    'cut': T('Cut', 'Cięcie', 'Zuschnitt', 'Corte', 'Taglio'), 'turn': T('Turn', 'Toczenie', 'Drehen', 'Torneado', 'Tornitura'),
    'weld': T('Weld', 'Spawanie', 'Schweißen', 'Soldadura', 'Saldatura'), 'glue': T('Glue', 'Klejenie', 'Verleimen', 'Encolado', 'Incollaggio'),
    'sand': T('Sand', 'Szlifowanie', 'Schleifen', 'Lijado', 'Levigatura'), 'paint': T('Paint', 'Lakierowanie', 'Lackieren', 'Pintura', 'Verniciatura'),
    'upholster': T('Upholster', 'Tapicerowanie', 'Polstern', 'Tapizado', 'Imbottitura'), 'assemble': T('Assemble', 'Montaż', 'Montage', 'Montaje', 'Montaggio'),
    'check': T('Check', 'Kontrola', 'Prüfen', 'Control', 'Controllo'), 'pack': T('Pack', 'Pakowanie', 'Verpacken', 'Embalaje', 'Imballaggio'),
}
# hours for one piece of the product, on top of half an hour to set up
HOURS = {'cut': .12, 'turn': .16, 'weld': .18, 'glue': .15, 'sand': .16, 'paint': .12, 'upholster': .3, 'assemble': .16, 'check': .06, 'pack': .07}

# ------------------------------------------------------------------------------ team --

# name, role, skills (the first is the main one), days off (0 = Monday), photo; the first one installs the template
TEAM = [
    (T('Martin Hale', 'Marcin Halski', 'Martin Hahl', 'Martín Halcón', 'Martino Alari'), 'manager', ('check', 'assemble'), (0, 1), 1),
    (T('Desmond Ayre', 'Damian Ajer', 'Desmond Eyer', 'Desmond Ayerra', 'Desmond Aiello'), 'planner', (), (5, 6), 5),
    (T('Ruth Calloway', 'Renata Kalowska', 'Ruth Kallweit', 'Rut Calvo', 'Ruth Callegari'), 'buyer', (), (5, 6), 6),
    (T('Leo Marsden', 'Leon Marzec', 'Leo Marsen', 'Leo Marzal', 'Leo Marsili'), 'joiner', ('cut', 'pack', 'check'), (6, 0), 3),
    (T('Ines Garrow', 'Inga Garus', 'Ines Garbe', 'Inés Garrido', 'Ines Garrone'), 'joiner', ('turn', 'sand'), (5, 6), 2),
    (T('Callum Reid', 'Kamil Reda', 'Kai Riedel', 'Carlos Redondo', 'Claudio Redi'), 'metal', ('weld', 'sand'), (5, 6), 7),
    (T('Yara Benton', 'Jagna Bentka', 'Jara Bentheim', 'Yara Benito', 'Iara Bentini'), 'painter', ('paint', 'sand'), (2, 3), 8),
    (T('Holly Tranter', 'Hanna Trzcinska', 'Heike Tranter', 'Olalla Trancho', 'Olga Trentin'), 'upholsterer', ('upholster', 'pack'), (6, 0), 4),
    (T('Joel Whitby', 'Julian Witkowski', 'Joel Wittig', 'Joel Vidal', 'Gioele Vitali'), 'joiner', ('assemble', 'glue', 'turn', 'check'), (1, 2), 9),
    (T('Tess Orchard', 'Teresa Sadowska', 'Tessa Garten', 'Teresa Huerta', 'Teresa Orti'), 'joiner', ('glue', 'assemble'), (5, 6), 10),
    (T('Dean Pollard', 'Dawid Polak', 'Dirk Pohl', 'Damián Pola', 'Dario Pollini'), 'joiner', ('cut', 'assemble', 'pack'), (3, 4), 11),
    (T('Mina Farrow', 'Mina Farys', 'Mina Farrer', 'Mina Farré', 'Mina Farina'), 'metal', ('weld', 'cut'), (0, 1), 12),
    (T('Owen Tilley', 'Oskar Tylka', 'Owe Tiller', 'Omar Tilla', 'Ottavio Tilli'), 'painter', ('sand', 'paint', 'glue'), (4, 5), 13),
    (T('Pia Lockhart', 'Pola Lokajska', 'Pia Lockner', 'Pía Locarno', 'Pia Locatelli'), 'upholsterer', ('pack', 'upholster', 'assemble'), (1, 2), 14),
]
WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
AWAY = 9                        # on holiday today
# person, first day, last day, kind, status
ABSENCES = [
    (AWAY, -3, 7, 'holiday', 'approved'), (5, -34, -25, 'holiday', 'approved'), (7, -61, -57, 'course', 'approved'), (3, -96, -85, 'holiday', 'approved'),
    (12, 16, 22, 'holiday', 'approved'), (4, 24, 26, 'course', 'approved'), (6, 38, 49, 'holiday', 'requested'), (10, 30, 34, 'holiday', 'requested')]
ABSENCE = {'holiday': T('Holiday', 'Urlop', 'Urlaub', 'Vacaciones', 'Ferie'), 'course': T('Course', 'Szkolenie', 'Fortbildung', 'Curso', 'Corso')}

# -------------------------------------------------------------------------- machines --

# key, name, operation, state, next service in days, last one days ago, place
MACHINES = [
    ('saw', T('Panel saw', 'Piła formatowa', 'Formatkreissäge', 'Sierra escuadradora', 'Sega squadratrice'), 'cut', 'works', 24, 158, 'A1'),
    ('cnc', T('CNC router', 'Frezarka CNC', 'CNC-Fräse', 'Fresadora CNC', 'Fresatrice CNC'), 'cut', 'works', 61, 121, 'A2'),
    ('lathe', T('Wood lathe', 'Tokarka do drewna', 'Drechselbank', 'Torno de madera', 'Tornio per legno'), 'turn', 'works', 9, 172, 'A3'),
    ('welding', T('Welding table', 'Stół spawalniczy', 'Schweißtisch', 'Mesa de soldadura', 'Banco di saldatura'), 'weld', 'works', 83, 99, 'B1'),
    ('booth', T('Paint booth', 'Kabina lakiernicza', 'Lackierkabine', 'Cabina de pintura', 'Cabina di verniciatura'), 'paint', 'works', 40, 141, 'B2'),
    ('press', T('Veneer press', 'Prasa', 'Furnierpresse', 'Prensa', 'Pressa'), 'glue', 'service', 0, 183, 'A4'),
]
MACHINE = {m[0]: i for i, m in enumerate(MACHINES)}
MACHINES_OF = {'cut': ('saw', 'cnc'), 'turn': ('lathe',), 'weld': ('welding',), 'paint': ('booth',), 'glue': ('press', None)}
SERVICE = {('press', d) for d in (-1, 0, 1)}

# ------------------------------------------------------------- suppliers and materials --

SUPPLIERS = [('Greyfallow Timber', 'wood', 5), ('Torvenhall Steel', 'steel', 4), ('Wickenlee Fabrics', 'fabric', 6), ('Dunmarrow Fittings', 'fittings', 3), ('Ashlorne Coatings', 'paint', 4)]
# key, name, unit, kind, free on the shelf, minimum, place, supplier, price, photo
MATERIALS = [
    ('oak', T('Oak board 27 mm', 'Deska dębowa 27 mm', 'Eichenbrett 27 mm', 'Tablero de roble 27 mm', 'Tavola di rovere 27 mm'), 'm', 'wood', 180, 120, 'R1', 0, 14.5, 'material-oak'),
    ('tube', T('Steel tube 25 mm', 'Rura stalowa 25 mm', 'Stahlrohr 25 mm', 'Tubo de acero 25 mm', 'Tubo d’acciaio 25 mm'), 'm', 'steel', 140, 80, 'R2', 1, 6.2, 'material-steel'),
    ('square', T('Square tube 40 mm', 'Profil kwadratowy 40 mm', 'Vierkantrohr 40 mm', 'Tubo cuadrado 40 mm', 'Tubo quadro 40 mm'), 'm', 'steel', 65, 40, 'R2', 1, 9.8, 'material-steel'),
    ('green', T('Wool fabric, green', 'Tkanina wełniana, zielona', 'Wollstoff, grün', 'Tela de lana, verde', 'Tessuto di lana, verde'), 'm', 'fabric', 0, 20, 'S1', 2, 38, 'material-fabric'),
    ('grey', T('Wool fabric, grey', 'Tkanina wełniana, szara', 'Wollstoff, grau', 'Tela de lana, gris', 'Tessuto di lana, grigio'), 'm', 'fabric', 31, 20, 'S1', 2, 38, 'material-fabric'),
    ('foam', T('Foam pad 50 mm', 'Pianka 50 mm', 'Schaumpolster 50 mm', 'Espuma 50 mm', 'Gommapiuma 50 mm'), 'pcs', 'fabric', 46, 30, 'S2', 2, 7.4, 'part-cushion'),
    ('dowel', T('Beech dowel 10 mm', 'Kołek bukowy 10 mm', 'Buchendübel 10 mm', 'Espiga de haya 10 mm', 'Spina di faggio 10 mm'), 'pcs', 'fittings', 1250, 500, 'S3', 3, .06, 'part-dowels'),
    ('screw', T('Screw 6 x 40 mm', 'Śruba 6 x 40 mm', 'Schraube 6 x 40 mm', 'Tornillo 6 x 40 mm', 'Vite 6 x 40 mm'), 'pcs', 'fittings', 40, 400, 'S3', 3, .11, 'part-screws'),
    ('glide', T('Felt glide', 'Podkładka filcowa', 'Filzgleiter', 'Fieltro protector', 'Feltrino'), 'pcs', 'fittings', 24, 200, 'S3', 3, .18, 'part-glides'),
    ('oil', T('Hard wax oil', 'Olej z woskiem twardym', 'Hartwachsöl', 'Aceite de cera dura', 'Olio di cera dura'), 'l', 'paint', 34, 15, 'B2', 4, 27, None),
    ('powder', T('Paint, black matt', 'Farba, czarny mat', 'Lack, schwarz matt', 'Pintura, negro mate', 'Vernice, nero opaco'), 'l', 'paint', 26, 12, 'B2', 4, 21, None),
    ('wood_glue', T('Wood glue', 'Klej do drewna', 'Holzleim', 'Cola para madera', 'Colla per legno'), 'l', 'paint', 18, 10, 'S4', 4, 9.5, None),
    ('box', T('Cardboard box, chair', 'Karton na krzesło', 'Karton für Stuhl', 'Caja de cartón, silla', 'Scatola per sedia'), 'pcs', 'fittings', 140, 60, 'S5', 3, 3.1, 'work-pack'),
]
MATERIAL = {m[0]: i for i, m in enumerate(MATERIALS)}

# ---------------------------------------------------------------- products and parts --

# word, photo, operations, material, amount of it for one piece
PARTS = {
    'leg': (T('Leg, turned', 'Noga toczona', 'Bein, gedreht', 'Pata torneada', 'Gamba tornita'), 'part-leg', ('cut', 'turn', 'sand'), 'oak', .5),
    'leg_straight': (T('Leg, straight', 'Noga prosta', 'Bein, gerade', 'Pata recta', 'Gamba dritta'), 'material-oak', ('cut', 'sand'), 'oak', .9),
    'rail': (T('Rail', 'Łączyna', 'Zarge', 'Travesaño', 'Traversa'), 'material-oak', ('cut', 'sand'), 'oak', .5),
    'armrest': (T('Armrest', 'Podłokietnik', 'Armlehne', 'Reposabrazos', 'Bracciolo'), 'material-oak', ('cut', 'sand'), 'oak', .6),
    'spindle': (T('Spindle', 'Szczebel', 'Sprosse', 'Barrote', 'Stecca'), 'part-dowels', ('cut', 'turn'), 'oak', .4),
    'hoop': (T('Curved back rail', 'Gięta listwa oparcia', 'Gebogene Lehne', 'Respaldo curvo', 'Schienale curvo'), 'part-backrest', ('cut', 'sand'), 'oak', .9),
    'seat': (T('Seat board', 'Siedzisko', 'Sitzfläche', 'Asiento', 'Seduta'), 'part-seat', ('cut', 'sand', 'paint'), 'oak', 1),
    'back_board': (T('Back board', 'Deska oparcia', 'Rückenbrett', 'Tabla del respaldo', 'Tavola dello schienale'), 'material-oak', ('cut', 'sand', 'paint'), 'oak', .5),
    'top': (T('Table top', 'Blat', 'Tischplatte', 'Tablero de la mesa', 'Piano del tavolo'), 'material-oak', ('cut', 'glue', 'sand', 'paint'), 'oak', 5),
    'bench_top': (T('Bench board', 'Deska ławki', 'Bankbrett', 'Tabla del banco', 'Asse della panca'), 'material-oak', ('cut', 'glue', 'sand', 'paint'), 'oak', 4),
    'tube_leg': (T('Tube leg', 'Noga z rury', 'Rohrbein', 'Pata de tubo', 'Gamba in tubo'), 'material-steel', ('cut',), 'tube', .8),
    'tube_bar': (T('Cross bar', 'Poprzeczka', 'Querstrebe', 'Barra transversal', 'Barra trasversale'), 'material-steel', ('cut',), 'tube', .4),
    'ring': (T('Foot ring', 'Obręcz na stopy', 'Fußring', 'Aro reposapiés', 'Anello poggiapiedi'), 'material-steel', ('cut',), 'tube', 1.1),
    'column': (T('Column', 'Kolumna', 'Säule', 'Columna', 'Colonna'), 'material-steel', ('cut',), 'square', .7),
    'foot': (T('Foot', 'Stopa', 'Fuß', 'Pie', 'Piede'), 'material-steel', ('cut',), 'square', .6),
    'cover': (T('Fabric cover', 'Pokrowiec z tkaniny', 'Stoffbezug', 'Funda de tela', 'Rivestimento in tessuto'), 'material-fabric', (), 'green', .8),
    'cover_grey': (T('Fabric cover', 'Pokrowiec z tkaniny', 'Stoffbezug', 'Funda de tela', 'Rivestimento in tessuto'), 'material-fabric', (), 'grey', 1.1),
    'foam': (T('Foam pad', 'Pianka', 'Schaumpolster', 'Espuma', 'Gommapiuma'), 'part-cushion', (), 'foam', 1),
    'dowel': (T('Beech dowel', 'Kołek bukowy', 'Buchendübel', 'Espiga de haya', 'Spina di faggio'), 'part-dowels', (), 'dowel', 1),
    'screw': (T('Screw', 'Śruba', 'Schraube', 'Tornillo', 'Vite'), 'part-screws', (), 'screw', 1),
    'glide': (T('Felt glide', 'Podkładka filcowa', 'Filzgleiter', 'Fieltro protector', 'Feltrino'), 'part-glides', (), 'glide', 1),
}
GROUPS = {
    'frame': (T('Frame', 'Rama', 'Gestell', 'Estructura', 'Telaio'), 'part-frame-wood', ('glue', 'sand', 'paint')),
    'steel': (T('Steel frame', 'Rama stalowa', 'Stahlgestell', 'Estructura de acero', 'Telaio in acciaio'), 'part-frame-steel', ('weld', 'sand', 'paint')),
    'trestle': (T('Trestle', 'Kozioł', 'Bock', 'Caballete', 'Cavalletto'), 'part-frame-steel', ('weld', 'sand', 'paint')),
    'base': (T('Steel base', 'Podstawa stalowa', 'Stahlfuß', 'Base de acero', 'Base in acciaio'), 'part-frame-steel', ('weld', 'sand', 'paint')),
    'back': (T('Backrest', 'Oparcie', 'Rückenlehne', 'Respaldo', 'Schienale'), 'part-backrest', ('glue', 'sand', 'paint')),
    'cushion': (T('Seat cushion', 'Poduszka siedziska', 'Sitzpolster', 'Cojín del asiento', 'Cuscino della seduta'), 'part-cushion', ('upholster',)),
    'back_cushion': (T('Back cushion', 'Poduszka oparcia', 'Rückenpolster', 'Cojín del respaldo', 'Cuscino dello schienale'), 'part-cushion', ('upholster',)),
}
FINAL = ('assemble', 'check', 'pack')
CUSHION = (('cover', 1), ('foam', 1))
CUSHION_GREY = (('cover_grey', 1), ('foam', 1))
# code, name, photo, price, words, structure: (part, pieces) or (group, pieces, its parts)
PRODUCTS = [
    ('CC-01', T('Cafe chair', 'Krzesło kawiarniane', 'Caféstuhl', 'Silla de café', 'Sedia da bar'), 'chair-cafe', 185,
     T('Turned oak chair with a curved back. It stacks four high.', 'Toczone krzesło dębowe z giętym oparciem. Można ustawić cztery na sobie.', 'Gedrehter Eichenstuhl mit gebogener Lehne. Vier Stück lassen sich stapeln.',
       'Silla de roble torneado con respaldo curvo. Se apilan cuatro.', 'Sedia in rovere tornito con schienale curvo. Se ne impilano quattro.'),
     (('frame', 1, (('leg', 4), ('rail', 3))), ('back', 1, (('hoop', 1), ('spindle', 6))), ('seat', 1), ('dowel', 8), ('glide', 4))),
    ('SC-02', T('Steel chair', 'Krzesło stalowe', 'Stahlstuhl', 'Silla de acero', 'Sedia in acciaio'), 'chair-steel', 148,
     T('Black steel frame with an oak seat. For canteens and terraces.', 'Czarna rama stalowa z dębowym siedziskiem. Do stołówek i na tarasy.', 'Schwarzes Stahlgestell mit Eichensitz. Für Kantinen und Terrassen.',
       'Estructura de acero negro con asiento de roble. Para comedores y terrazas.', 'Telaio in acciaio nero con seduta in rovere. Per mense e terrazze.'),
     (('steel', 1, (('tube_leg', 4), ('tube_bar', 4))), ('seat', 1), ('back_board', 1), ('screw', 8), ('glide', 4))),
    ('UC-03', T('Upholstered chair', 'Krzesło tapicerowane', 'Polsterstuhl', 'Silla tapizada', 'Sedia imbottita'), 'chair-upholstered', 320,
     T('Oak chair with armrests, seat and back in green wool.', 'Dębowe krzesło z podłokietnikami, siedzisko i oparcie z zielonej wełny.', 'Eichenstuhl mit Armlehnen, Sitz und Rücken in grüner Wolle.',
       'Silla de roble con reposabrazos, asiento y respaldo de lana verde.', 'Sedia in rovere con braccioli, seduta e schienale in lana verde.'),
     (('frame', 1, (('leg', 4), ('rail', 4), ('armrest', 2))), ('cushion', 1, CUSHION), ('back_cushion', 1, CUSHION), ('dowel', 12), ('glide', 4))),
    ('LA-04', T('Lounge armchair', 'Fotel wypoczynkowy', 'Loungesessel', 'Butaca', 'Poltrona lounge'), 'armchair-lounge', 540,
     T('Low armchair with two loose cushions in grey wool.', 'Niski fotel z dwiema luźnymi poduszkami z szarej wełny.', 'Niedriger Sessel mit zwei losen Kissen in grauer Wolle.',
       'Butaca baja con dos cojines sueltos de lana gris.', 'Poltrona bassa con due cuscini in lana grigia.'),
     (('frame', 1, (('leg_straight', 4), ('rail', 3), ('armrest', 2))), ('cushion', 1, CUSHION_GREY), ('back_cushion', 1, CUSHION_GREY), ('dowel', 10), ('glide', 4))),
    ('BS-05', T('Bar stool', 'Hoker', 'Barhocker', 'Taburete de bar', 'Sgabello da bar'), 'stool-bar', 132,
     T('Seat height 75 cm, with a foot ring.', 'Wysokość siedziska 75 cm, z obręczą na stopy.', 'Sitzhöhe 75 cm, mit Fußring.', 'Altura del asiento 75 cm, con aro reposapiés.', 'Altezza della seduta 75 cm, con anello poggiapiedi.'),
     (('steel', 1, (('tube_leg', 4), ('ring', 1))), ('seat', 1), ('screw', 4), ('glide', 4))),
    ('LS-06', T('Low stool', 'Niski stołek', 'Niedriger Hocker', 'Taburete bajo', 'Sgabello basso'), 'stool-low', 78,
     T('Three turned legs and a round oak seat.', 'Trzy toczone nogi i okrągłe dębowe siedzisko.', 'Drei gedrehte Beine und eine runde Sitzfläche aus Eiche.', 'Tres patas torneadas y asiento redondo de roble.', 'Tre gambe tornite e seduta rotonda in rovere.'),
     (('leg', 3), ('seat', 1), ('dowel', 3), ('glide', 3))),
    ('BH-07', T('Hall bench', 'Ławka do holu', 'Bank für die Halle', 'Banco de vestíbulo', 'Panca da ingresso'), 'bench-hall', 410,
     T('Two metres long, one oak board on two steel trestles.', 'Dwa metry długości, dębowa deska na dwóch stalowych kozłach.', 'Zwei Meter lang, ein Eichenbrett auf zwei Stahlböcken.',
         'Dos metros de largo, una tabla de roble sobre dos caballetes de acero.', 'Lunga due metri, un’asse di rovere su due cavalletti in acciaio.'),
     (('trestle', 2, (('tube_leg', 2), ('tube_bar', 1))), ('bench_top', 1), ('screw', 8), ('glide', 4))),
    ('RT-08', T('Round table', 'Stół okrągły', 'Runder Tisch', 'Mesa redonda', 'Tavolo rotondo'), 'table-round', 365,
     T('For two or three people, top 80 cm wide.', 'Dla dwóch lub trzech osób, blat 80 cm.', 'Für zwei oder drei Personen, Platte 80 cm.', 'Para dos o tres personas, tablero de 80 cm.', 'Per due o tre persone, piano da 80 cm.'),
     (('base', 1, (('column', 1), ('foot', 4))), ('top', 1), ('screw', 4), ('glide', 4))),
    ('LT-09', T('Long table', 'Stół długi', 'Langer Tisch', 'Mesa larga', 'Tavolo lungo'), 'table-long', 1180,
     T('For eight people, 220 by 90 cm, solid oak.', 'Dla ośmiu osób, 220 na 90 cm, lity dąb.', 'Für acht Personen, 220 mal 90 cm, massive Eiche.', 'Para ocho personas, 220 por 90 cm, roble macizo.', 'Per otto persone, 220 per 90 cm, rovere massello.'),
     (('frame', 1, (('leg_straight', 4), ('rail', 4))), ('top', 1), ('dowel', 16), ('glide', 4))),
]
PRODUCT = {p[0]: i for i, p in enumerate(PRODUCTS)}

# ------------------------------------------------------------------ customers and orders --

CUSTOMERS = [
    ('Copperwren Cafe', 'cafe', '8 Station Parade'), ('Hotel Marenholt', 'hotel', '2 Harbour Steps'), ('Pellandry Books', 'shop', '31 Mill Street'), ('Thistlebeck Tearoom', 'cafe', '5 Church Lane'),
    ('Ambrelow Bakery', 'cafe', '17 Market Square'), ('Fennimoor Lodge', 'hotel', '1 Forest Road'), ('Saltwhistle Canteen', 'restaurant', '40 Quay Road'), ('Orrinbrook Offices', 'office', '12 Canal Street'),
    ('Lindlemere Museum Shop', 'shop', '3 Castle Hill'), ('Tarrowby Kitchen', 'restaurant', '26 Bridge Street'), ('Vesperlow Bar', 'restaurant', '9 Theatre Row'), ('Quillhaven Library', 'office', '14 College Walk')]
FIRST = 1041                    # number of the oldest order
DELIVERED = 106
# product, pieces, customer, priority, status, operation it stands at, is that running now, due in days, ordered days ago, earliest start of the next job
OPEN = [
    ('CC-01', 24, 0, 'rush', 'production', 'sand', True, 6, 5, None),
    ('SC-02', 16, 6, 'high', 'production', 'paint', True, -2, 24, None),
    ('BS-05', 12, 10, 'high', 'check', 'check', True, -1, 22, None),
    ('UC-03', 10, 1, 'normal', 'production', 'upholster', False, 9, 17, DAY_MIN + NOW),
    ('LT-09', 3, 7, 'normal', 'production', 'glue', True, 11, 13, None),
    ('LS-06', 20, 3, 'normal', 'production', 'turn', True, 10, 10, None),
    ('BH-07', 4, 8, 'normal', 'production', 'weld', True, 12, 9, None),
    ('RT-08', 8, 9, 'normal', 'production', 'cut', True, 13, 8, None),
    ('CC-01', 12, 4, 'normal', 'production', 'assemble', False, 7, 16, NOW + 60),
    ('LA-04', 6, 5, 'normal', 'planned', 'cut', False, 16, 6, 2 * DAY_MIN),
    ('SC-02', 20, 6, 'normal', 'planned', 'cut', False, 19, 4, 3 * DAY_MIN),
    ('RT-08', 4, 2, 'normal', 'new', None, False, 24, 1, None),
    ('BS-05', 30, 10, 'normal', 'new', None, False, 28, 0, None),
    ('LS-06', 8, 11, 'normal', 'ready', 'done', False, 2, 15, None)]
RUSH, LATE, STOPPED, LOUNGE, STEEL_NEXT = 0, (1, 2), 3, 9, 10
STOCK_JOB = {           # what somebody without an order makes for the shelf
    'cut': T('Stock: cut rails', 'Na zapas: cięcie łączyn', 'Vorrat: Zargen zuschneiden', 'Reserva: cortar travesaños', 'Scorta: tagliare traverse'),
    'turn': T('Stock: turn chair legs', 'Na zapas: toczenie nóg', 'Vorrat: Stuhlbeine drehen', 'Reserva: tornear patas', 'Scorta: tornire gambe'),
    'weld': T('Stock: weld stool frames', 'Na zapas: spawanie ram hokerów', 'Vorrat: Hockergestelle schweißen', 'Reserva: soldar estructuras', 'Scorta: saldare telai'),
    'glue': T('Stock: glue table tops', 'Na zapas: klejenie blatów', 'Vorrat: Tischplatten verleimen', 'Reserva: encolar tableros', 'Scorta: incollare piani'),
    'sand': T('Stock: sand seat boards', 'Na zapas: szlifowanie siedzisk', 'Vorrat: Sitzflächen schleifen', 'Reserva: lijar asientos', 'Scorta: levigare sedute'),
    'paint': T('Stock: oil seat boards', 'Na zapas: olejowanie siedzisk', 'Vorrat: Sitzflächen ölen', 'Reserva: aceitar asientos', 'Scorta: oliare sedute'),
    'upholster': T('Stock: sew cushion covers', 'Na zapas: szycie pokrowców', 'Vorrat: Bezüge nähen', 'Reserva: coser fundas', 'Scorta: cucire fodere'),
    'assemble': T('Stock: assemble low stools', 'Na zapas: montaż stołków', 'Vorrat: Hocker montieren', 'Reserva: montar taburetes', 'Scorta: montare sgabelli'),
    'check': T('Check the measuring tools', 'Kontrola narzędzi pomiarowych', 'Messmittel prüfen', 'Revisar los útiles de medida', 'Controllare gli strumenti di misura'),
    'pack': T('Stock: fold boxes', 'Na zapas: składanie kartonów', 'Vorrat: Kartons falten', 'Reserva: montar cajas', 'Scorta: piegare scatole'),
}


def operations(code):
    """The operations a product needs, in the order of work."""
    seen = set(FINAL)
    for entry in PRODUCTS[PRODUCT[code]][5]:
        if len(entry) == 3:
            seen |= set(GROUPS[entry[0]][2]) | {o for p, _n in entry[2] for o in PARTS[p][2]}
        else:
            seen |= set(PARTS[entry[0]][2])
    return [o for o in OPS if o in seen]


class Plan:
    """Who does what when. Minutes count from midnight at the start of today."""

    def __init__(self, today):
        self.wd, self.busy, self.jobs = today.weekday(), defaultdict(list), []
        self.away = {(p, d) for p, a, b, _k, st in ABSENCES if st == 'approved' for d in range(a, b + 1)}

    def works(self, p, d):
        return (self.wd + d) % 7 not in TEAM[p][3] and (p, d) not in self.away

    def free(self, who, a, b):
        return all(b <= x or y <= a for x, y in self.busy[who])

    def slot(self, op, a, length):
        """(person, machine) free from minute a on, or None."""
        d, b = a // DAY_MIN, a + length
        if a - d * DAY_MIN < OPENS or b - d * DAY_MIN > CLOSES:
            return None
        machine = next((m for m in MACHINES_OF.get(op, (None,)) if m is None or ((m, d) not in SERVICE and self.free(m, a, b))), False)
        if machine is False:
            return None
        able = sorted((TEAM[p][2].index(op), sum(y - x for x, y in self.busy[p] if x // DAY_MIN == d), p)
                      for p in range(len(TEAM)) if op in TEAM[p][2] and self.works(p, d) and self.free(p, a, b))
        return (able[0][2], machine) if able else None

    def put(self, order, op, start, length, hit, planned, actual, name=None):
        p, machine = hit
        self.busy[p].append((start, start + length))
        if machine:
            self.busy[machine].append((start, start + length))
        job = {'order': order, 'op': op, 'person': p, 'machine': machine, 'start': start, 'planned': planned, 'actual': actual, 'name': name}
        self.jobs.append(job)
        return job

    def forward(self, order, op, ready, planned):
        """The first free time from `ready` on."""
        length, a = round(planned * 60), -(-ready // 30) * 30
        while True:
            hit = self.slot(op, a, length)
            if hit:
                return self.put(order, op, a, length, hit, planned, None)
            a += 30

    def backward(self, order, op, until, planned, actual):
        """The last free time that is over at `until`."""
        length = round(max(planned, actual) * 60)
        a = (until - length) // 30 * 30
        while True:
            hit = self.slot(op, a, length)
            if hit:
                return self.put(order, op, a, length, hit, planned, actual)
            a -= 30

    def across_now(self, order, op, planned):
        """A job that is running at this moment, or None when nobody can."""
        length = round(planned * 60)
        for a in range(NOW - 60, max(OPENS, NOW - length), -30):
            hit = self.slot(op, a, length)
            if hit:
                return self.put(order, op, a, length, hit, planned, None)
        return None


def make_plan(today, rnd):
    plan = Plan(today)

    def hours(op, pieces, big):
        return min(6, max(1, round(2 * (.5 + HOURS[op] * pieces * big)) / 2))

    def real(planned):
        return round(planned * rnd.uniform(.85, 1.22) * 4) / 4

    def size(code):                             # a table is more work than a stool
        return {'LT-09': 5, 'BH-07': 3, 'RT-08': 2, 'LA-04': 2, 'LS-06': .6}.get(code, 1)

    # what runs now takes its place first, then the way to it, then what follows
    now = {}
    for n, (code, pieces, _c, _p, _s, at, running, _due, _ago, _next) in enumerate(OPEN):
        if running:
            now[n] = plan.across_now(n, at, max(2, hours(at, pieces, size(code))))
    for n, (code, pieces, _c, _p, _s, at, _r, _due, _ago, _next) in enumerate(OPEN):
        ops = operations(code)
        before = [] if at is None else ops if at == 'done' else ops[:ops.index(at)]
        until = now[n]['start'] if now.get(n) else NOW if at != 'done' else -DAY_MIN + CLOSES
        for op in reversed(before):
            planned = hours(op, pieces, size(code))
            job = plan.backward(n, op, until, planned, real(planned))
            until = job['start']
    for n in sorted(range(len(OPEN)), key=lambda n: (OPEN[n][3] != 'rush', OPEN[n][7])):
        code, pieces, _c, _p, _s, at, _r, _due, _ago, following = OPEN[n]
        if at in (None, 'done'):
            continue
        ops = operations(code)
        ready = following if following is not None else NOW + 30
        rest = ops[ops.index(at):]
        if now.get(n):
            ready, rest = now[n]['start'] + round(now[n]['planned'] * 60), rest[1:]
        for op in rest:
            job = plan.forward(n, op, ready, hours(op, pieces, size(code)))
            ready = job['start'] + round(job['planned'] * 60)

    # the delivered orders of twelve months, from the newest back
    old = []
    for k in range(DELIVERED):
        code = rnd.choices([p[0] for p in PRODUCTS], [9, 7, 4, 3, 6, 6, 3, 4, 3])[0]
        pieces = rnd.choice({'LT-09': (1, 2, 3), 'BH-07': (2, 3, 4), 'RT-08': (4, 6, 8), 'LA-04': (2, 4, 6)}.get(code, (8, 10, 12, 16, 20)))
        until = -(DAY_MIN * (2 + k * 345 // DELIVERED)) + CLOSES
        ends = until
        for op in reversed(operations(code)):
            planned = hours(op, pieces, size(code))
            job = plan.backward(('old', k), op, until, planned, real(planned))
            ends = max(ends, job['start']) if op != 'pack' else job['start']
            until = job['start'] - rnd.choice((0, 0, 0, 6, 14)) * 60
        old.append((code, pieces, rnd.randrange(len(CUSTOMERS)), ends // DAY_MIN, until // DAY_MIN))

    # nobody stands about: whoever has nothing now, or nothing on a day of these two weeks, works for the shelf
    def shelf(p, a, length):
        op = TEAM[p][2][0]
        machine = next((m for m in MACHINES_OF.get(op, (None,)) if m is None or ((m, a // DAY_MIN) not in SERVICE and plan.free(m, a, a + length))), False)
        if machine is False:                    # the machine is taken: something by hand
            op, machine = next(((o, None) for o in TEAM[p][2] if None in MACHINES_OF.get(o, (None,))), (None, None))
        if op and plan.free(p, a, a + length):
            planned = length / 60
            plan.put(None, op, a, length, (p, machine), planned, real(planned) if a + length <= NOW else None, STOCK_JOB[op])
            return True
        return False

    for d in (0, *(x for x in range(-6, 8) if x)):
        for p in range(len(TEAM)):
            if TEAM[p][2] and plan.works(p, d):
                if d == 0 and not any(a <= NOW < b for a, b in plan.busy[p]):
                    any(shelf(p, a, 120) for a in (NOW - 60, NOW - 30, NOW - 90, NOW))
                if not any(a // DAY_MIN == d for a, _b in plan.busy[p]):
                    any(shelf(p, d * DAY_MIN + a, 180) for a in (8 * 60, 10 * 60, 12 * 60))
    return plan, old


# ------------------------------------------------------------------------- the rows --

def rows(today):
    def day(n):
        return '@today' + (f'{n:+d}' if n else '')

    def at(minute):
        d, m = divmod(minute, DAY_MIN)
        return f'{day(d)}T{m // 60:02d}:{m % 60:02d}'

    rnd = random.Random(2626)
    plan, old = make_plan(today, rnd)

    # ---- products and their parts, one table: a part names the thing it belongs to
    items, structure, item_of = [], {}, {}
    for code, name, photo, price, text, parts in PRODUCTS:
        top = item_of[code] = len(items)
        items.append({'name': join(same(code), ' ', name), 'kind': 'product', 'photo': f'{photo}.jpg', 'price': price, 'description': text, 'steps': list(FINAL), 'pieces': 1, 'source': 'made',
                      'hours': round(sum(HOURS[o] for o in operations(code)) * {'LT-09': 5, 'BH-07': 3, 'RT-08': 2, 'LA-04': 2}.get(code, 1), 1)})
        if code == 'CC-01':
            items[-1]['drawing'] = 'sample-drawing.pdf'
        tree = structure[code] = [(top, None, 1)]

        def part(key, many, parent, number, above):
            word, pic, steps, material, amount = PARTS[key]
            n = len(items)
            items.append({'name': join(same(number), ' ', word), 'kind': 'part', 'parent': [parent], 'photo': f'{pic}.jpg', 'pieces': many, 'source': 'made' if steps else 'bought',
                          'material': [MATERIAL[material]], 'amount': amount, **({'steps': list(steps)} if steps else {})})
            tree.append((n, parent, many * above))

        for i, entry in enumerate(parts, 1):
            number = f'{code}-{i}'
            if len(entry) == 2:
                part(entry[0], entry[1], top, number, 1)
                continue
            word, pic, steps = GROUPS[entry[0]]
            group = len(items)
            items.append({'name': join(same(number), ' ', word), 'kind': 'assembly', 'parent': [top], 'photo': f'{pic}.jpg', 'pieces': entry[1], 'source': 'made', 'steps': list(steps)})
            tree.append((group, top, entry[1]))
            for j, (key, many) in enumerate(entry[2], 1):
                part(key, many, group, f'{number}.{j}', entry[1])

    # ---- orders, the oldest first
    orders, order_at = [], {}
    for k in reversed(range(DELIVERED)):
        code, pieces, customer, end, begin = old[k]
        late = rnd.random() < .13
        due = end - rnd.randrange(1, 4) if late else end + rnd.randrange(1, 5)
        order_at['old', k] = len(orders)
        orders.append((code, pieces, customer, 'high' if rnd.random() < .12 else 'normal', 'delivered', due, begin - rnd.randrange(3, 12), min(end + 1, -1)))
    for n in sorted(range(len(OPEN)), key=lambda n: -OPEN[n][8]):
        code, pieces, customer, priority, status, _at, _r, due, ago, _next = OPEN[n]
        order_at[n] = len(orders)
        orders.append((code, pieces, customer, priority, status, due, -ago, None))
    number = {k: f'MF-{FIRST + i}' for k, i in order_at.items()}
    order_rows = []
    for i, (code, pieces, customer, priority, status, due, ordered, delivered) in enumerate(orders):
        name, photo = PRODUCTS[PRODUCT[code]][1:3]
        row = {'name': same(f'MF-{FIRST + i}'), 'title': join(same(f'{pieces} x'), ' ', name), 'customer': [customer], 'product': [item_of[code]], 'quantity': pieces, 'ordered_on': day(ordered),
               'due': day(due), 'priority': priority, 'status': status, 'photo': f'{photo}.jpg'}
        if delivered is not None:
            row['delivered_on'] = day(delivered)
        order_rows.append(row)

    def note(n, text):
        order_rows[order_at[n]]['note'] = text

    note(RUSH, T('The cafe opens next week. This order goes first at every machine.', 'Kawiarnia otwiera się w przyszłym tygodniu. To zlecenie ma pierwszeństwo na każdej maszynie.', 'Das Café öffnet nächste Woche. Dieser Auftrag geht an jeder Maschine vor.',
                 'La cafetería abre la próxima semana. Este pedido pasa primero en cada máquina.', 'Il bar apre la settimana prossima. Questo ordine ha la precedenza su ogni macchina.'))
    note(STOPPED, T('The green wool arrives tomorrow. The frames are ready and wait.', 'Zielona wełna przyjdzie jutro. Ramy są gotowe i czekają.', 'Der grüne Wollstoff kommt morgen. Die Gestelle sind fertig und warten.',
                    'La lana verde llega mañana. Las estructuras están listas y esperan.', 'La lana verde arriva domani. I telai sono pronti e aspettano.'))
    note(LATE[0], T('Four frames had to be painted again.', 'Cztery ramy trzeba było polakierować ponownie.', 'Vier Gestelle mussten neu lackiert werden.', 'Hubo que pintar de nuevo cuatro estructuras.', 'Quattro telai sono stati riverniciati.'))

    # ---- jobs, in the order of their start
    plan.jobs.sort(key=lambda j: (j['start'], j['person']))
    jobs, last, state, job_at = [], {}, {}, {}
    seq = defaultdict(list)
    for n, j in enumerate(plan.jobs):
        seq[j['order']].append(n)
    for n, j in enumerate(plan.jobs):
        key, op, planned = j['order'], j['op'], j['planned']
        done = j['actual'] is not None
        end = j['start'] + round((j['actual'] if done else planned) * 60)
        before = last.get(key) if key is not None else None
        status = 'done' if done else 'running' if j['start'] <= NOW else 'ready' if before is None or jobs[before]['status'] == 'done' else 'waiting'
        if key == STOPPED and op == 'upholster':
            status = 'waiting'
        row = {'name': j['name'] or join(same(number[key]), ' ', OP[op]), 'operation': op, 'person': [j['person']], 'start': at(j['start']), 'end': at(end), 'planned': planned, 'status': status}
        if j['machine']:
            row['machine'] = [MACHINE[j['machine']]]
        if done:
            row['actual'] = j['actual']
        if key is not None:
            row['order'] = [order_at[key]]
            if before is not None:
                row['after'] = [before]
            last[key], state[key, op], job_at[key, op] = n, status, n
        jobs.append(row)

    # ---- what every open order needs, down to the last screw
    needs, reserved, short = [], defaultdict(float), defaultdict(list)
    for n in range(len(OPEN)):
        code, pieces, status = OPEN[n][0], OPEN[n][1], OPEN[n][4]
        row_of = {}
        for item, parent, many in structure[code]:
            it = items[item]
            row = {'name': join(same(number[n]), ' ', it['name']), 'order': [order_at[n]], 'item': [item], 'kind': it['kind'], 'photo': it['photo'], 'pieces': pieces * many}
            if parent is not None:
                row['parent'] = [row_of[parent]]
            for op in it.get('steps', []):
                row[op] = {'done': 'done', 'running': 'doing'}.get(state.get((n, op)), 'todo')
            if it.get('material'):
                key = MATERIALS[it['material'][0]][0]
                amount = round(it['amount'] * row['pieces'], 1)
                supply = 'to_check' if status == 'new' else 'aside'
                if (n, key) == (STOPPED, 'green') or (n, key) == (LOUNGE, 'glide'):
                    supply = 'ordered'
                elif n == STEEL_NEXT and key in ('screw', 'glide'):
                    supply = 'missing'
                started = it.get('steps') and row[it['steps'][0]] != 'todo'
                used = started or (not it.get('steps') and row_first_done(items, needs, row, state, n))
                row.update(material=it['material'], amount=amount, supply='used' if supply == 'aside' and used else supply)
                if row['supply'] == 'aside':
                    reserved[key] += amount
                if supply in ('ordered', 'missing'):
                    short[n, key].append(len(needs))
            row_of[item] = len(needs)
            needs.append(row)

    # ---- materials and purchases
    materials = [{'name': name, 'kind': kind, 'unit': unit, 'counted': round(free + reserved[key], 1), 'counted_on': day(-5), 'minimum': low, 'place': same(place), 'supplier': [supplier], 'price': price, **({'photo': f'{photo}.jpg'} if photo else {})}
                 for key, name, unit, kind, free, low, place, supplier, price, photo in MATERIALS]
    purchases = []

    def buy(key, amount, ordered, expected, status, order=None):
        m = MATERIALS[MATERIAL[key]]
        row = {'name': m[1], 'material': [MATERIAL[key]], 'supplier': [m[7]], 'quantity': amount, 'price': round(amount * m[8], 2), 'status': status}
        if ordered is not None:
            row['ordered_on'] = day(ordered)
        if expected is not None:
            row['expected'] = day(expected)
        if status == 'arrived':
            row['arrived_on'] = day(expected + rnd.choice((0, 0, 0, 1, 2)))
        if order is not None:
            row.update(order=[order_at[order]], part=short[order, key])
        purchases.append(row)

    buy('green', 40, -6, 1, 'confirmed', STOPPED)
    buy('glide', 400, -1, 3, 'ordered', LOUNGE)
    buy('screw', 1000, None, None, 'request', STEEL_NEXT)
    buy('oak', 160, -2, 5, 'confirmed')
    for k in range(34):
        key = ('oak', 'tube', 'dowel', 'grey', 'screw', 'square', 'glide', 'oil', 'foam', 'powder', 'box', 'green')[k % 12]
        ago = 9 + k * 10
        amount = {'m': 80, 'l': 20}.get(MATERIALS[MATERIAL[key]][2], 600 if MATERIALS[MATERIAL[key]][8] < 1 else 60)
        buy(key, amount, -ago - rnd.randrange(4, 9), -ago, 'arrived')

    # ---- quality notes
    quality = []

    def fault(text, key, op, kind, found, status, photo=None, fix=None):
        job = jobs[job_at[key, op]]
        row = {'name': text, 'order': [order_at[key]], 'job': [job_at[key, op]], 'kind': kind, 'found_on': day(found), 'found_by': [0 if op == 'check' else job['person'][0]], 'status': status}
        if photo:
            row['photo'] = f'{photo}.jpg'
        if fix:
            row['fix'] = fix
        quality.append(row)

    scratch = T('Scratch in the paint on the front leg', 'Rysa na lakierze przedniej nogi', 'Kratzer im Lack am Vorderbein', 'Arañazo en la pintura de la pata delantera', 'Graffio sulla vernice della gamba anteriore')
    crack = T('Crack in a leg along the grain', 'Pęknięcie nogi wzdłuż słojów', 'Riss im Bein entlang der Maserung', 'Grieta en una pata a lo largo de la veta', 'Crepa in una gamba lungo la venatura')
    loose = T('Joint is loose', 'Luźne połączenie', 'Verbindung ist lose', 'La unión está floja', 'Il giunto è allentato')
    seam = T('Seam is not straight', 'Nierówny szew', 'Naht ist nicht gerade', 'La costura no está recta', 'La cucitura non è dritta')
    size = T('Seat is 3 mm too wide', 'Siedzisko o 3 mm za szerokie', 'Sitzfläche ist 3 mm zu breit', 'El asiento es 3 mm demasiado ancho', 'La seduta è troppo larga di 3 mm')
    again = T('Sanded and painted again.', 'Oszlifowano i polakierowano ponownie.', 'Neu geschliffen und lackiert.', 'Lijado y pintado de nuevo.', 'Levigato e riverniciato.')
    new = T('Part made again.', 'Część wykonano od nowa.', 'Teil neu angefertigt.', 'Pieza hecha de nuevo.', 'Pezzo rifatto.')
    fault(scratch, LATE[0], 'sand', 'paint', min(-1, int(plan.jobs[job_at[LATE[0], 'sand']]['start'] // DAY_MIN) + 1), 'rework', 'fault-paint')
    fault(crack, RUSH, 'turn', 'wood', int(plan.jobs[job_at[RUSH, 'turn']]['start'] // DAY_MIN), 'open', 'fault-crack')
    for i, k in enumerate(range(3, DELIVERED, 9)):
        ops = operations(old[k][0])
        text, kind, photo, fix = [(scratch, 'paint', 'fault-paint', again), (crack, 'wood', 'fault-crack', new), (loose, 'assembly', 'part-frame-wood', new), (size, 'size', 'part-seat', new)][i % 4] if 'upholster' not in ops else (seam, 'fabric', 'part-cushion', new)
        fault(text, ('old', k), 'check', kind, int(plan.jobs[job_at[('old', k), 'check']]['start'] // DAY_MIN), 'solved', photo, fix)

    # ---- hours from the clock, each with the person who worked: of whoever looks the job that
    # is running and the last three that are done, of the others their last job that is done
    # (the whole time of these jobs comes from the clock)
    clocked, last = [], []
    for who in range(len(TEAM)):
        own = [n for n, j in enumerate(jobs) if j['person'] == [who]]
        done = sorted((n for n in own if jobs[n]['status'] == 'done'), key=lambda n: plan.jobs[n]['start'])[-1 if who else -3:]
        last += done
        clocked += [(n, plan.jobs[n]['start'], round(plan.jobs[n]['start'] + jobs[n]['actual'] * 60)) for n in done]
        if not who:
            clocked += [(n, plan.jobs[n]['start'], NOW) for n in own if jobs[n]['status'] == 'running' and plan.jobs[n]['start'] < NOW]
    times = [{'name': jobs[n]['name'], 'job': [n], 'person': jobs[n]['person'], 'start': at(a), 'end': at(b), 'hours': round((b - a) / 60, 2)} for n, a, b in clocked]
    for n in last:
        jobs[n]['actual'] = 0

    return {
        'people': [{'name': name, 'role': role, 'skills': list(skills), 'days': [w for i, w in enumerate(WEEKDAYS) if i not in off], 'phone': phone(700 + n), 'email': f'team{n + 1}@marrowdale.example' if n else '@me.email',
                    **({'photo': f'team-{photo}.jpg'} if photo else {})} for n, (name, role, skills, off, photo) in enumerate(TEAM)],
        'absences': [{'name': join(TEAM[p][0], ' - ', ABSENCE[kind]), 'person': [p], 'from': day(a), 'to': day(b), 'kind': kind, 'status': status} for p, a, b, kind, status in ABSENCES],
        'customers': [{'name': same(name), 'kind': kind, 'address': same(address), 'contact': person(NAMES_FROM + n), 'phone': phone(720 + n), 'email': f'customer{n + 1}@mail.example'} for n, (name, kind, address) in enumerate(CUSTOMERS)],
        'items': items, 'orders': order_rows, 'jobs': jobs, 'needs': needs,
        'machines': [{'name': name, 'operation': op, 'state': st, 'next_service': day(following), 'last_service': day(-ago), 'place': same(place), 'photo': f'machine-{key}.jpg'} for key, name, op, st, following, ago, place in MACHINES],
        'suppliers': [{'name': same(name), 'kind': kind, 'days': days, 'contact': person(NAMES_FROM + 40 + n), 'phone': phone(740 + n), 'email': f'supplier{n + 1}@trade.example'} for n, (name, kind, days) in enumerate(SUPPLIERS)],
        'materials': materials, 'purchases': purchases, 'quality': quality, 'times': times,
        'files': [{'name': T('New bar stool, parts list', 'Nowy hoker, lista części', 'Neuer Barhocker, Stückliste', 'Nuevo taburete de bar, lista de piezas', 'Nuovo sgabello da bar, distinta'),
                   'kind': 'parts', 'file': {x: f'new-bar-stool-parts{"" if x == "en" else "-" + x}.csv' for x in ('en', 'pl', 'de', 'es', 'it')},
                   'note': T('One product with two assemblies and seven parts.', 'Jeden produkt z dwoma zespołami i siedmioma częściami.', 'Ein Produkt mit zwei Baugruppen und sieben Teilen.', 'Un producto con dos conjuntos y siete piezas.', 'Un prodotto con due gruppi e sette parti.')},
                  {'name': T('Cafe chair, front and side', 'Krzesło kawiarniane, przód i bok', 'Caféstuhl, Vorder- und Seitenansicht', 'Silla de café, frente y lateral', 'Sedia da bar, fronte e lato'), 'kind': 'drawing', 'file': 'sample-drawing.pdf',
                   'note': T('All sizes in millimetres.', 'Wszystkie wymiary w milimetrach.', 'Alle Maße in Millimetern.', 'Todas las medidas en milímetros.', 'Tutte le misure in millimetri.')},
                  {'name': T('How we pack a chair', 'Jak pakujemy krzesło', 'So verpacken wir einen Stuhl', 'Cómo embalamos una silla', 'Come imballiamo una sedia'), 'kind': 'rule', 'file': 'work-pack.jpg',
                   'note': T('One chair to a box, felt glides on, corners covered.', 'Jedno krzesło w kartonie, z podkładkami, rogi osłonięte.',
                       'Ein Stuhl je Karton, mit Filzgleitern, Ecken geschützt.', 'Una silla por caja, con fieltros y esquinas protegidas.', 'Una sedia per scatola, con feltrini e angoli protetti.')}],
    }


def row_first_done(items, needs, row, state, n):
    """A bought part is used once the thing it belongs to has been started."""
    above = needs[row['parent'][0]]
    first = items[above['item'][0]]['steps'][0]
    return state.get((n, first)) in ('done', 'running')
