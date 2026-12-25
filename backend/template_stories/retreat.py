# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/retreat.py -- T2606: Larkmoss Retreats, a made-up organiser of
# yoga and meditation retreats: eight retreats in twelve months in six places.
#
# Three are over, one runs today (its second day), one is nearly full, a weekend at the
# same time in another place is full with a waiting list, one has just opened, one is
# only planned. Small stories: one late payment, one flight that lands tonight, one
# teacher who changed to the other retreat, one double room with a free bed.
#
# Rules, checked by scripts/test_story_retreat.py for 400 days in a row: a place holds one
# retreat at a time and has beds for it; nobody of the team is in two retreats or two
# sessions at once; a session is led by somebody who is at that retreat; no bed is given
# twice; money is only received for confirmed people; the driver has time between pick-ups.
#
# No health question and no health note: the diet is a choice. PURE.

import random
from collections import defaultdict

from .clinic import DAY, T, join, person, phone, same

NAMES_FROM = 640                # the clinic uses the made-up names before this one
YESTERDAY = -1

# ---------------------------------------------------------------------- the places --

# key, name, country, region, kind, best months, price a night, airport, km, how to get there,
# description, what is there, contact, rating, photos, rooms (single, double, shared of four)
PLACES = [
    ('forest', 'Pinewater House', T('Sweden', 'Szwecja', 'Schweden', 'Suecia', 'Svezia'),
     T('Småland', 'Smalandia', 'Småland', 'Småland', 'Småland'), 'forest', (5, 6, 7, 8, 9, 10), 62, 'Växjö', 41,
     T('By car to the door. By train to the town, then 25 minutes by van.', 'Samochodem pod drzwi. Pociągiem do miasta, potem 25 minut busem.',
       'Mit dem Auto bis vor die Tür. Mit der Bahn in die Stadt, dann 25 Minuten mit dem Bus.',
       'En coche hasta la puerta. En tren hasta la ciudad y 25 minutos en furgoneta.', 'In auto fino alla porta. In treno fino in città, poi 25 minuti in furgone.'),
     T('An old timber house at a quiet lake, with forest on three sides and a sauna on the jetty.',
       'Stary drewniany dom nad cichym jeziorem, z trzech stron las, sauna na pomoście.',
       'Ein altes Holzhaus an einem stillen See, auf drei Seiten Wald, mit einer Sauna am Steg.',
       'Una antigua casa de madera junto a un lago tranquilo, con bosque en tres lados y una sauna en el embarcadero.',
       'Una vecchia casa di legno su un lago tranquillo, con il bosco su tre lati e una sauna sul pontile.'),
     ('hall', 'sauna', 'kitchen', 'garden'), 'Astrid Lund', 5,
     ('place-forest-house', 'place-forest-living', 'activity-sauna', 'activity-campfire', 'activity-forest-walk'), (2, 5, 2)),
    ('island', 'Finca Cardonal', T('Spain', 'Hiszpania', 'Spanien', 'España', 'Spagna'),
     T('Canary Islands', 'Wyspy Kanaryjskie', 'Kanarische Inseln', 'Islas Canarias', 'Isole Canarie'), 'sea', (1, 2, 3, 4, 10, 11, 12), 74, 'Lanzarote', 24,
     T('By plane, then 30 minutes by van. No bus stops nearby.', 'Samolotem, potem 30 minut busem. W pobliżu nie ma przystanku.',
       'Mit dem Flugzeug, dann 30 Minuten mit dem Bus. Keine Haltestelle in der Nähe.', 'En avión y 30 minutos en furgoneta. No hay parada de autobús cerca.',
       'In aereo, poi 30 minuti in furgone. Nessuna fermata nelle vicinanze.'),
     T('White houses above the sea, a warm terrace in winter and a garden of cacti and bougainvillea.',
       'Białe domy nad morzem, taras ciepły także zimą, ogród pełen kaktusów i bugenwilli.',
       'Weiße Häuser über dem Meer, eine auch im Winter warme Terrasse und ein Garten mit Kakteen und Bougainvillea.',
       'Casas blancas sobre el mar, una terraza cálida en invierno y un jardín de cactus y buganvillas.',
       'Case bianche sopra il mare, una terrazza calda anche in inverno e un giardino di cactus e buganvillee.'),
     ('hall', 'pool', 'kitchen', 'garden'), 'Mateo Rivas', 5,
     ('place-island-finca', 'place-island-pool', 'place-island-terrace', 'place-island-room'), (4, 8, 1)),
    ('lodge', 'Hochmoos Lodge', T('Austria', 'Austria', 'Österreich', 'Austria', 'Austria'),
     T('Tyrol', 'Tyrol', 'Tirol', 'Tirol', 'Tirolo'), 'mountains', (1, 2, 3, 6, 7, 8, 9), 68, 'Innsbruck', 48,
     T('By car to the upper car park, luggage goes up with the van. By train to the valley.', 'Samochodem na górny parking, bagaże jadą busem. Pociągiem do doliny.',
       'Mit dem Auto zum oberen Parkplatz, das Gepäck fährt mit dem Bus. Mit der Bahn ins Tal.', 'En coche hasta el aparcamiento superior, el equipaje sube en furgoneta. En tren hasta el valle.',
       'In auto fino al parcheggio superiore, i bagagli salgono in furgone. In treno fino a valle.'),
     T('A wooden lodge on a mountain meadow, a long terrace, paths from the door and a warm room for the evening.',
       'Drewniane schronisko na górskiej łące, długi taras, szlaki spod drzwi i ciepła izba na wieczór.',
       'Eine Holzhütte auf einer Bergwiese, eine lange Terrasse, Wege ab der Tür und eine warme Stube für den Abend.',
       'Un refugio de madera en un prado de montaña, una larga terraza, senderos desde la puerta y una sala cálida para la noche.',
       'Una baita di legno su un prato di montagna, una lunga terrazza, sentieri dalla porta e una sala calda per la sera.'),
     ('hall', 'sauna', 'kitchen'), 'Vinzenz Egger', 4,
     ('place-mountain-lodge', 'place-mountain-stube', 'place-mountain-morning', 'room-shared'), (2, 5, 4)),
    ('farm', 'Larch Meadow Farm', T('Poland', 'Polska', 'Polen', 'Polonia', 'Polonia'),
     T('Lower Silesia', 'Dolny Śląsk', 'Niederschlesien', 'Baja Silesia', 'Bassa Slesia'), 'countryside', (4, 5, 6, 7, 8, 9, 10), 48, 'Wrocław', 58,
     T('By train to the small town, then 15 minutes by van. Parking in the yard.', 'Pociągiem do miasteczka, potem 15 minut busem. Parking na podwórzu.',
       'Mit der Bahn in die Kleinstadt, dann 15 Minuten mit dem Bus. Parkplätze im Hof.', 'En tren hasta el pueblo y 15 minutos en furgoneta. Aparcamiento en el patio.',
       'In treno fino alla cittadina, poi 15 minuti in furgone. Parcheggio nel cortile.'),
     T('A farm between meadows with a bright hall under old beams, a clay workshop and a long table under the trees.',
       'Gospodarstwo wśród łąk: jasna sala pod starymi belkami, pracownia gliny i długi stół pod drzewami.',
       'Ein Hof zwischen Wiesen mit einem hellen Saal unter alten Balken, einer Tonwerkstatt und einem langen Tisch unter Bäumen.',
       'Una granja entre prados con una sala luminosa bajo vigas antiguas, un taller de barro y una mesa larga bajo los árboles.',
       'Una fattoria tra i prati con una sala luminosa sotto vecchie travi, un laboratorio di argilla e un lungo tavolo sotto gli alberi.'),
     ('hall', 'kitchen', 'garden', 'workshop'), 'Zofia Wierzba', 5,
     ('place-farm-house', 'place-yoga-hall', 'meal-long-table', 'activity-workshop-clay', 'room-double'), (4, 7, 2)),
    ('desert', 'Camp Tizwara', T('Morocco', 'Maroko', 'Marokko', 'Marruecos', 'Marocco'),
     T('Drâa valley', 'Dolina Dara', 'Draa-Tal', 'Valle del Draa', 'Valle del Draa'), 'desert', (1, 2, 3, 4, 10, 11, 12), 55, 'Zagora', 36,
     T('By plane, then 50 minutes by van, the last part on a track.', 'Samolotem, potem 50 minut busem, końcówka drogą gruntową.',
       'Mit dem Flugzeug, dann 50 Minuten mit dem Bus, das letzte Stück auf einer Piste.', 'En avión y 50 minutos en furgoneta, el último tramo por pista.',
       'In aereo, poi 50 minuti in furgone, l’ultimo tratto su pista.'),
     T('Large light tents at the edge of the dunes, silence, and more stars than anywhere else.',
       'Duże jasne namioty na skraju wydm, cisza i więcej gwiazd niż gdziekolwiek indziej.',
       'Große helle Zelte am Rand der Dünen, Stille und mehr Sterne als irgendwo sonst.',
       'Grandes tiendas claras al borde de las dunas, silencio y más estrellas que en ningún otro lugar.',
       'Grandi tende chiare ai margini delle dune, silenzio e più stelle che altrove.'),
     ('hall', 'kitchen'), 'Idir Amellal', 4,
     ('place-desert-camp', 'place-desert-hall', 'place-desert-dunes', 'place-desert-tent'), (2, 8, 1)),
    ('coast', 'Skerry Point House', T('Ireland', 'Irlandia', 'Irland', 'Irlanda', 'Irlanda'),
     T('County Clare', 'Hrabstwo Clare', 'County Clare', 'Condado de Clare', 'Contea di Clare'), 'sea', (4, 5, 6, 7, 8, 9), 66, 'Shannon', 52,
     T('By plane, then 55 minutes by van along the coast. By bus to the village.', 'Samolotem, potem 55 minut busem wzdłuż wybrzeża. Autobusem do wsi.',
       'Mit dem Flugzeug, dann 55 Minuten mit dem Bus an der Küste entlang. Mit dem Linienbus ins Dorf.', 'En avión y 55 minutos en furgoneta por la costa. En autobús hasta el pueblo.',
       'In aereo, poi 55 minuti in furgone lungo la costa. In autobus fino al paese.'),
     T('A stone house on a green headland, wind and waves outside, a room with a wide view of the sea inside.',
       'Kamienny dom na zielonym cyplu: na zewnątrz wiatr i fale, w środku sala z szerokim widokiem na morze.',
       'Ein Steinhaus auf einer grünen Landzunge, draußen Wind und Wellen, drinnen ein Raum mit weitem Blick auf das Meer.',
       'Una casa de piedra en un cabo verde: fuera viento y olas, dentro una sala con amplia vista al mar.',
       'Una casa di pietra su un promontorio verde: fuori vento e onde, dentro una sala con ampia vista sul mare.'),
     ('hall', 'kitchen', 'garden'), 'Orla Tierney', 4,
     ('place-coast-house', 'place-coast-hall', 'place-coast-room', 'meal-breakfast'), (4, 7, 1)),
]
WHERE = {p[0]: i for i, p in enumerate(PLACES)}
BEDS = [p[15][0] + 2 * p[15][1] + 4 * p[15][2] for p in PLACES]
ROOM_PHOTO = {'island': 'place-island-room', 'desert': 'place-desert-tent', 'coast': 'place-coast-room'}

