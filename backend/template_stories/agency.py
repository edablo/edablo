# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/agency.py -- T2665: Wrenholt Studio, a made-up design and web studio of
# nine people: websites, online shops, brands, packaging, photos, brochures, exhibition stands, films.
#
# A client has projects, a project has tasks, a task belongs to one person, and hours are written on
# the task. The week plan, the hours, the budget, the drafts, the meetings and the invoices all follow
# from the tasks, so they cannot say different things. Fourteen months back, five weeks ahead; the
# story's "now" is mid-morning of a day on which everybody but one is in.
#
# Rules, checked by scripts/test_story_agency.py for 400 days in a row: a person has one planned task
# at a time and none on a day off or on holiday; the steps of a project follow one another; hours are
# written only on a day of work, never at two places at once; a draft is sent after the work and
# answered before the next step; one project is late, one is over its hours, two invoices are late;
# the twelve monthly figures count the same rows.
#
# The studio takes turns and somebody works on every day of the week. The days off are counted from
# today, so the pages are as full on a Sunday or on New Year's Day as on a Tuesday. About a person the
# story holds a name, a phone number, a job and days away without a reason of their own. PURE.

import datetime as dt
import functools
import random

from .clinic import LANGS, MONTHS, T, join, person, phone, same

NAMES_FROM = 120
BEGIN, RATE, PRICE, GAP, DAY_HOURS, WEEK = -430, 46, 84, 5.8, 7, 35

# ------------------------------------------------------------------------------ team --

# name, role, job, days off (days from today, repeated every week); the first one installs the template
TEAM = [
    (T('Imogen Selwick', 'Irena Selwicka', 'Imke Selwig', 'Imelda Selva', 'Imelda Selvini'), 'lead', T('Project lead, designer', 'Prowadzi projekty, projektantka', 'Projektleiterin, Designerin', 'Jefa de proyecto, diseñadora', 'Responsabile di progetto, designer'), (3, 4)),
    (T('Marcus Ellerthorn', 'Marek Elerski', 'Markus Ellerdorn', 'Marcos Elorza', 'Marco Ellerani'), 'lead', T('Project lead', 'Prowadzi projekty', 'Projektleiter', 'Jefe de proyecto', 'Responsabile di progetto'), (5, 6)),
    (T('Noor Castellane', 'Nora Kasztelan', 'Noor Kastell', 'Noor Castellar', 'Nora Castellani'), 'maker', T('Brand and web designer', 'Projektantka marek i stron', 'Marken- und Webdesignerin', 'Diseñadora de marcas y webs', 'Designer di marchi e siti'), (2, 3)),
    (T('Theo Winterbrook', 'Teodor Zimny', 'Theo Winterbach', 'Teo Invernal', 'Teo Invernizzi'), 'maker', T('Illustrator, packaging', 'Ilustrator, opakowania', 'Illustrator, Verpackungen', 'Ilustrador, envases', 'Illustratore, imballaggi'), (4, 5)),
    (T('Felix Aldermoor', 'Feliks Olszyński', 'Felix Erlenmoor', 'Félix Alisal', 'Felice Ontani'), 'maker', T('Web developer', 'Programista stron', 'Webentwickler', 'Desarrollador web', 'Sviluppatore web'), (5, 6)),
    (T('Saskia Brennick', 'Sabina Brenicka', 'Saskia Brennecke', 'Saskia Breña', 'Saskia Brenna'), 'maker', T('Web developer', 'Programistka stron', 'Webentwicklerin', 'Desarrolladora web', 'Sviluppatrice web'), (1, 2)),
    (T('Gwen Harrowsby', 'Genowefa Harasym', 'Gwen Harrsen', 'Genoveva Haro', 'Ginevra Arosi'), 'maker', T('Writer', 'Autorka tekstów', 'Texterin', 'Redactora', 'Redattrice'), (3, 4)),
    (T('Luca Penhallow', 'Łukasz Pęcherski', 'Lukas Penhold', 'Lucas Peñalta', 'Luca Pennalto'), 'maker', T('Photos and film', 'Zdjęcia i film', 'Fotos und Film', 'Fotos y vídeo', 'Foto e video'), (1, 6)),
    (T('Ruth Oakenfell', 'Renata Dębska', 'Ruth Eichenfels', 'Rut Robledo', 'Rita Querceto'), 'office', T('Office and invoices', 'Biuro i faktury', 'Büro und Rechnungen', 'Oficina y facturas', 'Ufficio e fatture'), (4, 5)),
]
FREE, COURSE, OFFDAY = T('Holiday', 'Urlop', 'Urlaub', 'Vacaciones', 'Ferie'), T('Course', 'Szkolenie', 'Fortbildung', 'Curso', 'Corso'), T('Day off', 'Dzień wolny', 'Freier Tag', 'Día libre', 'Giorno libero')
# person, first day, last day, kind, state
AWAY = [
    (8, -2, 3, 'holiday', 'agreed'), (3, 8, 15, 'holiday', 'agreed'), (7, 10, 11, 'course', 'agreed'), (2, 33, 40, 'holiday', 'asked'), (5, 21, 21, 'dayoff', 'asked'),
    (0, -209, -196, 'holiday', 'agreed'), (1, -181, -168, 'holiday', 'agreed'), (2, -230, -218, 'holiday', 'agreed'), (3, -160, -148, 'holiday', 'agreed'), (4, -195, -182, 'holiday', 'agreed'),
    (5, -140, -128, 'holiday', 'agreed'), (6, -174, -162, 'holiday', 'agreed'), (7, -216, -205, 'holiday', 'agreed'), (4, -52, -51, 'course', 'agreed'), (6, -31, -31, 'dayoff', 'agreed'), (0, -73, -72, 'course', 'agreed'),
]

# --------------------------------------------------------------------------- clients --

# name, line of business, town as in the address, project covers
CLIENTS = [
    ('Fennimarsh Coffee', 'food'), ('Quillmere Tea', 'food'), ('Ostrelby Cycles', 'shop'), ('Hollowfern Skincare', 'shop'), ('Brackenwhistle Toys', 'shop'), ('Thornhythe Museum', 'culture'), ('Pemberlow Ceramics', 'craft'),
    ('Marrowick Lemonade', 'food'), ('Juniperley Hotel', 'travel'), ('Copperfennel Cookware', 'shop'), ('Elmstowe Theatre', 'culture'), ('Larkspindle Yarns', 'craft'), ('Tidewick Sailing School', 'travel'), ('Silverthwaite Dairy', 'food'), ('Gorsemarrow Garden Furniture', 'craft'),
]
STREETS = T('Weaver Lane|Harbour Row|Mill Yard|Chapel Hill|Orchard Way|Station Parade|Lantern Street|Meadow Walk', 'ul. Tkacka|ul. Portowa|ul. Młyńska|ul. Kapliczna|ul. Sadowa|ul. Dworcowa|ul. Latarniana|ul. Łąkowa',
            'Webergasse|Hafenzeile|Mühlhof|Kapellenberg|Obstweg|Bahnhofsplatz|Laternenstraße|Wiesenweg', 'Calle Tejedores|Calle del Puerto|Calle del Molino|Cuesta Capilla|Camino del Huerto|Paseo Estación|Calle Farol|Camino del Prado',
            'Via dei Tessitori|Via del Porto|Via del Mulino|Salita Cappella|Via del Frutteto|Piazza Stazione|Via Lanterna|Via dei Prati')