# where people without a car or a flight arrive: (how, where); there is no railway on an island
STATION = {k: ('train', T('Railway station', 'Dworzec kolejowy', 'Bahnhof', 'Estación de tren', 'Stazione ferroviaria')) for k in ('forest', 'lodge', 'farm')}
STATION['island'] = ('ferry', T('Ferry port', 'Port promowy', 'Fährhafen', 'Puerto de ferris', 'Porto dei traghetti'))
STATION['desert'] = STATION['coast'] = ('bus', T('Bus station', 'Dworzec autobusowy', 'Busbahnhof', 'Estación de autobuses', 'Stazione degli autobus'))

# ------------------------------------------------------------------------ the team --

# key, name, role, languages; the first one is the person who installs the template
TEAM = [
    ('alma', T('Alma Hartley', 'Alina Hartman', 'Alma Hartung', 'Alma Huerta', 'Alma Ortelli'), 'host', ('en', 'de', 'pl')),
    ('noor', T('Noor Whitby', 'Nora Wit', 'Nora Wittig', 'Nora Vidal', 'Nora Vitali'), 'yoga', ('en', 'es')),
    ('tobias', T('Tobias Finch', 'Tobiasz Zięba', 'Tobias Fink', 'Tobías Pinzón', 'Tobia Fringuelli'), 'yoga', ('en', 'de')),
    ('mirela', T('Mirela Stone', 'Mirela Kamyk', 'Mirela Stein', 'Mirela Roca', 'Mirella Sassi'), 'meditation', ('en', 'it', 'es')),
    ('bruno', T('Bruno Castle', 'Bruno Zamek', 'Bruno Kastell', 'Bruno Castillo', 'Bruno Castelli'), 'kitchen', ('en', 'it')),
    ('dario', T('Dario Wells', 'Dariusz Zdrój', 'Dario Brunner', 'Darío Pozo', 'Dario Pozzi'), 'driver', ('en', 'es', 'it')),
    ('hanne', T('Hanne Moss', 'Hanna Mech', 'Hanne Moos', 'Ana Musgo', 'Anna Muschi'), 'helper', ('en', 'de')),
]
WHO = {t[0]: i for i, t in enumerate(TEAM)}
FULL_TEAM = {'alma': ('host',), 'noor': ('yoga',), 'mirela': ('meditation',), 'bruno': ('kitchen',), 'dario': ('pickups',), 'hanne': ('house', 'workshops')}

# -------------------------------------------------------------------- the retreats --

RETREATS = [            # key, name, theme, nights, places, confirmed people, status
    ('clay', T('Hands in Clay', 'Dłonie w glinie', 'Hände im Ton', 'Manos en el barro', 'Mani nell’argilla'), 'creative', 5, 18, 17, 'finished'),
    ('walk', T('Walk and Write', 'Wędruj i pisz', 'Gehen und Schreiben', 'Caminar y escribir', 'Camminare e scrivere'), 'walking', 4, 20, 19, 'finished'),
    ('begin', T('Yoga for Beginners', 'Joga od początku', 'Yoga von Anfang an', 'Yoga desde el principio', 'Yoga dall’inizio'), 'yoga', 5, 20, 20, 'finished'),
    ('slow', T('The Slow Week', 'Powolny tydzień', 'Die langsame Woche', 'La semana lenta', 'La settimana lenta'), 'yoga', 7, 18, 17, 'running'),
    ('sound', T('Silence and Sound', 'Cisza i dźwięk', 'Stille und Klang', 'Silencio y sonido', 'Silenzio e suono'), 'meditation', 5, 20, 17, 'open'),
    ('phone', T('Phone-Free Weekend', 'Weekend bez telefonu', 'Wochenende ohne Handy', 'Fin de semana sin móvil', 'Weekend senza telefono'), 'silence', 2, 12, 12, 'full'),
    ('breath', T('Move and Breathe', 'Oddech i ruch', 'Atem und Bewegung', 'Respiración y movimiento', 'Respiro e movimento'), 'yoga', 5, 18, 3, 'open'),
    ('table', T('Cook Together', 'Gotujmy razem', 'Gemeinsam kochen', 'Cocinar juntos', 'Cucinare insieme'), 'creative', 4, 16, 0, 'planned'),
]
R = {r[0]: i for i, r in enumerate(RETREATS)}
NEW = {'sound': 2, 'breath': 2}         # signed up, not confirmed yet: "sound" has one place left
CANCELLED = {'clay': 1, 'walk': 1, 'begin': 2, 'slow': 1, 'sound': 1, 'phone': 1}
WAITING = {'phone': 3}
# somebody who was at these retreats before: (first retreat, number, later retreat, number)
AGAIN = [('clay', 0, 'begin', 3), ('clay', 1, 'slow', 2), ('clay', 2, 'slow', 5), ('clay', 3, 'sound', 1), ('walk', 0, 'slow', 7),
         ('walk', 1, 'sound', 4), ('walk', 2, 'begin', 6), ('walk', 3, 'phone', 2), ('begin', 0, 'slow', 9), ('begin', 1, 'sound', 6),
         ('begin', 3, 'sound', 8), ('begin', 4, 'phone', 5), ('slow', 2, 'breath', 0), ('clay', 6, 'walk', 9)]


def calendar(today):
    """[(first day, last day)] of the eight retreats. The running one began yesterday, the
    others begin on a Saturday, the weekend on the Friday before "Silence and Sound"."""
    def saturday(n):
        d = today + n * DAY
        return d + (5 - d.weekday()) % 7 * DAY
    sound = saturday(14)
    first = [saturday(-232), saturday(-152), saturday(-68), today + YESTERDAY * DAY, sound, sound - DAY, saturday(72), saturday(122)]
    return [(d, d + RETREATS[i][3] * DAY) for i, d in enumerate(first)]


def places(today):
    """The place of every retreat: each of the six is used, big enough, the two retreats at
    the same time are in two places, and as many as possible fall into the best months."""
    days = calendar(today)
    best = {(0, None): (0, ())}
    for i, (_k, _n, _t, _x, size, _c, _s) in enumerate(RETREATS):
        step = {}
        for (used, last), (cost, way) in best.items():
            for p in range(6):
                if BEDS[p] < size or p == last:
                    continue
                miss = days[i][0].month not in PLACES[p][5]
                # clay needs the workshop; the one people see today is always in season
                price = cost + miss * (50 if i == R['slow'] else 3) + (RETREATS[i][0] == 'clay' and PLACES[p][0] != 'farm')
                key = (used | 1 << p, p)
                if key not in step or step[key][0] > price:
                    step[key] = (price, way + (p,))
        best = step
    return min(v for (used, _last), v in best.items() if used == 63)[1]


# ------------------------------------------------------------------- the programme --