# ------------------------------------------------------------------- the work --

# step: name, kind, who can do it, days, picture of the draft the client gets after it
S = {
    'plan': (T('Plan and timetable', 'Plan i harmonogram', 'Plan und Zeitplan', 'Plan y calendario', 'Piano e calendario'), 'plan', (0, 1), 1, None),
    'pages': (T('Sketch the pages', 'Szkice stron', 'Seiten skizzieren', 'Bocetos de las páginas', 'Bozzetti delle pagine'), 'design', (2, 0), 3, 'wireframe'),
    'webtext': (T('Texts for the pages', 'Teksty na strony', 'Texte für die Seiten', 'Textos de las páginas', 'Testi delle pagine'), 'text', (6,), 4, None),
    'webdesign': (T('Page design', 'Projekt stron', 'Seitendesign', 'Diseño de las páginas', 'Design delle pagine'), 'design', (2, 3), 5, 'phone'),
    'build': (T('Build the website', 'Budowa strony', 'Website bauen', 'Construir la web', 'Realizzare il sito'), 'build', (4, 5), 11, None),
    'test': (T('Test on phone and desktop', 'Testy na telefonie i komputerze', 'Test auf Handy und Rechner', 'Prueba en móvil y ordenador', 'Test su telefono e computer'), 'test', (5, 4), 2, None),
    'goods': (T('Photos of the products', 'Zdjęcia towarów', 'Fotos der Waren', 'Fotos de los artículos', 'Foto degli articoli'), 'photo', (7,), 5, 'contact-sheet'),
    'shopdesign': (T('Shop design', 'Projekt sklepu', 'Shopdesign', 'Diseño de la tienda', 'Design del negozio'), 'design', (2, 0), 5, 'phone'),
    'shopbuild': (T('Build the shop', 'Budowa sklepu', 'Shop bauen', 'Construir la tienda', 'Realizzare il negozio'), 'build', (5, 4), 13, None),
    'goodstext': (T('Texts for the products', 'Opisy towarów', 'Warentexte', 'Textos de los artículos', 'Testi degli articoli'), 'text', (6,), 5, None),
    'pay': (T('Payment and delivery', 'Płatności i dostawa', 'Zahlung und Versand', 'Pago y envío', 'Pagamento e consegna'), 'build', (4, 5), 4, None),
    'mood': (T('Mood board', 'Tablica nastroju', 'Moodboard', 'Panel de inspiración', 'Moodboard'), 'design', (0, 2), 2, 'moodboard'),
    'sketch': (T('Logo sketches', 'Szkice logo', 'Logoskizzen', 'Bocetos del logotipo', 'Bozzetti del logo'), 'design', (3, 2), 4, 'logo'),
    'colours': (T('Logo and colours', 'Logo i kolory', 'Logo und Farben', 'Logotipo y colores', 'Logo e colori'), 'design', (2, 3), 5, 'colours'),
    'guide': (T('Brand guide', 'Księga znaku', 'Markenhandbuch', 'Manual de marca', 'Manuale del marchio'), 'design', (2, 0), 4, 'icons'),
    'box': (T('Mock-up of the pack', 'Model opakowania', 'Packungsmodell', 'Maqueta del envase', 'Modello della confezione'), 'design', (3,), 3, 'box'),
    'labels': (T('Label design', 'Projekt etykiet', 'Etikettendesign', 'Diseño de etiquetas', 'Design delle etichette'), 'design', (3, 2), 6, 'labels'),
    'packtext': (T('Texts for the pack', 'Teksty na opakowanie', 'Packungstexte', 'Textos del envase', 'Testi della confezione'), 'text', (6,), 2, None),
    'print': (T('Files for the printer', 'Pliki do druku', 'Druckdaten', 'Archivos para imprenta', 'File per la stampa'), 'build', (2, 3), 2, None),
    'shoot': (T('Photo shoot', 'Sesja zdjęciowa', 'Fotoaufnahmen', 'Sesión de fotos', 'Servizio fotografico'), 'photo', (7,), 3, None),
    'retouch': (T('Choose and retouch', 'Wybór i retusz', 'Auswahl und Retusche', 'Selección y retoque', 'Scelta e ritocco'), 'photo', (7,), 5, 'contact-sheet'),
    'booktext': (T('Texts for the brochure', 'Teksty do broszury', 'Broschürentexte', 'Textos del folleto', 'Testi della brochure'), 'text', (6,), 4, None),
    'layout': (T('Brochure layout', 'Skład broszury', 'Broschürenlayout', 'Maquetación del folleto', 'Impaginazione della brochure'), 'design', (0, 3), 5, 'poster'),
    'standplan': (T('Model of the stand', 'Model stoiska', 'Standmodell', 'Maqueta del stand', 'Modello dello stand'), 'design', (3, 0), 5, 'stand-model'),
    'walls': (T('Graphics for the walls', 'Grafiki na ściany', 'Wandgrafiken', 'Gráficos de las paredes', 'Grafica delle pareti'), 'design', (2, 3), 5, 'colours'),
    'setup': (T('Set up at the fair', 'Montaż na targach', 'Aufbau auf der Messe', 'Montaje en la feria', 'Montaggio in fiera'), 'build', (1, 4), 2, None),
    'script': (T('Story of the film', 'Scenariusz filmu', 'Drehbuch', 'Guion del vídeo', 'Sceneggiatura del video'), 'text', (6,), 3, 'storyboard'),
    'filming': (T('Filming', 'Nagrania', 'Dreharbeiten', 'Grabación', 'Riprese'), 'photo', (7,), 4, None),
    'cut': (T('Cut and sound', 'Montaż i dźwięk', 'Schnitt und Ton', 'Montaje y sonido', 'Montaggio e audio'), 'photo', (7,), 6, None),
    'handover': (T('Handover to the client', 'Przekazanie klientowi', 'Übergabe an den Kunden', 'Entrega al cliente', 'Consegna al cliente'), 'plan', (1, 0), 1, None),
}
# title, steps (those in one group go side by side)
KINDS = {
    'web': (T('New website', 'Nowa strona', 'Neue Website', 'Nueva web', 'Nuovo sito'), [('plan',), ('pages', 'webtext'), ('webdesign',), ('build',), ('test',), ('handover',)]),
    'shop': (T('Online shop', 'Sklep internetowy', 'Onlineshop', 'Tienda en línea', 'Negozio online'), [('plan',), ('goods', 'shopdesign'), ('shopbuild', 'goodstext'), ('pay',), ('test',), ('handover',)]),
    'brand': (T('Brand and logo', 'Marka i logo', 'Marke und Logo', 'Marca y logotipo', 'Marchio e logo'), [('plan',), ('mood',), ('sketch',), ('colours',), ('guide',), ('handover',)]),
    'pack': (T('Packaging', 'Opakowania', 'Verpackung', 'Envases', 'Confezioni'), [('plan',), ('box',), ('labels', 'packtext'), ('print',), ('handover',)]),
    'photo': (T('Product photos', 'Zdjęcia produktów', 'Produktfotos', 'Fotos de producto', 'Foto dei prodotti'), [('plan',), ('shoot',), ('retouch',), ('handover',)]),
    'print': (T('Brochure', 'Broszura', 'Broschüre', 'Folleto', 'Brochure'), [('plan',), ('booktext',), ('layout',), ('print',), ('handover',)]),
    'stand': (T('Exhibition stand', 'Stoisko targowe', 'Messestand', 'Stand de feria', 'Stand fieristico'), [('plan',), ('standplan',), ('walls',), ('setup',), ('handover',)]),
    'film': (T('Short film', 'Krótki film', 'Kurzfilm', 'Vídeo corto', 'Breve video'), [('plan',), ('script',), ('filming',), ('cut',), ('handover',)]),
}
# client, kind, cover; in the order they began
COVER = {0: 'pack-coffee', 1: 'brand-tea', 2: 'shop-cycles', 3: 'pack-skincare', 4: 'pack-toys', 5: 'web-museum', 6: 'shop-ceramics', 7: 'pack-lemonade', 8: 'web-hotel', 9: 'photo-copper', 10: 'web-theatre', 11: 'shop-yarn', 12: 'brand-sailing', 13: 'brand-dairy', 14: 'photo-garden'}
OWN_COVER = {(0, 'web'): 'web-coffee', (2, 'stand'): 'stand', (10, 'film'): 'film', (8, 'print'): 'brochure'}
# a draft that shows the goods of the client themselves, not the usual picture of its step
OWN_DRAFT = {(3, 'contact-sheet'): 'pack-skincare', (7, 'contact-sheet'): 'pack-lemonade', (9, 'contact-sheet'): 'photo-copper', (12, 'contact-sheet'): 'brand-sailing',
             (3, 'labels'): 'pack-skincare', (9, 'labels'): 'photo-copper', (4, 'labels'): 'pack-toys', (0, 'labels'): 'pack-coffee', (4, 'storyboard'): 'pack-toys',
             (8, 'poster'): 'brochure', (13, 'stand-model'): 'brand-dairy', (0, 'stand-model'): 'pack-coffee', (14, 'stand-model'): 'photo-garden'}