SESSIONS = {            # title, kind, who leads (task at the retreat), where, what to prepare, picture
    'tea': (T('Welcome tea', 'Herbata na powitanie', 'Willkommenstee', 'Té de bienvenida', 'Tè di benvenuto'), 'meal', 'host', 'dining',
            T('Name cards, room list', 'Karteczki z imionami, lista pokoi', 'Namenskarten, Zimmerliste', 'Tarjetas con nombres, lista de habitaciones', 'Cartellini, elenco delle camere'), None),
    'opening': (T('Opening circle', 'Krąg otwarcia', 'Eröffnungskreis', 'Círculo de apertura', 'Cerchio di apertura'), 'ceremony', 'host', 'hall',
                T('Cushions in a circle, candle', 'Poduszki w kręgu, świeca', 'Kissen im Kreis, Kerze', 'Cojines en círculo, vela', 'Cuscini in cerchio, candela'), None),
    'closing': (T('Closing circle', 'Krąg na zakończenie', 'Abschlusskreis', 'Círculo de cierre', 'Cerchio di chiusura'), 'ceremony', 'host', 'hall',
                T('Feedback cards, pens', 'Karty opinii, długopisy', 'Feedbackkarten, Stifte', 'Tarjetas de opinión, bolígrafos', 'Schede per le opinioni, penne'), None),
    'sitting': (T('Meditation', 'Poranna medytacja', 'Morgenmeditation', 'Meditación matinal', 'Meditazione del mattino'), 'meditation', 'meditation', 'outside',
                T('Cushions, blankets', 'Poduszki, koce', 'Kissen, Decken', 'Cojines, mantas', 'Cuscini, coperte'), 'activity-meditation-sunrise'),
    'evening': (T('Evening meditation', 'Wieczorna medytacja', 'Abendmeditation', 'Meditación de la noche', 'Meditazione della sera'), 'meditation', 'meditation', 'hall',
                T('Cushions, dim light', 'Poduszki, przygaszone światło', 'Kissen, gedämpftes Licht', 'Cojines, luz tenue', 'Cuscini, luce soffusa'), None),
    'yoga': (T('Morning yoga', 'Joga dla każdego', 'Yoga für alle', 'Yoga para todos', 'Yoga per tutti'), 'yoga', 'yoga', 'hall',
             T('Mats, blocks, straps', 'Maty, klocki, paski', 'Matten, Blöcke, Gurte', 'Esterillas, bloques, cintas', 'Tappetini, blocchi, cinghie'), 'place-yoga-hall'),
    'yoga_out': (T('Yoga outdoors', 'Joga na trawie', 'Yoga im Freien', 'Yoga al aire libre', 'Yoga all’aperto'), 'yoga', 'yoga', 'outside',
                 T('Mats, sun hats, water', 'Maty, czapki, woda', 'Matten, Sonnenhüte, Wasser', 'Esterillas, gorras, agua', 'Tappetini, cappelli, acqua'), 'activity-yoga-outdoor'),
    'breakfast': (T('Breakfast', 'Śniadanie', 'Frühstück', 'Desayuno', 'Colazione'), 'meal', 'kitchen', 'dining', None, 'meal-breakfast'),
    'lunch': (T('Lunch', 'Obiad', 'Mittagessen', 'Comida', 'Pranzo'), 'meal', 'kitchen', 'dining', None, 'meal-long-table'),
    'dinner': (T('Dinner', 'Kolacja', 'Abendessen', 'Cena', 'Cena'), 'meal', 'kitchen', 'dining', None, 'meal-long-table'),
    'free': (T('Free time', 'Czas wolny', 'Freie Zeit', 'Tiempo libre', 'Tempo libero'), 'free', None, None, None, None),
    'walk': (T('Quiet walk', 'Spacer w ciszy', 'Stiller Spaziergang', 'Paseo en silencio', 'Passeggiata in silenzio'), 'walk', 'house', 'outside',
             T('Water, first-aid bag, route card', 'Woda, apteczka, karta trasy', 'Wasser, Erste-Hilfe-Tasche, Wegkarte', 'Agua, botiquín, hoja de ruta', 'Acqua, borsa di pronto soccorso, scheda del percorso'), 'activity-forest-walk'),
    'clay': (T('Clay workshop', 'Warsztat z gliną', 'Tonwerkstatt', 'Taller de barro', 'Laboratorio di argilla'), 'workshop', 'workshops', 'workshop',
             T('Clay, aprons, tools, water', 'Glina, fartuchy, narzędzia, woda', 'Ton, Schürzen, Werkzeug, Wasser', 'Barro, delantales, herramientas, agua', 'Argilla, grembiuli, attrezzi, acqua'), 'activity-workshop-clay'),
    'writing': (T('Writing workshop', 'Warsztat pisania', 'Schreibwerkstatt', 'Taller de escritura', 'Laboratorio di scrittura'), 'workshop', 'house', 'hall',
                T('Notebooks, pencils', 'Zeszyty, ołówki', 'Hefte, Bleistifte', 'Cuadernos, lápices', 'Quaderni, matite'), None),
    'bowls': (T('Singing bowls', 'Misy dźwiękowe', 'Klangschalen', 'Cuencos sonoros', 'Campane sonore'), 'workshop', 'meditation', 'hall',
              T('Bowls, blankets, cushions', 'Misy, koce, poduszki', 'Schalen, Decken, Kissen', 'Cuencos, mantas, cojines', 'Campane, coperte, cuscini'), 'activity-sound-bowls'),
    'fire': (T('Evening at the fire', 'Wieczór przy ognisku', 'Abend am Feuer', 'Noche junto al fuego', 'Serata attorno al fuoco'), 'free', 'house', 'outside',
             T('Firewood, blankets, water bucket', 'Drewno, koce, wiadro z wodą', 'Brennholz, Decken, Wassereimer', 'Leña, mantas, cubo de agua', 'Legna, coperte, secchio d’acqua'), 'activity-campfire'),
    'sauna': (T('Sauna evening', 'Wieczór w saunie', 'Saunaabend', 'Noche de sauna', 'Serata in sauna'), 'free', 'house', 'sauna',
              T('Heat from 17:00, towels', 'Grzać od 17:00, ręczniki', 'Ab 17:00 heizen, Handtücher', 'Calentar desde las 17:00, toallas', 'Scaldare dalle 17:00, asciugamani'), 'activity-sauna'),
    'stars': (T('Looking at the stars', 'Patrzenie w gwiazdy', 'Sterne schauen', 'Mirar las estrellas', 'Guardare le stelle'), 'free', 'host', 'outside',
              T('Blankets, hot tea', 'Koce, gorąca herbata', 'Decken, heißer Tee', 'Mantas, té caliente', 'Coperte, tè caldo'), None),
}
SPOT = {'dining': T('Dining room', 'Jadalnia', 'Speiseraum', 'Comedor', 'Sala da pranzo'), 'hall': T('Hall', 'Sala', 'Saal', 'Sala', 'Sala'),
        'outside': T('Outdoors', 'Na zewnątrz', 'Draußen', 'Al aire libre', 'All’aperto'), 'sauna': T('Sauna', 'Sauna', 'Sauna', 'Sauna', 'Sauna'),
        'workshop': T('Workshop', 'Pracownia', 'Werkstatt', 'Taller', 'Laboratorio')}