# client and kind, in the order they began
PROJECTS = [(int(x.split('-')[0]), x.split('-')[1]) for x in (
    '5-web 1-pack 10-photo 12-brand 6-shop 13-pack 8-photo 4-brand 3-print 10-web 14-photo 7-brand 11-photo 2-print 0-brand 9-web 2-photo 5-film 3-brand 12-film 5-print 1-shop 14-print 12-photo '
    '8-brand 13-web 4-photo 10-print 7-stand 3-shop 1-photo 0-pack 11-brand 9-print 12-web 14-brand 13-film 4-web 2-brand 6-brand 0-photo 9-stand 11-print 7-web 1-print 10-brand 3-film 12-print '
    '9-brand 13-photo 4-pack 8-web 14-stand 0-stand 6-web 5-brand 2-shop 7-photo 11-web 1-brand 3-pack 6-photo 13-stand 9-pack 10-film 0-web 8-print 4-film 1-web 2-stand 3-photo 11-shop 7-pack 13-brand 14-web 6-print 9-photo 5-photo').split()]

# the monthly care of three clients fills the days between the projects: person, days, task
CARE_NAME = T('Monthly care', 'Stała opieka', 'Laufende Betreuung', 'Cuidado mensual', 'Assistenza mensile')
CARE = [(8, 18), (0, 20), (10, 22)]                             # client, last day of the month that is paid
CARE_TASKS = [
    (0, 2, 8, T('New pictures for the garden page', 'Nowe zdjęcia na stronę ogrodu', 'Neue Bilder für die Gartenseite', 'Fotos nuevas para la página del jardín', 'Nuove immagini per la pagina del giardino')),
    (0, 2, 0, T('Banner for the winter roast', 'Baner zimowej mieszanki', 'Banner für die Winterröstung', 'Banner del tueste de invierno', 'Banner per la tostatura invernale')),
    (0, 2, 10, T('Pictures for the season page', 'Grafiki na stronę sezonu', 'Bilder für die Spielzeitseite', 'Imágenes para la página de temporada', 'Immagini per la pagina della stagione')),
    (1, 1, 8, T('Plan the next month', 'Plan na kolejny miesiąc', 'Nächsten Monat planen', 'Planificar el próximo mes', 'Pianificare il mese prossimo')),
    (1, 1, 0, T('Shop figures, a short report', 'Liczby ze sklepu, krótki raport', 'Zahlen des Shops, Kurzbericht', 'Cifras de la tienda, informe breve', 'Numeri del negozio, breve rapporto')),
    (1, 1, 10, T('Collect the dates of the new season', 'Zebrać terminy nowego sezonu', 'Termine der neuen Spielzeit sammeln', 'Reunir las fechas de la nueva temporada', 'Raccogliere le date della nuova stagione')),
    (1, 1, 8, T('Go through the client’s wishes', 'Przejrzeć życzenia klienta', 'Wünsche des Kunden durchgehen', 'Repasar los deseos del cliente', 'Rivedere le richieste del cliente')),
    (2, 2, 10, T('Page for the spring programme', 'Strona programu wiosennego', 'Seite für das Frühlingsprogramm', 'Página del programa de primavera', 'Pagina del programma di primavera')),
    (2, 2, 8, T('Gift voucher', 'Bon podarunkowy', 'Geschenkgutschein', 'Vale regalo', 'Buono regalo')),
    (2, 1, 0, T('Icons for the brewing guide', 'Ikony do poradnika parzenia', 'Symbole für die Brühanleitung', 'Iconos de la guía de preparación', 'Icone per la guida alla preparazione')),
    (3, 2, 0, T('Drawing for the filter bags', 'Rysunek na torebki filtrów', 'Zeichnung für die Filterbeutel', 'Dibujo para las bolsas de filtros', 'Disegno per i sacchetti dei filtri')),
    (3, 2, 10, T('Poster for the family day', 'Plakat dnia rodzinnego', 'Plakat für den Familientag', 'Cartel del día de la familia', 'Manifesto per la giornata delle famiglie')),
    (3, 2, 8, T('Map of the walking paths', 'Mapa ścieżek spacerowych', 'Karte der Spazierwege', 'Mapa de los paseos', 'Mappa dei sentieri')),
    (4, 2, 8, T('Update the room page', 'Aktualizacja strony pokoi', 'Zimmerseite aktualisieren', 'Actualizar la página de habitaciones', 'Aggiornare la pagina delle camere')),
    (4, 2, 0, T('Faster start page', 'Szybsza strona główna', 'Schnellere Startseite', 'Página de inicio más rápida', 'Pagina iniziale più veloce')),
    (4, 2, 10, T('Calendar with filters', 'Kalendarz z filtrami', 'Kalender mit Filtern', 'Calendario con filtros', 'Calendario con filtri')),
    (5, 3, 10, T('New ticket page', 'Nowa strona biletów', 'Neue Ticketseite', 'Nueva página de entradas', 'Nuova pagina dei biglietti')),
    (5, 2, 8, T('Form for table bookings', 'Formularz rezerwacji stolika', 'Formular für Tischreservierung', 'Formulario para reservar mesa', 'Modulo per prenotare un tavolo')),
    (5, 3, 0, T('Coffee subscription in the shop', 'Abonament na kawę w sklepie', 'Kaffee-Abo im Shop', 'Suscripción de café en la tienda', 'Abbonamento al caffè nel negozio')),
    (5, 2, 10, T('Security updates', 'Aktualizacje bezpieczeństwa', 'Sicherheitsupdates', 'Actualizaciones de seguridad', 'Aggiornamenti di sicurezza')),
    (6, 2, 10, T('Three short texts for the news page', 'Trzy krótkie teksty do aktualności', 'Drei kurze Texte für die Neuigkeiten', 'Tres textos cortos para las noticias', 'Tre brevi testi per le novità')),
    (6, 2, 0, T('Texts for two new roasts', 'Teksty o dwóch nowych kawach', 'Texte für zwei neue Röstungen', 'Textos de dos tuestes nuevos', 'Testi per due nuove tostature')),
    (6, 2, 8, T('Texts for the winter offer', 'Teksty oferty zimowej', 'Texte für das Winterangebot', 'Textos de la oferta de invierno', 'Testi per l’offerta invernale')),
    (7, 2, 0, T('Photos of the new cups', 'Zdjęcia nowych filiżanek', 'Fotos der neuen Tassen', 'Fotos de las tazas nuevas', 'Foto delle nuove tazze')),
    (7, 2, 10, T('Photos of the rehearsal', 'Zdjęcia z próby', 'Fotos von der Probe', 'Fotos del ensayo', 'Foto della prova')),
    (7, 2, 8, T('Photos of breakfast', 'Zdjęcia śniadania', 'Fotos vom Frühstück', 'Fotos del desayuno', 'Foto della colazione')),
]

# -------------------------------------------------------------------- the calendar --


class _Plan:
    """Who does what on which day; a person has one planned task at a time."""

    def __init__(self):
        self.busy = [set() for _ in TEAM]
        for who, a, b, _kind, _state in AWAY:
            self.busy[who].update(range(a, b + 1))

    def free(self, who, d):
        return d not in self.busy[who] and d % 7 not in TEAM[who][3]

    def take(self, who, after, n, until):
        """The next n days of work in a row (days off lie between them), begun by `until`."""
        for first in range(after, until + 1):
            days, d = [], first
            while len(days) < n and d < first + 3 * n + 6:
                if self.free(who, d):
                    days.append(d)
                elif not days or d % 7 not in TEAM[who][3]:
                    break
                d += 1
            if len(days) == n:
                return days
        return None


@functools.lru_cache(maxsize=1)
def _build():
    """The projects with their tasks; the same on every day, because all days count from today."""
    R, plan, out = random.Random(26), _Plan(), []
    for n, (client, kind) in enumerate(PROJECTS):
        begin, tasks = BEGIN + round(n * GAP) + R.randint(0, 3), []
        for group in KINDS[kind][1]:
            ends = []
            for step in group:
                days = S[step][3]
                longer = R.random() < .16
                extra = R.randint(1, 2)
                real = days + (extra if longer and days > 2 else 0)
                best = None
                for who in S[step][2]:
                    got = plan.take(who, begin, real, begin + 60)
                    if got and (best is None or got[-1] + 2 < best[1][-1]):
                        best = (who, got)
                who, got = best
                plan.busy[who].update(got)
                tasks.append({'step': step, 'who': who, 'days': got, 'planned': days})
                ends.append(got[-1] + (R.randint(2, 4) if S[step][4] else 0))
            begin = max(ends) + 1
        out.append({'client': client, 'kind': kind, 'cover': OWN_COVER.get((client, kind), COVER[client]), 'tasks': tasks, 'lead': tasks[0]['who']})
    care = {}
    for k, (client, last) in enumerate(CARE):
        care[client] = {'client': client, 'kind': 'care', 'cover': OWN_COVER.get((client, 'web'), COVER[client]), 'tasks': [], 'lead': k % 2, 'until': last}
    for who, days, client, name in CARE_TASKS:
        # everybody has work today: the first task that is needed for it holds today, the others lie around it
        got = (plan.take(who, 0, days, 0) or plan.take(who, 0, 1, 0)) if plan.free(who, 0) else plan.take(who, -9, days, 90)
        if got[-1] > dict(CARE)[client]:
            continue                                    # no room this month
        plan.busy[who].update(got)
        care[client]['tasks'].append({'step': None, 'name': name, 'who': who, 'days': got, 'planned': len(got)})
    for c in care.values():
        c['tasks'].sort(key=lambda x: x['days'][0])
        out.append(c)
    return out


# --------------------------------------------------------------- what happened around it --