# a picture shows a landscape: it is used only where it could have been taken
ONLY_AT = {'activity-forest-walk': ('forest', 'lodge', 'farm'), 'activity-sauna': ('forest',), 'activity-campfire': ('forest', 'farm', 'lodge'),
           'place-yoga-hall': ('farm',), 'activity-yoga-outdoor': ('forest', 'farm', 'lodge'), 'meal-long-table': ('farm', 'forest'),
           'meal-breakfast': ('farm', 'lodge', 'coast', 'forest'), 'activity-meditation-sunrise': ('forest', 'lodge', 'farm'),
           'activity-workshop-clay': ('farm',)}

# the picture of a retreat: the first one that fits its place and no other retreat has; the
# place's own first picture is never taken, and its other pictures are the way out
COVERS = {'clay': ('activity-workshop-clay',), 'walk': ('activity-forest-walk',), 'begin': ('place-yoga-hall', 'activity-yoga-outdoor'), 'slow': ('place-island-terrace', 'activity-yoga-outdoor'),
          'sound': ('activity-sound-bowls',), 'phone': ('activity-campfire',), 'breath': ('activity-meditation-sunrise', 'place-desert-hall'), 'table': ('meal-long-table', 'meal-breakfast')}
ANYWHERE = ('activity-workshop-clay', 'activity-sound-bowls')      # indoors, no landscape in it


def covers(spots):
    taken = []
    for i, r in enumerate(RETREATS):
        key, own = PLACES[spots[i]][0], PLACES[spots[i]][14]
        fits = [c for c in COVERS[r[0]] if c in ANYWHERE or c in own or key in ONLY_AT.get(c, ())]
        taken.append(next(c for c in (*fits, *own[1:]) if c not in taken))
    return taken


def day_plan(place, theme, day, nights):
    """[(start, end, session)] of one day of a retreat, in minutes."""
    here = PLACES[place][11]
    evenings = [s for s, ok in (('bowls', True), ('sauna', 'sauna' in here), ('fire', PLACES[place][0] in ('forest', 'farm', 'desert')), ('stars', True)) if ok]
    workshop = 'clay' if 'workshop' in here else 'writing'
    afternoons = {'creative': (workshop, 'walk'), 'walking': ('walk', 'writing')}.get(theme, ('walk', workshop, 'bowls'))
    if day == 0:
        return [(960, 1035, 'tea'), (1050, 1110, 'opening'), (1140, 1215, 'dinner'), (1230, 1260, 'evening')]
    if day == nights:
        return [(480, 540, 'yoga'), (555, 630, 'breakfast'), (645, 720, 'closing')]
    late = evenings[(day - 1) % len(evenings)]
    after = afternoons[(day - 1) % len(afternoons)]
    if after == late:
        after = 'walk'
    return [(420, 495, 'sitting'), (495, 570, 'breakfast'), (600, 690, 'yoga' if day % 2 else 'yoga_out'), (750, 825, 'lunch'),
            (840, 945, 'free'), (960, 1065, after), (1110, 1185, 'dinner'), (1200, 1290, late)]


# --------------------------------------------------------------- tasks and shopping --