NOTES = {
    'plan': (T('Steps and days agreed', 'Ustalone kroki i terminy', 'Schritte und Termine abgestimmt', 'Pasos y fechas acordados', 'Passi e date concordati'), T('Call with the client', 'Rozmowa z klientem', 'Gespräch mit dem Kunden', 'Llamada con el cliente', 'Telefonata con il cliente'),
        T('List of open questions', 'Lista otwartych pytań', 'Liste offener Fragen', 'Lista de preguntas abiertas', 'Elenco delle domande aperte')),
    'design': (T('Two versions drawn', 'Dwie wersje narysowane', 'Zwei Varianten gezeichnet', 'Dos versiones dibujadas', 'Due versioni disegnate'),
        T('Colours and type tried out', 'Próby kolorów i pisma', 'Farben und Schrift ausprobiert', 'Pruebas de colores y letra', 'Prove di colori e caratteri'), T('Details cleaned up', 'Dopracowane szczegóły', 'Details bereinigt', 'Detalles pulidos', 'Dettagli rifiniti'),
        T('Client’s notes worked in', 'Wprowadzone uwagi klienta', 'Anmerkungen des Kunden eingearbeitet', 'Notas del cliente incorporadas', 'Note del cliente inserite')),
    'build': (T('Basic structure in place', 'Podstawowy szkielet gotowy', 'Grundgerüst steht', 'Estructura básica lista', 'Struttura di base pronta'), T('Start page and menu', 'Strona główna i menu', 'Startseite und Menü', 'Página de inicio y menú', 'Pagina iniziale e menu'),
        T('Small screens', 'Małe ekrany', 'Kleine Bildschirme', 'Pantallas pequeñas', 'Schermi piccoli'), T('Pictures and texts put in', 'Wstawione zdjęcia i teksty', 'Bilder und Texte eingesetzt', 'Imágenes y textos colocados', 'Immagini e testi inseriti')),
    'text': (T('First version written', 'Napisana pierwsza wersja', 'Erste Fassung geschrieben', 'Primera versión escrita', 'Prima versione scritta'), T('Shortened and checked', 'Skrócone i sprawdzone', 'Gekürzt und geprüft', 'Acortado y revisado', 'Accorciato e controllato'),
        T('Headlines', 'Nagłówki', 'Überschriften', 'Titulares', 'Titoli')),
    'photo': (T('Light and background set up', 'Ustawione światło i tło', 'Licht und Hintergrund aufgebaut', 'Luz y fondo montados', 'Luci e sfondo montati'), T('First half done', 'Pierwsza połowa gotowa', 'Erste Hälfte fertig', 'Primera mitad hecha', 'Prima metà fatta'),
        T('Best ones chosen', 'Wybrane najlepsze', 'Die besten ausgewählt', 'Elegidas las mejores', 'Scelte le migliori'), T('Colours matched', 'Dopasowane kolory', 'Farben angeglichen', 'Colores igualados', 'Colori uniformati')),
    'test': (T('Every page checked', 'Sprawdzona każda strona', 'Jede Seite durchgegangen', 'Revisadas todas las páginas', 'Controllate tutte le pagine'),
        T('Faults listed and fixed', 'Błędy spisane i usunięte', 'Fehler notiert und behoben', 'Fallos anotados y corregidos', 'Errori annotati e corretti')),
}
# what a client wanted on top, by kind of project: name, hours
EXTRAS = {
    'web': (T('One more language', 'Dodatkowa wersja językowa', 'Eine weitere Sprache', 'Un idioma más', 'Una lingua in più'), 18), 'shop': (T('Gift cards in the shop', 'Karty podarunkowe w sklepie', 'Geschenkkarten im Shop', 'Tarjetas regalo en la tienda', 'Carte regalo nel negozio'), 12),
    'brand': (T('Sign for the front door', 'Szyld nad drzwi', 'Schild für die Eingangstür', 'Rótulo para la puerta', 'Insegna per la porta'), 6), 'pack': (T('A gift box', 'Pudełko prezentowe', 'Eine Geschenkbox', 'Una caja de regalo', 'Una scatola regalo'), 10),
    'photo': (T('Ten more photos', 'Dziesięć dodatkowych zdjęć', 'Zehn weitere Fotos', 'Diez fotos más', 'Altre dieci foto'), 7), 'print': (T('A folded map', 'Składana mapa', 'Ein Faltplan', 'Un mapa plegable', 'Una mappa pieghevole'), 8),
    'stand': (T('A screen for the stand', 'Ekran na stoisko', 'Ein Bildschirm für den Stand', 'Una pantalla para el stand', 'Uno schermo per lo stand'), 5),
        'film': (T('A short version for the phone', 'Krótka wersja na telefon', 'Eine Kurzfassung fürs Handy', 'Una versión corta para el móvil', 'Una versione breve per il telefono'), 9),
}
# project, days since it was asked, state
OPEN_EXTRAS = [((1, 'web'), -4, 'asked'), ((11, 'shop'), -2, 'asked'), ((3, 'photo'), -9, 'asked'), ((2, 'stand'), -15, 'approved')]
LATE, OVER, WAITS = (1, 'web'), (3, 'photo'), (2, 'stand')              # past its day; over its hours; finished, the client has not said yes yet
# project, person, due, hours, state, urgent, task: the small things beside the planned work
TODOS = [
    ((7, 'pack'), 0, 0, 1, 'todo', True, T('Call the printer about the paper', 'Zadzwonić do drukarni w sprawie papieru', 'Druckerei wegen des Papiers anrufen', 'Llamar a la imprenta por el papel', 'Chiamare la tipografia per la carta')),
    ((11, 'shop'), 0, 0, 1, 'todo', False, T('Send the timetable to the client', 'Wysłać klientowi harmonogram', 'Dem Kunden den Zeitplan schicken', 'Enviar el calendario al cliente', 'Inviare il calendario al cliente')),
    ((13, 'brand'), 0, 0, 2, 'doing', False, T('Look through the mood board together', 'Wspólnie przejrzeć tablicę nastroju', 'Moodboard gemeinsam ansehen', 'Repasar juntos el panel de inspiración', 'Rivedere insieme la moodboard')),
    ((1, 'web'), 0, -1, 1, 'todo', True, T('Tell the client the new date', 'Podać klientowi nowy termin', 'Dem Kunden den neuen Termin nennen', 'Comunicar la nueva fecha al cliente', 'Comunicare al cliente la nuova data')),
    ((14, 'web'), 0, 1, 2, 'todo', False, T('Prepare the first meeting', 'Przygotować pierwsze spotkanie', 'Erstes Treffen vorbereiten', 'Preparar la primera reunión', 'Preparare il primo incontro')),
    ((8, 'care'), 0, 2, 1, 'waiting', False, T('Get the new opening times', 'Zdobyć nowe godziny otwarcia', 'Neue Öffnungszeiten besorgen', 'Pedir el nuevo horario', 'Avere i nuovi orari di apertura')),
    ((1, 'web'), 1, 1, 1, 'todo', False, T('Order the web address', 'Zamówić adres internetowy', 'Webadresse bestellen', 'Pedir el dominio', 'Ordinare il dominio')),
    ((3, 'photo'), 1, 2, 1, 'waiting', True, T('Ask for the final approval', 'Poprosić o ostateczną zgodę', 'Endgültige Zusage einholen', 'Pedir el visto bueno final', 'Chiedere l’ok definitivo')),
    ((2, 'stand'), 1, 0, 1, 'todo', False, T('Bring back the hired lamps', 'Oddać wypożyczone lampy', 'Geliehene Lampen zurückbringen', 'Devolver las lámparas alquiladas', 'Restituire le lampade a noleggio')),
    ((13, 'brand'), 2, 3, 2, 'todo', False, T('Collect examples of old labels', 'Zebrać stare etykiety', 'Alte Etiketten sammeln', 'Reunir etiquetas antiguas', 'Raccogliere le vecchie etichette')),
    ((7, 'pack'), 3, 1, 1, 'todo', False, T('Measure the smallest box', 'Zmierzyć najmniejsze pudełko', 'Die kleinste Schachtel messen', 'Medir la caja más pequeña', 'Misurare la scatola più piccola')),
    ((11, 'shop'), 5, 4, 2, 'todo', False, T('Choose the payment service', 'Wybrać operatora płatności', 'Zahlungsdienst auswählen', 'Elegir el servicio de pago', 'Scegliere il servizio di pagamento')),
    ((1, 'web'), 4, 0, 1, 'waiting', True, T('Get the password for the old website', 'Uzyskać hasło do starej strony', 'Passwort der alten Website besorgen', 'Pedir la contraseña de la web antigua', 'Avere la password del vecchio sito')),
    ((11, 'shop'), 7, -1, 1, 'todo', False, T('Return the borrowed yarn', 'Oddać pożyczoną włóczkę', 'Geliehenes Garn zurückgeben', 'Devolver la lana prestada', 'Restituire il filato in prestito')),
    ((6, 'print'), None, 6, 2, 'todo', False, T('Find somebody for the captions', 'Znaleźć osobę do podpisów zdjęć', 'Jemanden für die Bildtexte finden', 'Buscar a alguien para los pies de foto', 'Trovare qualcuno per le didascalie')),
    ((14, 'web'), None, 9, 3, 'todo', False, T('Sort the client’s photos', 'Uporządkować zdjęcia od klienta', 'Fotos des Kunden sortieren', 'Ordenar las fotos del cliente', 'Ordinare le foto del cliente')),
]
# drafts of the last days that no step brings along: project, picture, name, sent, state
OPEN_DRAFTS = [
    ((8, 'care'), 'phone', T('Room page, first draft', 'Strona pokoi, pierwszy szkic', 'Zimmerseite, erster Entwurf', 'Página de habitaciones, primer borrador', 'Pagina delle camere, prima bozza'), -1, 'sent'),
    ((7, 'pack'), 'labels', T('Three directions for the label', 'Trzy kierunki etykiety', 'Drei Richtungen für das Etikett', 'Tres líneas para la etiqueta', 'Tre idee per l’etichetta'), 0, 'sent'),
    ((10, 'care'), 'poster', T('Poster for the spring programme', 'Plakat programu wiosennego', 'Plakat zum Frühlingsprogramm', 'Cartel del programa de primavera', 'Manifesto del programma di primavera'), -2, 'changes'),
    ((0, 'care'), 'icons', T('Icons for the shop', 'Ikony do sklepu', 'Symbole für den Shop', 'Iconos de la tienda', 'Icone per il negozio'), -6, 'sent'),
]
KICKOFF, SHOW, LAST = T('Kick-off', 'Spotkanie na start', 'Auftakt', 'Reunión inicial', 'Riunione di avvio'), T('Drafts shown', 'Pokaz szkiców', 'Entwürfe zeigen', 'Presentación de borradores', 'Presentazione delle bozze'), T('Handover', 'Przekazanie', 'Übergabe', 'Entrega', 'Consegna')
# project, day, from, to, place, people, name: the meetings of today and the next days
MEETINGS = [
    (None, 0, '09:00', '09:20', 'studio', (0, 1, 2, 3, 4, 5, 6, 7), T('Start of the day together', 'Wspólny początek dnia', 'Gemeinsamer Start in den Tag', 'Inicio del día en equipo', 'Inizio della giornata insieme')),
    ((7, 'pack'), 0, '11:30', '12:15', 'video', (0, 3), T('Label ideas', 'Pomysły na etykietę', 'Ideen für das Etikett', 'Ideas para la etiqueta', 'Idee per l’etichetta')),
    ((1, 'web'), 0, '14:00', '14:45', 'video', (1, 4), T('Where the website stands', 'Stan prac nad stroną', 'Stand der Website', 'Estado de la web', 'A che punto è il sito')),
    ((13, 'brand'), 0, '15:30', '16:30', 'client', (0, 2), T('Mood board', 'Tablica nastroju', 'Moodboard', 'Panel de inspiración', 'Moodboard')),
    ((14, 'web'), 1, '10:00', '11:30', 'studio', (0, 1), KICKOFF),
    (None, 1, '13:00', '14:00', 'video', (1,), T('First talk, Farnlode Physio', 'Pierwsza rozmowa, Farnlode Physio', 'Erstgespräch, Farnlode Physio', 'Primera charla, Farnlode Physio', 'Primo colloquio, Farnlode Physio')),
    ((3, 'photo'), 2, '11:00', '11:45', 'client', (1, 7), LAST),
    ((11, 'shop'), 2, '14:00', '15:00', 'studio', (0, 6), T('Texts for the products', 'Opisy towarów', 'Warentexte', 'Textos de los artículos', 'Testi degli articoli')),
    ((10, 'care'), 5, '10:30', '11:15', 'client', (1, 2), T('Spring programme', 'Program wiosenny', 'Frühlingsprogramm', 'Programa de primavera', 'Programma di primavera')),
    ((8, 'care'), 7, '09:30', '10:15', 'video', (0, 4), T('Review of the month', 'Podsumowanie miesiąca', 'Rückblick auf den Monat', 'Repaso del mes', 'Il mese in sintesi')),
]
# firm, or client; what they want; stage, value, asked, next step on, person, where from
ENQUIRIES = [
    ('Farnlode Physio', 'web', 'talk', 9800, -6, 1, 1, 'recommended'), ('Cindermoss Candles', 'pack', 'offer', 5200, -12, 0, 0, 'website'), ('Wildenhurst Nursery', 'shop', 'new', 14500, -1, 0, 1, 'website'), ('Applegarrow Books', 'brand', 'talk', 7400, -9, -1, 0, 'fair'),
    ('Ravenlode Outdoor', 'photo', 'new', 4100, 0, 2, 0, 'recommended'), (7, 'film', 'offer', 6300, -8, 3, 1, 'client'), (12, 'shop', 'talk', 13200, -4, 4, 1, 'client'),
    (14, 'web', 'won', 15800, -24, None, 0, 'client'), (5, 'photo', 'won', 5600, -31, None, 0, 'client'), (6, 'print', 'won', 6900, -27, None, 0, 'client'), (13, 'brand', 'won', 8800, -36, None, 0, 'client'),
    ('Dapplecombe Riding School', 'web', 'lost', 8900, -44, None, 1, 'website'), ('Mossingford Village Hall', 'print', 'lost', 2600, -58, None, 1, 'fair'),
]
PARTS = [T('First invoice', 'Pierwsza faktura', 'Erste Rechnung', 'Primera factura', 'Prima fattura'), T('Second invoice', 'Druga faktura', 'Zweite Rechnung', 'Segunda factura', 'Seconda fattura'), T('Final invoice', 'Faktura końcowa', 'Schlussrechnung', 'Factura final', 'Fattura finale')]
CARE_BILL = T('Invoice for the month', 'Faktura za miesiąc', 'Monatsrechnung', 'Factura del mes', 'Fattura del mese')
BRIEF = {
    'web': T('A calm website that is easy to use on a phone.', 'Spokojna strona, wygodna na telefonie.', 'Eine ruhige Website, die am Handy leicht zu bedienen ist.', 'Una web tranquila y fácil de usar en el móvil.', 'Un sito sobrio, facile da usare sul telefono.'),
    'shop': T('A shop with about sixty products, simple to keep up to date.', 'Sklep z około sześćdziesięcioma towarami, łatwy w prowadzeniu.', 'Ein Shop mit rund sechzig Artikeln, einfach zu pflegen.', 'Una tienda con unos sesenta artículos, fácil de mantener.',
        'Un negozio con circa sessanta articoli, semplice da aggiornare.'),
    'brand': T('A new sign, colours and rules for using them.', 'Nowy znak, kolory i zasady ich użycia.', 'Ein neues Zeichen, Farben und Regeln dafür.', 'Un nuevo símbolo, colores y normas de uso.', 'Un nuovo segno, colori e regole d’uso.'),
    'pack': T('Packaging that looks like one family on the shelf.', 'Opakowania, które na półce wyglądają jak jedna rodzina.', 'Verpackungen, die im Regal zusammengehören.', 'Envases que forman una familia en el estante.', 'Confezioni che sullo scaffale sembrano una famiglia.'),
    'photo': T('Bright pictures for the website and for print.', 'Jasne zdjęcia na stronę i do druku.', 'Helle Bilder für Website und Druck.', 'Fotos luminosas para la web y la imprenta.', 'Immagini luminose per il sito e la stampa.'),
    'print': T('Twenty pages, more pictures than words.', 'Dwadzieścia stron, więcej zdjęć niż słów.', 'Zwanzig Seiten, mehr Bilder als Worte.', 'Veinte páginas, más imágenes que palabras.', 'Venti pagine, più immagini che parole.'),
    'stand': T('A small stand that two people can set up in a day.', 'Małe stoisko, które dwie osoby ustawią w jeden dzień.', 'Ein kleiner Stand, den zwei Personen an einem Tag aufbauen.', 'Un stand pequeño que dos personas montan en un día.',
        'Un piccolo stand che due persone montano in un giorno.'),
    'film': T('Ninety seconds, no voice-over, good on a phone.', 'Dziewięćdziesiąt sekund, bez lektora, dobre na telefonie.', 'Neunzig Sekunden, ohne Sprecher, gut am Handy.', 'Noventa segundos, sin locución, pensado para el móvil.', 'Novanta secondi, senza voce, adatto al telefono.'),
    'care': T('Small changes every month. Unused hours do not carry over.', 'Drobne zmiany co miesiąc. Niewykorzystane godziny nie przechodzą dalej.', 'Kleine Änderungen jeden Monat. Übrige Stunden verfallen.', 'Pequeños cambios cada mes. Las horas sobrantes no se acumulan.',
        'Piccole modifiche ogni mese. Le ore avanzate non si accumulano.'),
}