# text, who (task at the retreat), phase, days from the first day (from the last one for "after")
TASKS = [
    (T('Confirm the house and pay its deposit', 'Potwierdzić dom i wpłacić zadatek', 'Haus bestätigen und Anzahlung leisten', 'Confirmar la casa y pagar la señal', 'Confermare la casa e pagare l’acconto'), 'host', 'before', -120),
    (T('Open the sign-up', 'Otworzyć zapisy', 'Anmeldung öffnen', 'Abrir las inscripciones', 'Aprire le iscrizioni'), 'host', 'before', -80),
    (T('Agree the programme with the teachers', 'Uzgodnić program z prowadzącymi', 'Programm mit den Lehrenden abstimmen', 'Acordar el programa con los profesores', 'Concordare il programma con gli insegnanti'), 'host', 'before', -30),
    (T('Check mats, blocks and cushions', 'Sprawdzić maty, klocki i poduszki', 'Matten, Blöcke und Kissen prüfen', 'Revisar esterillas, bloques y cojines', 'Controllare tappetini, blocchi e cuscini'), 'yoga', 'before', -10),
    (T('Assign the rooms', 'Przydzielić pokoje', 'Zimmer verteilen', 'Asignar las habitaciones', 'Assegnare le camere'), 'house', 'before', -7),
    (T('Finish the pick-up list', 'Zamknąć listę odbiorów', 'Abholliste fertigstellen', 'Cerrar la lista de recogidas', 'Chiudere l’elenco dei transfer'), 'pickups', 'before', -4),
    (T('Buy dry food', 'Kupić produkty suche', 'Trockene Lebensmittel kaufen', 'Comprar alimentos secos', 'Comprare gli alimenti secchi'), 'kitchen', 'before', -3),
    (T('Print the programme for the notice board', 'Wydrukować program na tablicę', 'Programm für das Brett drucken', 'Imprimir el programa para el tablón', 'Stampare il programma per la bacheca'), 'host', 'before', -1),
    (T('Fresh vegetables from the market', 'Świeże warzywa z targu', 'Frisches Gemüse vom Markt', 'Verdura fresca del mercado', 'Verdure fresche dal mercato'), 'kitchen', 'during', 1),
    (T('Refill firewood and water', 'Uzupełnić drewno i wodę', 'Holz und Wasser auffüllen', 'Reponer leña y agua', 'Rifornire legna e acqua'), 'house', 'during', 1),
    (T('Ask who needs a ride home', 'Zapytać, kto potrzebuje transportu powrotnego', 'Fragen, wer eine Rückfahrt braucht', 'Preguntar quién necesita transporte de vuelta', 'Chiedere chi ha bisogno di un passaggio al ritorno'), 'pickups', 'during', 1),
    (T('Prepare the feedback cards', 'Przygotować karty opinii', 'Feedbackkarten vorbereiten', 'Preparar las tarjetas de opinión', 'Preparare le schede per le opinioni'), 'host', 'during', 2),
    (T('Hand the house back', 'Oddać dom', 'Haus übergeben', 'Entregar la casa', 'Riconsegnare la casa'), 'house', 'after', 0),
    (T('Read the feedback together', 'Przeczytać razem opinie', 'Feedback gemeinsam lesen', 'Leer juntos las opiniones', 'Leggere insieme le opinioni'), 'host', 'after', 5),
    (T('Enter the last costs', 'Wpisać ostatnie koszty', 'Letzte Kosten eintragen', 'Anotar los últimos costes', 'Inserire gli ultimi costi'), 'host', 'after', 8),
]
KG, L, PC = T('kg', 'kg', 'kg', 'kg', 'kg'), T('l', 'l', 'l', 'l', 'l'), T('pieces', 'szt.', 'Stück', 'unidades', 'pezzi')
SHOPPING = [            # item, unit, category, amount for ten people a day
    (T('Oats', 'Płatki owsiane', 'Haferflocken', 'Avena', 'Fiocchi d’avena'), KG, 'dry', .5),
    (T('Rice', 'Ryż', 'Reis', 'Arroz', 'Riso'), KG, 'dry', .6),
    (T('Red lentils', 'Czerwona soczewica', 'Rote Linsen', 'Lentejas rojas', 'Lenticchie rosse'), KG, 'dry', .5),
    (T('Chickpeas', 'Ciecierzyca', 'Kichererbsen', 'Garbanzos', 'Ceci'), KG, 'dry', .4),
    (T('Olive oil', 'Oliwa', 'Olivenöl', 'Aceite de oliva', 'Olio d’oliva'), L, 'dry', .2),
    (T('Tea and herbs', 'Herbata i zioła', 'Tee und Kräuter', 'Té y hierbas', 'Tè ed erbe'), KG, 'dry', .1),
    (T('Potatoes', 'Ziemniaki', 'Kartoffeln', 'Patatas', 'Patate'), KG, 'fresh', 1.5),
    (T('Seasonal vegetables', 'Warzywa sezonowe', 'Gemüse der Saison', 'Verdura de temporada', 'Verdure di stagione'), KG, 'fresh', 4),
    (T('Fruit', 'Owoce', 'Obst', 'Fruta', 'Frutta'), KG, 'fresh', 3),
    (T('Bread', 'Chleb', 'Brot', 'Pan', 'Pane'), PC, 'fresh', 3),
    (T('Eggs', 'Jajka', 'Eier', 'Huevos', 'Uova'), PC, 'fresh', 8),
    (T('Oat drink', 'Napój owsiany', 'Haferdrink', 'Bebida de avena', 'Bevanda d’avena'), L, 'fresh', 1),
    (T('Candles', 'Świece', 'Kerzen', 'Velas', 'Candele'), PC, 'house', 1),
    (T('Dish soap', 'Płyn do naczyń', 'Spülmittel', 'Lavavajillas', 'Detersivo per piatti'), L, 'house', .1),
]
TEACHING, FOOD, FEE = 60, 22, 110       # a night and guest; a day and guest; a day and person of the team


def price_of(i, place):
    """What a guest pays: nights with food and teaching, rounded to tens."""
    return round(RETREATS[i][3] * (PLACES[place][6] + FOOD + TEACHING) / 10) * 10


# ------------------------------------------------------------------------ the rows --