# ------------------------------------------------------------------------------ rows --


def day(n, at=''):
    return '@today' + (f'{n:+d}' if n else '') + (f'T{at}' if at else '')


def _clock(minutes):
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def _address(c):
    n = 4 + c * 17 % 93
    return {x: (lambda s: f'{n} {s}' if x == 'en' else f'{s} {n}')(STREETS[x].split('|')[c % 8]) for x in LANGS}


def rows(today):
    R, built = random.Random(5), _build()
    order = sorted(range(len(built)), key=lambda i: (built[i]['tasks'][0]['days'][0], i))
    out = {k: [] for k in ('projects', 'tasks', 'times', 'drafts', 'extras', 'meetings', 'payments')}
    at, asked = {}, {k: (since, state) for k, since, state in OPEN_EXTRAS}

    def meeting(project, d, start, end, place, people, name):
        row = {'name': name, 'people': list(people), 'start': day(d, start), 'end': day(d, end), 'place': place}
        if project is not None:
            row['project'] = [project]
        out['meetings'].append(row)

    def draft(project, picture, name, version, sent, state, answered, person):
        own = OWN_DRAFT.get((built[order[project]]['client'], picture))
        row = {'name': name, 'photo': f'project-{own}.jpg' if own else f'draft-{picture}.jpg', 'project': [project], 'person': [person], 'version': version, 'sent_on': day(sent), 'due': day(sent + 4), 'status': state}
        if answered is not None:
            row['answered_on'] = day(answered)
        out['drafts'].append(row)

    evenings = set()                                    # who is in a meeting at half past four of which day
    for n, i in enumerate(order):
        p = built[i]
        key, client, tasks = (p['client'], p['kind']), CLIENTS[p['client']][0], p['tasks']
        at[key] = n
        care = p['kind'] == 'care'
        title = CARE_NAME if care else KINDS[p['kind']][0]
        name = join(title, ', ', same(client))
        first, last, work_end = tasks[0]['days'][0], tasks[-1]['days'][-1], max(x['days'][-1] for x in tasks[:-1])
        finished = None if care or last >= -1 or key == WAITS else min(-1, last + R.randint(0, 2))
        slack, slip = R.randint(1, 6), R.random()
        promised = last + slack if finished is None or slip > .13 else finished - 1 - slack // 2
        if key == LATE:
            promised = -2
        status = 'done' if finished is not None else 'running' if care else 'planned' if first > 0 else 'client' if work_end < 0 else 'running'
        planned = sum(x['planned'] for x in tasks) * DAY_HOURS
        budget = 5 * round(planned * R.uniform(1.04, 1.18) / 5)
        if key == OVER:
            budget = 5 * (planned // 5) - 15
        if care:
            promised, budget = p['until'], 5 * round(planned * 1.15 / 5)
        price = 10 * round(budget * PRICE / 10)
        number = 0
        for x in tasks:
            days, step = x['days'], x['step']
            task_name, kind = (x['name'], 'design' if x['who'] in (0, 2, 3) else {1: 'plan', 4: 'build', 5: 'build', 6: 'text', 7: 'photo'}[x['who']]) if step is None else (S[step][0], S[step][1])
            full = join(task_name, ', ', same(client))
            if any(r['name']['en'] == full['en'] for r in out['tasks']):
                full = join(task_name, ', ', name)
            row = {'name': full, 'project': [n], 'person': [x['who']], 'kind': kind, 'start': day(days[0]), 'due': day(days[-1]), 'estimate': x['planned'] * DAY_HOURS, 'urgent': key == LATE and days[-1] >= 0,
                   'status': 'done' if days[-1] < 0 else 'doing' if days[0] <= 0 else 'todo'}
            t = len(out['tasks'])
            out['tasks'].append(row)
            for d in days:
                a, b, long, word = 9 * 60 + 15 * R.randint(-2, 2), 15 * R.randint(-2, 3), R.random(), R.random()
                if d > 0:
                    continue
                minutes = DAY_HOURS * 60 + b if d < 0 else 90 + 15 * int(long * 3)
                start = a if d < 0 else 8 * 60
                notes = NOTES[kind]
                out['times'].append({'name': notes[(number + int(word * 2)) % len(notes)], 'task': [t], 'person': [x['who']], 'start': day(d, _clock(start)), 'end': day(d, _clock(start + minutes)), 'hours': minutes / 60})
                number += 1
            # the client looks at it before the next step
            picture = S[step][4] if step else None
            twice, v1 = R.random() < .3, R.randint(1, 2)
            if picture and -90 <= days[-1] < 0:
                sent = days[-1]
                after = min((y['days'][0] for y in tasks if y['days'][0] > sent), default=sent + 4)
                yes = min(-1, after - 1) if after - 1 < 0 or after <= 1 else None
                if yes is not None and yes <= sent:
                    yes = sent + 1 if sent + 1 < 0 else None
                again = twice and yes is not None and yes - sent >= 3
                if again:
                    draft(n, picture, full, 1, sent, 'old', sent + v1, x['who'])
                    draft(n, picture, join(full, ', ', same('2')), 2, sent + v1 + 1 if sent + v1 + 1 < yes else yes, 'approved', yes, x['who'])
                else:
                    draft(n, picture, full, 1, sent, 'sent' if yes is None else 'approved', yes, x['who'])
        project = {'name': name, 'photo': f'project-{p["cover"]}.jpg', 'number': same(f'W-{401 + n}'), 'kind': p['kind'], 'client': [p['client']], 'status': status, 'lead': [p['lead']], 'start': day(first), 'end': day(promised), 'budget': budget, 'price': price, 'rate': RATE,
            'note': BRIEF[p['kind']]}
        if finished is not None:
            project['finished_on'] = day(finished)
        out['projects'].append(project)

        # ---- what the client wanted on top
        on_top, wish, amount = 0, R.random(), R.randint(0, 100)
        if not care:
            text, hours = EXTRAS[p['kind']]
            row = {'name': join(text, ', ', same(client)), 'project': [n], 'hours': hours, 'price': hours * PRICE}
            if key in asked:
                since, state = asked[key]
                row.update(status=state, asked_on=day(since))
                if state != 'asked':
                    row['answered_on'] = day(since + 2)
                out['extras'].append(row)
            elif finished is not None and wish < .34:
                since = first + (last - first) * amount // 100
                state = 'approved' if amount % 5 else 'refused'
                out['extras'].append({**row, 'status': state, 'asked_on': day(since - 3), 'answered_on': day(since)})
            on_top = sum(x['price'] for x in out['extras'] if x['project'] == [n] and x['status'] == 'approved')
        # ---- invoices
        shares, bills, early = [round(price * .4), round(price * .3)], [], [R.randint(-9, 3) for _ in range(3)]
        if care:
            bills = [(CARE_BILL, price, first + 1)]
        else:
            middle = tasks[len(tasks) // 2]['days'][0]
            bills = [(PARTS[0], shares[0], first + 1), (PARTS[1], shares[1], middle), (PARTS[2], price + on_top - sum(shares), finished + 1 if finished is not None else max(last, promised) + 2)]
        for k, (text, amount_, issued) in enumerate(bills):
            row = {'name': join(text, ', ', name), 'project': [n], 'amount': amount_, 'issue_on': day(issued), 'due': day(issued + 14)}
            late = (key, k) in LATE_MONEY
            if issued > 0:
                row['status'] = 'planned'
            elif issued + 14 < 0 and not late:
                row.update(status='paid', paid_on=day(min(-1, issued + 14 + early[k])))
            else:
                row['status'] = 'sent'
            out['payments'].append(row)
        # ---- meetings with the client
        if not care:
            who = [p['lead']] + ([tasks[1]['who']] if tasks[1]['who'] != p['lead'] else [])
            for text, d in ((KICKOFF, first), (LAST, last)):
                if (-45 <= d < 0 or d > 7) and not any((w, d) in evenings for w in who):
                    evenings.update((w, d) for w in who)
                    meeting(n, d, '16:45', '17:30', 'video' if n % 3 else 'client', who, join(text, ', ', same(client)))

    for key, who, due, hours, state, urgent, text in TODOS:
        out['tasks'].append({'name': join(text, ', ', same(CLIENTS[key[0]][0])), 'project': [at[key]], 'kind': 'plan', 'start': day(due), 'due': day(due), 'estimate': hours, 'status': state, 'urgent': urgent, **({'person': [who]} if who is not None else {})})
    for key, picture, text, sent, state in OPEN_DRAFTS:
        draft(at[key], picture, join(text, ', ', same(CLIENTS[key[0]][0])), 1, sent, state, sent + 1 if state == 'changes' else None, 2 if picture != 'labels' else 3)
    for key, d, a, b, place, people, text in MEETINGS:
        meeting(None if key is None else at[key], d, a, b, place, people, text if key is None else join(text, ', ', same(CLIENTS[key[0]][0])))

    clients, count = [], len(CLIENTS)
    for c, (name, line) in enumerate(CLIENTS):
        clients.append({'name': same(name), 'kind': line, 'photo': f'project-{COVER[c]}.jpg', 'contact': person(NAMES_FROM + c), 'phone': phone(675 + c), 'email': f'{name.split()[0].lower()}@client.example', 'address': _address(c)})
    enquiries = []
    for k, (who, want, stage, value, since, then, lead, source) in enumerate(ENQUIRIES):
        firm = CLIENTS[who][0] if isinstance(who, int) else who
        row = {'name': join(KINDS[want][0], ', ', same(firm)), 'firm': same(firm), 'kind': want, 'stage': stage, 'value': value, 'asked_on': day(since), 'person': [lead], 'source': source}
        if isinstance(who, int):
            row.update(client=[who], contact=clients[who]['contact'], phone=clients[who]['phone'], email=clients[who]['email'])
        else:
            row.update(contact=person(NAMES_FROM + count + k), phone=phone(695 + k), email=f'{firm.split()[0].lower()}@enquiry.example')
        if then is not None:
            row['next_on'] = day(then)
        enquiries.append(row)
    words = {'holiday': FREE, 'course': COURSE, 'dayoff': OFFDAY}
    return {
        'people': [{'name': name, 'role': role, 'job': job, 'photo': f'team-{n + 1}.jpg', 'week': WEEK, 'phone': phone(660 + n), 'email': f'team{n + 1}@wrenholt.example' if n else '@me.email'} for n, (name, role, job, _off) in enumerate(TEAM)],
        'clients': clients, 'enquiries': enquiries, **out,
        'absences': [{'name': join(words[kind], ', ', TEAM[who][0]), 'person': [who], 'start': day(a), 'end': day(b), 'kind': kind, 'status': state} for who, a, b, kind, state in AWAY],
        'months': _months(today, out),
    }


LATE_MONEY = {((10, 'film'), 2), ((8, 'print'), 2)}


def _days(token):
    return int(token[6:].split('T')[0] or 0)


def _months(today, out):
    """The twelve finished months, counted from the rows themselves."""
    def month_of(token):
        d = today + dt.timedelta(days=_days(token))
        return d.year * 12 + d.month - 1
    result, now = [], today.year * 12 + today.month - 1
    for back in range(12, 0, -1):
        y, m = divmod(now - back, 12)
        ended = [p for p in out['projects'] if 'finished_on' in p and month_of(p['finished_on']) == now - back]
        hours = sum(t['hours'] for t in out['times'] if month_of(t['start']) == now - back)
        result.append({'name': {x: f'{MONTHS[x][m]} {y}' for x in LANGS}, 'month': day((dt.date(y, m + 1, 1) - today).days), 'finished': len(ended), 'on_time': sum(_days(p['finished_on']) <= _days(p['end']) for p in ended),
                       'invoiced': sum(p['amount'] for p in out['payments'] if p['status'] != 'planned' and month_of(p['issue_on']) == now - back), 'hours': round(hours, 2), 'cost': round(hours * RATE)})
    return result