def rows(today):
    def day(d):
        n = (d - today).days
        return '@today' + (f'{n:+d}' if n else '')

    def at(d, minutes):
        return f'{day(d)}T{minutes // 60:02d}:{minutes % 60:02d}'

    rnd = random.Random(2606)
    days, spots = calendar(today), places(today)
    prices, cover = [price_of(i, spots[i]) for i in range(8)], covers(spots)
    deposits = [round(p * .3 / 10) * 10 for p in prices]

    # ---- rooms
    rooms, rooms_of = [], defaultdict(list)
    word = T('Room', 'Pokój', 'Zimmer', 'Habitación', 'Camera')
    for p, place in enumerate(PLACES):
        for n, (kind, beds) in enumerate([('single', 1)] * place[15][0] + [('double', 2)] * place[15][1] + [('shared', 4)] * place[15][2]):
            rooms_of[p].append((len(rooms), beds))
            photo = ROOM_PHOTO.get(place[0], 'room-shared' if kind == 'shared' else 'room-double')
            rooms.append({'name': join(join(word, ' ', same(str(n + 1))), ' - ', same(place[1])), 'place': [p], 'kind': kind, 'beds': beds, 'photo': f'{photo}.jpg'})

    # ---- who is responsible for what
    crew, staff = [dict(FULL_TEAM) for _ in RETREATS], []
    crew[R['sound']] = {**{k: v for k, v in FULL_TEAM.items() if k not in ('noor', 'hanne')}, 'tobias': ('yoga', 'house')}
    crew[R['phone']] = {'noor': ('host', 'yoga', 'meditation'), 'hanne': ('kitchen', 'house', 'pickups')}
    crew[R['walk']] = {**{k: v for k, v in FULL_TEAM.items() if k != 'noor'}, 'tobias': ('yoga',)}
    crew[R['breath']] = {'alma': ('host',), 'tobias': ('yoga',), 'mirela': ('meditation',), 'bruno': ('kitchen',), 'hanne': ('house', 'pickups')}
    crew[R['table']] = {'alma': ('host',), 'bruno': ('kitchen',)}
    for i, team in enumerate(crew):
        for key, does in team.items():
            staff.append({'name': join(TEAM[WHO[key]][1], ' - ', RETREATS[i][1]), 'retreat': [i], 'person': [WHO[key]], 'responsible': list(does),
                          'from': day(days[i][0]), 'to': day(days[i][1]), 'status': 'asked' if RETREATS[i][0] == 'table' else 'confirmed'})
    i = R['sound']                      # the teacher who changed to the weekend
    staff.append({'name': join(TEAM[WHO['noor']][1], ' - ', RETREATS[i][1]), 'retreat': [i], 'person': [WHO['noor']], 'responsible': ['yoga'],
                  'from': day(days[i][0]), 'to': day(days[i][1]), 'status': 'replaced',
                  'note': T('Leads the weekend instead; Tobias takes over.', 'Prowadzi w tym czasie weekend. Jogę przejmuje tu Tobiasz.',
                            'Leitet stattdessen das Wochenende. Tobias übernimmt hier das Yoga.', 'Dirige el fin de semana. Tobías se encarga aquí del yoga.',
                            'Guida il weekend. Qui lo yoga passa a Tobia.')})

    def does(i, job):
        return next(WHO[k] for k, jobs in crew[i].items() if job in jobs)

    # ---- registrations and the people behind them
    people, regs, guest, names = [], [], {}, 0
    again = {(later, n): (first, k) for first, k, later, n in AGAIN}
    for i, (key, _name, _theme, nights, _size, confirmed, status) in enumerate(RETREATS):
        first, last = days[i]
        opened = first - 80 * DAY
        for n, state in enumerate(['confirmed'] * confirmed + ['new'] * NEW.get(key, 0) + ['waiting'] * WAITING.get(key, 0) + ['cancelled'] * CANCELLED.get(key, 0)):
            if (key, n) in again:
                who = guest[again[key, n]]
            else:
                who = len(people)
                names += 1
                people.append({'name': person(NAMES_FROM + names), 'phone': phone(NAMES_FROM + names), 'email': f'guest{names}@mail.example',
                               'language': rnd.choices(['en', 'de', 'pl', 'es', 'it'], [5, 3, 3, 2, 2])[0]})
            guest[key, n] = who
            if state == 'new':
                came = today - n % 2 * DAY
            elif key == 'breath':
                came = today - (3 + 2 * n) * DAY
            elif key == 'sound' and n == confirmed - 1:
                came = today - 3 * DAY                                  # confirmed two days ago, deposit on its way
            else:
                stop = min(first - 30 * DAY, today - 12 * DAY)
                came = opened + rnd.randrange(max(1, (stop - opened).days)) * DAY
                if state == 'waiting':
                    came = today - (8 - 2 * (n - confirmed)) * DAY
            way = rnd.choices(['plane', STATION[PLACES[spots[i]][0]][0], 'car'], [5, 3, 4])[0]
            row = {'name': people[who]['name'], 'retreat': [i], 'participant': [who], 'phone': people[who]['phone'], 'email': people[who]['email'], 'status': state,
                   'diet': rnd.choices(['all', 'vegetarian', 'vegan', 'ask'], [5, 6, 3, 1])[0], 'arrival': way, 'pickup': way != 'car',
                   'price': prices[i], 'received': day(came), 'consent': True}
            if state == 'new' and (key, n) not in again:
                del row['participant']                                  # came through the form; linked when confirmed
                people.pop()
                guest.pop((key, n))
            regs.append({'i': i, 'n': n, 'came': came, 'row': row, 'first': first})

    # ---- beds: single rooms first, shared rooms full, then doubles; so an odd number leaves one free bed
    for i in range(8):
        mine = [r for r in regs if r['i'] == i and r['row']['status'] == 'confirmed']
        if RETREATS[i][0] in ('breath', 'table'):
            continue
        free = rooms_of[spots[i]]
        single, double, shared = ([x for x in free if x[1] == size] for size in (1, 2, 4))
        full = max(0, (len(mine) - 2 - 1) // 4)                         # so many shared rooms are full
        order = single[:2] + shared[:full] + double + shared[full:] + single[2:]
        beds = [room for room, size in order for _ in range(size)]
        for r, room in zip(mine, beds):
            r['row']['room'] = [room]

    # ---- pick-ups: the van takes eight; the running retreat has a second day of arrivals
    trips = []
    airport = T('Airport', 'Lotnisko', 'Flughafen', 'Aeropuerto', 'Aeroporto')
    for i in range(8):
        first = days[i][0]
        public, station = STATION[PLACES[spots[i]][0]]
        mine = [r for r in regs if r['i'] == i and r['row']['status'] == 'confirmed']
        if RETREATS[i][0] == 'slow':                                    # always three trips today
            for r, way in zip(mine[-7:], (public, public, 'plane', 'plane', 'plane', 'plane', 'plane')):
                r['row'].update(arrival=way, pickup=True)
        slots = {}
        for r in mine:
            way = r['row']['arrival']
            if RETREATS[i][0] == 'slow' and r in mine[-7:]:
                k = mine[-7:].index(r)
                when = (1, 9 * 60 + 40) if k < 2 else (1, 15 * 60 + 20) if k < 6 else (1, 23 * 60 + 40)
            else:
                when = {'plane': (0, 12 * 60 + 10), 'car': (0, 15 * 60 + 30)}.get(way, (0, 15 * 60 + 5))
                if way == 'plane' and len(slots.get((0, 12 * 60 + 10), [])) >= 8:
                    when = (0, 9 * 60 + 25)
            r['row']['arrives'] = at(first + when[0] * DAY, when[1])
            if r['row']['pickup']:
                slots.setdefault(when, []).append(r)
        for (plus, minute), group in sorted(slots.items()):
            by_plane = group[0]['row']['arrival'] == 'plane'
            d = first + plus * DAY
            over = d < today or (d == today and minute < 11 * 60)
            code = f'XX {400 + 7 * len(trips)}' if by_plane else f'IC {1200 + 11 * len(trips)}' if public == 'train' else ''
            trips.append({'name': join(airport if by_plane else station, ' - ', RETREATS[i][1]), 'retreat': [i], 'at': at(d, minute),
                          'from': {**join(airport, ' ', same(PLACES[spots[i]][7])), 'en': f'{PLACES[spots[i]][7]} Airport'} if by_plane else station, **({'number': code} if code else {}),
                          'passengers': [regs.index(r) for r in group], 'driver': [does(i, 'pickups')],
                          'car': 'van' if len(group) > 3 else 'car', 'status': 'done' if over else 'planned'})

    # ---- payments: deposit a week after the sign-up, the rest three weeks before the start
    payments = []
    words = {'deposit': T('Deposit', 'Zadatek', 'Anzahlung', 'Señal', 'Acconto'), 'rest': T('Balance', 'Reszta', 'Restzahlung', 'Resto', 'Saldo'),
             'refund': T('Refund', 'Zwrot', 'Rückzahlung', 'Reembolso', 'Rimborso')}

    def pay(n, kind, amount, due, received):
        row = {'name': join(words[kind], ' - ', regs[n]['row']['name']), 'registration': [n], 'kind': kind, 'amount': amount, 'due': day(due),
               'status': 'expected' if received is None else 'received'}
        if received is not None:
            row.update(received_on=day(received), way=rnd.choices(['transfer', 'card', 'cash'], [7, 4, 1])[0])
        payments.append(row)

    late = next(n for n, r in enumerate(regs) if RETREATS[r['i']][0] == 'sound' and r['n'] == 5)
    for n, r in enumerate(regs):
        i, came, state = r['i'], r['came'], r['row']['status']
        if state in ('new', 'waiting'):
            continue
        due = came + 7 * DAY
        got = came + rnd.randrange(1, 7) * DAY
        pay(n, 'deposit', deposits[i], due, got if got < today and came < today - 3 * DAY else None)
        if state == 'cancelled':
            back = min(today - 2 * DAY, got + 10 * DAY)
            pay(n, 'refund', deposits[i], back, back)
            continue
        due = max(r['first'] - 21 * DAY, came + 14 * DAY)
        got = due - rnd.randrange(0, 6) * DAY
        pay(n, 'rest', prices[i] - deposits[i], due, got if due < today and n != late else None)

    # ---- the programme; "Cook Together" has none yet
    sessions = []
    for i, (key, _name, theme, nights, *_rest) in enumerate(RETREATS):
        if key == 'table':
            continue
        for k in range(nights + 1):
            for start, end, what in day_plan(spots[i], theme, k, nights):
                title, kind, job, where, prepare, photo = SESSIONS[what]
                d = days[i][0] + k * DAY
                row = {'name': title, 'retreat': [i], 'start': at(d, start), 'end': at(d, end), 'kind': kind}
                if job:
                    job = 'host' if job == 'workshops' and not any('workshops' in j for j in crew[i].values()) else job
                    row['leader'] = [does(i, job)]
                if where:
                    row['where'] = SPOT[where]
                if prepare:
                    row['prepare'] = prepare
                if photo and PLACES[spots[i]][0] in ONLY_AT.get(photo, (PLACES[spots[i]][0],)):
                    row['photo'] = f'{photo}.jpg'
                sessions.append(row)

    # ---- tasks, costs, shopping
    tasks, costs, shopping = [], [], []
    for i, (key, *_rest) in enumerate(RETREATS):
        for t, (text, job, phase, plus) in enumerate(TASKS):
            due = (days[i][1] if phase == 'after' else days[i][0]) + plus * DAY
            job = job if any(job in j for j in crew[i].values()) else 'host'
            state = 'done' if due < today or (due == today and t == 8) else 'doing' if (due - today).days <= 2 else 'todo'
            if key == 'sound' and t == 2:
                state = 'doing'                                         # the changed teacher: still being agreed, late
            tasks.append({'name': text, 'retreat': [i], 'responsible': [does(i, job)], 'phase': phase, 'due': day(due), 'status': state})

    def cost(i, kind, amount, d):
        if d <= today:
            costs.append({'name': join(COST[kind], ' - ', RETREATS[i][1]), 'retreat': [i], 'kind': kind, 'amount': amount, 'day': day(d)})

    for i, (key, _name, _theme, nights, _size, guests, _status) in enumerate(RETREATS):
        if key == 'table':
            continue
        first, last = days[i]
        house = PLACES[spots[i]][6] * nights * guests
        cost(i, 'house', round(house * .3) if guests > 5 else 900, first - 75 * DAY)
        if first <= today:
            cost(i, 'house', house - round(house * .3), first)
            cost(i, 'food', round(FOOD * nights * guests * .6), first - 2 * DAY)
            cost(i, 'food', round(FOOD * nights * guests * .4), first + 1 * DAY)
            cost(i, 'materials', 60 + 6 * guests, first - 5 * DAY)
            cost(i, 'travel', 45 * sum(t['retreat'] == [i] and t['status'] == 'done' for t in trips), first + 1 * DAY)
            cost(i, 'team', FEE * (nights + 1) * len(crew[i]), last)
    for i in (R['slow'], R['sound']):
        guests, nights, running = RETREATS[i][5], RETREATS[i][3], i == R['slow']
        for item, unit, kind, much in SHOPPING:
            amount = max(1, round(much * guests / 10 * (nights if kind != 'fresh' else min(nights, 3))))
            shopping.append({'name': item, 'retreat': [i], 'amount': amount, 'unit': unit, 'category': kind, 'bought': running and kind != 'fresh',
                             'needed': day(today if running else days[i][0] - DAY)})

    months = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
    return {
        'places': [{'name': same(p[1]), 'country': p[2], 'region': p[3], 'kind': p[4], 'description': p[10], 'months': [months[m - 1] for m in p[5]],
                    'price': p[6], 'route': p[9], 'airport': same(p[7]), 'airport_km': p[8], 'features': list(p[11]), 'contact': same(p[12]),
                    'phone': phone(960 + n), 'email': f'house{n + 1}@place.example', 'rating': p[13], 'photos': [f'{x}.jpg' for x in p[14]]}
                   for n, p in enumerate(PLACES)],
        'rooms': rooms,
        'team': [{'name': name, 'role': role, 'languages': list(langs), 'photo': f'team-{key}.jpg', 'phone': phone(970 + n), 'email': f'{key}@larkmoss.example' if n else '@me.email'}
                 for n, (key, name, role, langs) in enumerate(TEAM)],
        'retreats': [{'name': r[1], 'theme': r[2], 'place': [spots[i]], 'start': day(days[i][0]), 'end': day(days[i][1]), 'places': r[4], 'price': prices[i],
                      'deposit': deposits[i], 'status': r[6], 'photo': f'{cover[i]}.jpg'} for i, r in enumerate(RETREATS)],
        'participants': people, 'registrations': [r['row'] for r in regs], 'payments': payments, 'programme': sessions, 'crew': staff,
        'pickups': trips, 'tasks': tasks, 'costs': costs, 'shopping': shopping,
    }


COST = {'house': T('House', 'Dom', 'Haus', 'Casa', 'Casa'), 'food': T('Food', 'Jedzenie', 'Lebensmittel', 'Comida', 'Cibo'),
        'team': T('Team', 'Zespół', 'Team', 'Equipo', 'Team'), 'travel': T('Pick-ups', 'Odbiory', 'Abholungen', 'Recogidas', 'Transfer'),
        'materials': T('Materials', 'Materiały', 'Material', 'Material', 'Materiali')}
