# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/service.py -- T2662: Tarnbeck Heating & Cooling, a made-up service
# firm of eight people who look after boilers, heat pumps, air conditioning, ventilation and cold
# rooms in hotels, shops, offices and homes.
#
# Two weeks back and ten days ahead as a full calendar, twelve months as the history of every
# device, and the twelve finished months as figures. The story's "now" is eleven o'clock: whoever
# looks is on the second of four visits of the day.
#
# Rules, checked by scripts/test_story_service.py for 400 days in a row: nobody is in two places
# at once, and there is time to drive between two visits; nobody works on a day off; who does a
# visit can do it; no part is fitted before it has arrived; a ticket, its visits and its device
# say the same thing; two tickets are late, two wait for a part.
#
# The firm works seven days a week and everybody works five of them. The days off are counted from
# today, so the calendar is full on a Sunday too. About a person the story holds a name, a phone
# number, skills and working days. PURE.

import datetime as dt
import random
from collections import defaultdict

from .clinic import LANGS, MONTHS, T, join, person, phone, same

NAMES_FROM = 380                # the rental uses the made-up names before this one, production those from 520
NOW = 11 * 60
OPENS, CLOSES, DAY_MIN = 8 * 60, 16 * 60 + 30, 1440
DRIVE = 30
BACK, AHEAD, YEAR = 14, 10, 360
RATE = 64
WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')

# ------------------------------------------------------------------------------ team --

# name, role, skills, days off (days from today, repeated every week); the first one installs the template
TEAM = [
    (T('Nora Whitlam', 'Nora Witkowska', 'Nora Wittlich', 'Nora Vidal', 'Nora Vitali'), 'lead', ('boiler', 'heatpump', 'cooling', 'cold'), (4, 5)),
    (T('Owen Tranter', 'Oskar Trawka', 'Olaf Tranter', 'Óscar Trillo', 'Oscar Tranti'), 'technician', ('boiler', 'water', 'heatpump'), (2, 3)),
    (T('Freya Lindholt', 'Felicja Lindner', 'Freya Lindholz', 'Freya Linares', 'Freya Lindi'), 'technician', ('cooling', 'cold', 'heatpump'), (1, 2)),
    (T('Gordon Pask', 'Gustaw Pasek', 'Gordon Paschke', 'Gonzalo Pascual', 'Goffredo Pasca'), 'technician', ('vent', 'cooling', 'water'), (5, 6)),
    (T('Rafi Denholm', 'Rafał Denhof', 'Rafael Dehnholm', 'Rafael Dehesa', 'Raffaele Denti'), 'technician', ('boiler', 'vent', 'water'), (3, 4)),
    (T('Carys Hollin', 'Karina Holik', 'Karin Hollin', 'Carisa Hollín', 'Carisa Ollini'), 'technician', ('cold', 'cooling', 'vent'), (1, 6)),
    (T('Bernard Aske', 'Bernard Aksak', 'Bernhard Aske', 'Bernardo Asensio', 'Bernardo Ascani'), 'office', (), (5, 6)),
    (T('Tilda Marrow', 'Matylda Marosz', 'Tilda Marrow', 'Matilde Marro', 'Matilde Marrone'), 'stores', (), (3, 4)),
]
TECHS = range(6)
HOLIDAY = 5                     # this one is on holiday today
ABSENCES = [(5, -2, 4, 'holiday', 'approved'), (2, -9, -8, 'course', 'approved'), (4, 15, 21, 'holiday', 'approved'),
            (1, 24, 30, 'holiday', 'requested'), (3, 12, 12, 'course', 'approved'), (7, 33, 40, 'holiday', 'approved')]
ABSENCE = {'holiday': T('Holiday', 'Urlop', 'Urlaub', 'Vacaciones', 'Ferie'), 'course': T('Course', 'Szkolenie', 'Schulung', 'Curso', 'Corso')}

# --------------------------------------------------------------------------- devices --

# word, skill, months between two services, minutes of a service, models
KINDS = {
    'boiler': (T('Gas boiler', 'Kocioł gazowy', 'Gastherme', 'Caldera de gas', 'Caldaia a gas'), 'boiler', 12, 90, ('GB-18', 'GB-24', 'GB-30')),
    'boiler_plant': (T('Boiler plant', 'Kotłownia', 'Heizzentrale', 'Sala de calderas', 'Centrale termica'), 'boiler', 6, 90, ('GP-120', 'GP-200')),
    'heatpump': (T('Heat pump', 'Pompa ciepła', 'Wärmepumpe', 'Bomba de calor', 'Pompa di calore'), 'heatpump', 12, 90, ('HP-8', 'HP-12', 'HP-16')),
    'aircon': (T('Air conditioner', 'Klimatyzator', 'Klimagerät', 'Aire acondicionado', 'Climatizzatore'), 'cooling', 12, 60, ('AC-25', 'AC-35', 'AC-50')),
    'cassette': (T('Ceiling unit', 'Klimatyzator sufitowy', 'Deckengerät', 'Unidad de techo', 'Unità a soffitto'), 'cooling', 12, 60, ('CU-50', 'CU-71')),
    'ventilation': (T('Ventilation unit', 'Centrala wentylacyjna', 'Lüftungsgerät', 'Unidad de ventilación', 'Unità di ventilazione'), 'vent', 6, 120, ('VU-1500', 'VU-3000')),
    'coldroom': (T('Cold room', 'Chłodnia', 'Kühlraum', 'Cámara frigorífica', 'Cella frigorifera'), 'cold', 6, 90, ('CR-10', 'CR-20')),
    'cylinder': (T('Hot water cylinder', 'Zasobnik ciepłej wody', 'Warmwasserspeicher', 'Acumulador de agua', 'Bollitore'), 'water', 12, 60, ('WC-200', 'WC-300')),
    'pump': (T('Circulation pump', 'Pompa obiegowa', 'Umwälzpumpe', 'Bomba de circulación', 'Pompa di circolazione'), 'water', 12, 60, ('CP-25', 'CP-40')),
}
PLACES = {
    'cellar': T('Cellar', 'Piwnica', 'Keller', 'Sótano', 'Cantina'), 'roof': T('Roof', 'Dach', 'Dach', 'Azotea', 'Tetto'), 'kitchen': T('Kitchen', 'Kuchnia', 'Küche', 'Cocina', 'Cucina'),
    'reception': T('Reception', 'Recepcja', 'Empfang', 'Recepción', 'Reception'), 'office': T('Office', 'Biuro', 'Büro', 'Oficina', 'Ufficio'), 'yard': T('Yard', 'Podwórze', 'Hof', 'Patio', 'Cortile'),
    'garden': T('Garden', 'Ogród', 'Garten', 'Jardín', 'Giardino'), 'hall': T('Hall', 'Sala', 'Saal', 'Sala', 'Sala'), 'shop': T('Shop floor', 'Sala sprzedaży', 'Verkaufsraum', 'Zona de venta', 'Area vendita'),
    'store': T('Store room', 'Magazyn', 'Lagerraum', 'Almacén', 'Magazzino'), 'utility': T('Utility room', 'Pomieszczenie gospodarcze', 'Hauswirtschaftsraum', 'Cuarto de servicio', 'Locale di servizio'),
}

# name, kind, address, contract level, devices (kind, place)
FIRMS = [
    ('Hotel Brindlemoor', 'hotel', '2 Harbour Steps', 'full', (('boiler_plant', 'cellar'), ('ventilation', 'roof'), ('cassette', 'reception'), ('cassette', 'office'), ('cylinder', 'cellar'), ('pump', 'cellar'), ('coldroom', 'kitchen'))),
    ('Ashlingford Lodge', 'hotel', '1 Forest Road', 'full', (('heatpump', 'yard'), ('heatpump', 'garden'), ('cylinder', 'cellar'), ('ventilation', 'roof'), ('coldroom', 'kitchen'))),
    ('Hotel Saltmarrow', 'hotel', '18 Beach Road', 'plus', (('boiler_plant', 'cellar'), ('aircon', 'reception'), ('ventilation', 'roof'), ('cylinder', 'cellar'), ('pump', 'cellar'))),
    ('Ovenhart Bakery', 'food', '17 Market Square', 'full', (('coldroom', 'store'), ('ventilation', 'roof'), ('aircon', 'shop'), ('boiler', 'utility'))),
    ('Fairloch Fishmongers', 'food', '4 Quay Road', 'plus', (('coldroom', 'store'), ('coldroom', 'shop'), ('aircon', 'shop'))),
    ('Pellmere Foods', 'food', '60 Mill Lane', 'plus', (('coldroom', 'store'), ('coldroom', 'hall'), ('ventilation', 'roof'), ('heatpump', 'yard'))),
    ('Cobblewick Cafe', 'food', '5 Church Lane', 'basic', (('aircon', 'shop'), ('coldroom', 'kitchen'), ('boiler', 'utility'))),
    ('Hestlewood Brewery', 'food', '33 Canal Street', 'plus', (('coldroom', 'hall'), ('boiler_plant', 'cellar'), ('pump', 'cellar'), ('ventilation', 'roof'))),
    ('Quillbrook Offices', 'office', '12 Station Parade', 'plus', (('cassette', 'office'), ('cassette', 'reception'), ('cassette', 'hall'), ('ventilation', 'roof'), ('heatpump', 'roof'))),
    ('Copperdyke Studios', 'office', '9 Theatre Row', 'basic', (('aircon', 'office'), ('aircon', 'hall'), ('boiler', 'utility'))),
    ('Marrenfold Print', 'office', '41 Foundry Road', 'basic', (('ventilation', 'roof'), ('aircon', 'hall'), ('boiler', 'utility'), ('pump', 'utility'))),
    ('Velmore Cinema', 'public', '22 High Street', 'plus', (('ventilation', 'roof'), ('cassette', 'reception'), ('boiler_plant', 'cellar'), ('ventilation', 'hall'))),
    ('Thornevale Sports Hall', 'public', '3 Park Avenue', 'basic', (('boiler_plant', 'cellar'), ('ventilation', 'roof'), ('cylinder', 'cellar'), ('pump', 'cellar'))),
    ('Skellbrook Library', 'public', '14 College Walk', 'basic', (('heatpump', 'yard'), ('ventilation', 'roof'), ('cassette', 'hall'))),
    ('Dunmarsh Garden Centre', 'shop', '70 Orchard Road', None, (('boiler', 'utility'), ('aircon', 'shop'), ('pump', 'utility'))),
    ('Wrenfield Flower Shop', 'shop', '8 Bridge Street', None, (('aircon', 'shop'), ('coldroom', 'store'))),
]
STREETS = ('Rowan Close', 'Meadow Way', 'Elm Grove', 'Hazel Lane', 'Willow Rise', 'Cherry Walk')
HOMES = [(('boiler', 'utility'),), (('heatpump', 'garden'), ('cylinder', 'utility')), (('aircon', 'office'),), (('boiler', 'utility'), ('cylinder', 'utility')), (('heatpump', 'garden'),), (('boiler', 'cellar'),),
         (('aircon', 'office'), ('boiler', 'utility')), (('heatpump', 'garden'), ('cylinder', 'cellar')), (('boiler', 'utility'),), (('boiler', 'cellar'), ('pump', 'cellar')), (('heatpump', 'yard'),), (('aircon', 'hall'),),
         (('boiler', 'utility'),), (('heatpump', 'garden'), ('aircon', 'office')), (('boiler', 'cellar'), ('cylinder', 'cellar')), (('boiler', 'utility'),), (('heatpump', 'garden'),), (('aircon', 'office'), ('cylinder', 'utility')),
         (('boiler', 'utility'),), (('heatpump', 'yard'), ('pump', 'utility'))]
HOME_COUNT = 84
# visits a year, answer in days, price of a year
LEVELS = {'basic': (1, 3, 690), 'plus': (2, 2, 1480), 'full': (4, 1, 3250)}

# ----------------------------------------------------------------------------- parts --

SUPPLIERS = [('Oakhurst Heating Parts', 2), ('Farrowgate Cooling Supply', 3), ('Millrace Air Filters', 2), ('Teasdale Controls Trade', 4)]
# word, photo, for, price, minimum, free today, supplier, shelf
PARTS = {
    'filter': (T('Air filter, pleated', 'Filtr powietrza, plisowany', 'Luftfilter, plissiert', 'Filtro de aire plisado', 'Filtro aria plissettato'), 'part-filter', 'vent', 24, 12, 31, 2, 'A-01'),
    'filter-small': (T('Filter for a ceiling unit', 'Filtr do klimatyzatora', 'Filter für Deckengerät', 'Filtro para unidad de techo', 'Filtro per unità a soffitto'), 'part-filter', 'cooling', 14, 10, 26, 2, 'A-02'),
    'belt': (T('Fan belt', 'Pasek klinowy', 'Keilriemen', 'Correa del ventilador', 'Cinghia del ventilatore'), 'part-seal', 'vent', 18, 4, 9, 2, 'A-03'),
    'fan-motor': (T('Fan motor, heat pump', 'Silnik wentylatora, pompa ciepła', 'Lüftermotor, Wärmepumpe', 'Motor de ventilador, bomba de calor', 'Motore ventola, pompa di calore'), 'part-fan-motor', 'heatpump', 186, 2, 3, 1, 'B-01'),
    'fan-motor-vent': (T('Fan motor, ventilation', 'Silnik wentylatora, wentylacja', 'Lüftermotor, Lüftung', 'Motor de ventilador, ventilación', 'Motore ventola, ventilazione'), 'part-fan-motor', 'vent', 264, 1, 0, 1, 'B-02'),
    'fan-cold': (T('Fan, cold room', 'Wentylator, chłodnia', 'Lüfter, Kühlraum', 'Ventilador, cámara frigorífica', 'Ventola, cella frigorifera'), 'part-fan-motor', 'cold', 98, 2, 5, 1, 'B-03'),
    'pump-25': (T('Circulation pump 25', 'Pompa obiegowa 25', 'Umwälzpumpe 25', 'Bomba de circulación 25', 'Pompa di circolazione 25'), 'part-pump', 'water', 142, 2, 4, 0, 'C-01'),
    'pump-40': (T('Circulation pump 40', 'Pompa obiegowa 40', 'Umwälzpumpe 40', 'Bomba de circulación 40', 'Pompa di circolazione 40'), 'part-pump', 'water', 268, 1, 2, 0, 'C-02'),
    'valve': (T('Three-way valve', 'Zawór trójdrogowy', 'Dreiwegeventil', 'Válvula de tres vías', 'Valvola a tre vie'), 'part-valve', 'boiler', 74, 3, 7, 0, 'C-03'),
    'safety-valve': (T('Safety valve', 'Zawór bezpieczeństwa', 'Sicherheitsventil', 'Válvula de seguridad', 'Valvola di sicurezza'), 'part-valve', 'water', 32, 4, 2, 0, 'C-04'),
    'electrode': (T('Ignition electrode', 'Elektroda zapłonowa', 'Zündelektrode', 'Electrodo de encendido', 'Elettrodo di accensione'), 'part-electrode', 'boiler', 21, 6, 14, 0, 'D-01'),
    'seal': (T('Seal kit, boiler', 'Zestaw uszczelek, kocioł', 'Dichtungssatz, Therme', 'Juego de juntas, caldera', 'Kit guarnizioni, caldaia'), 'part-seal', 'boiler', 16, 10, 33, 0, 'D-02'),
    'door-seal': (T('Door seal, cold room', 'Uszczelka drzwi, chłodnia', 'Türdichtung, Kühlraum', 'Junta de puerta, cámara', 'Guarnizione porta, cella'), 'part-seal', 'cold', 58, 2, 4, 1, 'D-03'),
    'board': (T('Control board, ceiling unit', 'Płyta sterująca, klimatyzator', 'Steuerplatine, Deckengerät', 'Placa de control, unidad de techo', 'Scheda di controllo, unità a soffitto'), 'part-board', 'cooling', 212, 1, 0, 3, 'E-01'),
    'board-boiler': (T('Control board, boiler', 'Płyta sterująca, kocioł', 'Steuerplatine, Therme', 'Placa de control, caldera', 'Scheda di controllo, caldaia'), 'part-board', 'boiler', 178, 1, 2, 3, 'E-02'),
    'sensor': (T('Temperature sensor', 'Czujnik temperatury', 'Temperaturfühler', 'Sonda de temperatura', 'Sonda di temperatura'), 'part-sensor', 'heatpump', 19, 6, 17, 3, 'E-03'),
    'contactor': (T('Contactor', 'Stycznik', 'Schütz', 'Contactor', 'Contattore'), 'part-board', 'cold', 36, 3, 8, 3, 'E-04'),
    'drain-pump': (T('Condensate pump', 'Pompka skroplin', 'Kondensatpumpe', 'Bomba de condensados', 'Pompa condensa'), 'part-pump', 'cooling', 67, 2, 1, 1, 'E-05'),
}
PART = {k: i for i, k in enumerate(PARTS)}

# ----------------------------------------------------------------- what goes wrong --

# per kind of device: title, what the customer says, what was done, parts, photo before, photo after
FAULTS = {
    'boiler': [
        (T('No heating since this morning', 'Od rana nie ma ogrzewania', 'Seit heute früh keine Heizung', 'Sin calefacción desde esta mañana', 'Niente riscaldamento da stamattina'),
         T('The boiler tries to start and stops again.', 'Kocioł próbuje się włączyć i gaśnie.', 'Die Therme versucht zu starten und geht wieder aus.', 'La caldera intenta arrancar y se para.', 'La caldaia prova a partire e si ferma.'),
         T('Ignition electrode replaced, burner cleaned, test run without fault.', 'Wymieniono elektrodę zapłonową, wyczyszczono palnik, rozruch bez usterki.', 'Zündelektrode ersetzt, Brenner gereinigt, Probelauf ohne Störung.',
           'Electrodo de encendido cambiado, quemador limpio, prueba sin fallos.', 'Elettrodo di accensione sostituito, bruciatore pulito, prova senza guasti.'), ('electrode',), 'device-boiler', 'work-clean-burner'),
        (T('Water under the boiler', 'Woda pod kotłem', 'Wasser unter der Therme', 'Agua debajo de la caldera', 'Acqua sotto la caldaia'),
         T('It drips slowly, a bucket is standing there.', 'Powoli kapie, stoi tam wiadro.', 'Es tropft langsam, ein Eimer steht darunter.', 'Gotea despacio, hay un cubo debajo.', 'Gocciola piano, sotto c’è un secchio.'),
         T('Seal replaced, joint tightened, dry after 30 minutes under pressure.', 'Wymieniono uszczelkę, dokręcono złącze, po 30 minutach pod ciśnieniem sucho.', 'Dichtung ersetzt, Verbindung nachgezogen, nach 30 Minuten unter Druck trocken.',
           'Junta cambiada, unión apretada, seca tras 30 minutos con presión.', 'Guarnizione sostituita, raccordo stretto, asciutto dopo 30 minuti in pressione.'), ('seal',), 'fault-leak', 'work-clean-burner')],
    'boiler_plant': [
        (T('Rooms on the top floor stay cold', 'Pokoje na ostatnim piętrze są zimne', 'Zimmer im obersten Stock bleiben kalt', 'Las habitaciones de arriba siguen frías', 'Le camere all’ultimo piano restano fredde'),
         T('The lower floors are warm.', 'Na niższych piętrach jest ciepło.', 'In den unteren Stockwerken ist es warm.', 'Las plantas inferiores están calientes.', 'I piani inferiori sono caldi.'),
         T('Three-way valve replaced, system bled, flow checked on every floor.', 'Wymieniono zawór trójdrogowy, odpowietrzono instalację, sprawdzono przepływ na każdym piętrze.', 'Dreiwegeventil ersetzt, Anlage entlüftet, Durchfluss auf jedem Stock geprüft.',
           'Válvula de tres vías cambiada, sistema purgado, caudal revisado en cada planta.', 'Valvola a tre vie sostituita, impianto sfiatato, portata controllata a ogni piano.'), ('valve',), 'fault-rust', 'device-boiler-plant')],
    'heatpump': [
        (T('The outdoor unit is iced over', 'Jednostka zewnętrzna jest oblodzona', 'Das Außengerät ist vereist', 'La unidad exterior está helada', 'L’unità esterna è ghiacciata'),
         T('The fan does not turn, the house is getting cold.', 'Wentylator się nie kręci, robi się zimno.', 'Der Lüfter dreht nicht, es wird kalt.', 'El ventilador no gira, empieza a hacer frío.', 'La ventola non gira, comincia a fare freddo.'),
         T('Ice removed, fan motor replaced, defrost cycle checked twice.', 'Usunięto lód, wymieniono silnik wentylatora, dwa razy sprawdzono odszranianie.', 'Eis entfernt, Lüftermotor ersetzt, Abtauung zweimal geprüft.',
           'Hielo retirado, motor del ventilador cambiado, desescarche revisado dos veces.', 'Ghiaccio rimosso, motore della ventola sostituito, sbrinamento controllato due volte.'), ('fan-motor',), 'fault-ice', 'work-gauges'),
        (T('Hot water is only lukewarm', 'Ciepła woda jest tylko letnia', 'Warmwasser ist nur lauwarm', 'El agua caliente sale tibia', 'L’acqua calda è solo tiepida'),
         T('Since the weekend, mostly in the morning.', 'Od weekendu, głównie rano.', 'Seit dem Wochenende, meist morgens.', 'Desde el fin de semana, sobre todo por la mañana.', 'Dal fine settimana, soprattutto al mattino.'),
         T('Temperature sensor replaced, hot water programme set again.', 'Wymieniono czujnik temperatury, ustawiono program ciepłej wody.', 'Temperaturfühler ersetzt, Warmwasserprogramm neu eingestellt.',
           'Sonda de temperatura cambiada, programa de agua caliente ajustado.', 'Sonda di temperatura sostituita, programma acqua calda reimpostato.'), ('sensor',), 'device-heatpump', 'work-gauges')],
    'aircon': [
        (T('Water drips from the indoor unit', 'Z jednostki wewnętrznej kapie woda', 'Aus dem Innengerät tropft Wasser', 'Gotea agua de la unidad interior', 'Gocciola acqua dall’unità interna'),
         T('Only when it runs for more than an hour.', 'Tylko gdy pracuje dłużej niż godzinę.', 'Nur wenn es länger als eine Stunde läuft.', 'Solo cuando funciona más de una hora.', 'Solo quando funziona per più di un’ora.'),
         T('Condensate pump replaced, drain rinsed, tested with two litres of water.', 'Wymieniono pompkę skroplin, przepłukano odpływ, sprawdzono dwoma litrami wody.', 'Kondensatpumpe ersetzt, Ablauf gespült, mit zwei Litern Wasser geprüft.',
           'Bomba de condensados cambiada, desagüe limpio, probado con dos litros de agua.', 'Pompa condensa sostituita, scarico pulito, provato con due litri d’acqua.'), ('drain-pump',), 'device-aircon', 'work-gauges'),
        (T('The unit does not cool any more', 'Urządzenie przestało chłodzić', 'Das Gerät kühlt nicht mehr', 'El equipo ya no enfría', 'L’apparecchio non raffredda più'),
         T('It blows, but the air is warm.', 'Dmucha, ale powietrze jest ciepłe.', 'Es bläst, aber die Luft ist warm.', 'Sopla, pero el aire sale caliente.', 'Soffia, ma l’aria è calda.'),
         T('Contactor replaced, pressures measured, cools down to 18 degrees.', 'Wymieniono stycznik, zmierzono ciśnienia, chłodzi do 18 stopni.', 'Schütz ersetzt, Drücke gemessen, kühlt bis auf 18 Grad.',
             'Contactor cambiado, presiones medidas, enfría hasta 18 grados.', 'Contattore sostituito, pressioni misurate, raffredda fino a 18 gradi.'),
         ('contactor',), 'fault-burnt-contact', 'work-gauges')],
    'cassette': [
        (T('Stain on the ceiling beside the unit', 'Plama na suficie obok urządzenia', 'Fleck an der Decke neben dem Gerät', 'Mancha en el techo junto al equipo', 'Macchia sul soffitto accanto all’unità'),
         T('It has grown since last week.', 'Od zeszłego tygodnia urosła.', 'Er ist seit letzter Woche größer geworden.', 'Ha crecido desde la semana pasada.', 'È cresciuta dalla settimana scorsa.'),
         T('Drain cleared, condensate pump replaced, ceiling dries by itself.', 'Udrożniono odpływ, wymieniono pompkę skroplin, sufit wyschnie sam.', 'Ablauf frei gemacht, Kondensatpumpe ersetzt, die Decke trocknet von selbst.',
           'Desagüe despejado, bomba de condensados cambiada, el techo se seca solo.', 'Scarico liberato, pompa condensa sostituita, il soffitto si asciuga da solo.'), ('drain-pump',), 'fault-water-stain', 'device-cassette')],
    'ventilation': [
        (T('Loud noise from the fan', 'Głośny hałas z wentylatora', 'Lautes Geräusch vom Ventilator', 'Ruido fuerte del ventilador', 'Rumore forte dal ventilatore'),
         T('It squeaks when it starts.', 'Piszczy przy starcie.', 'Es quietscht beim Anlaufen.', 'Chirría al arrancar.', 'Stride all’avvio.'),
         T('Fan belt replaced and tightened, bearings greased.', 'Wymieniono i naciągnięto pasek, nasmarowano łożyska.', 'Keilriemen ersetzt und gespannt, Lager geschmiert.', 'Correa cambiada y tensada, cojinetes engrasados.', 'Cinghia sostituita e tesa, cuscinetti ingrassati.'),
         ('belt',), 'device-ventilation', 'work-new-filter'),
        (T('Hardly any air in the room', 'Prawie nie ma nawiewu', 'Kaum Luft im Raum', 'Casi no llega aire a la sala', 'Quasi niente aria nella sala'),
         T('The filter light has been on for some time.', 'Od pewnego czasu świeci się lampka filtra.', 'Die Filterlampe leuchtet seit einiger Zeit.', 'El aviso del filtro lleva tiempo encendido.', 'La spia del filtro è accesa da tempo.'),
         T('Two filters replaced, air flow measured, light reset.', 'Wymieniono dwa filtry, zmierzono przepływ, skasowano lampkę.', 'Zwei Filter ersetzt, Luftmenge gemessen, Lampe zurückgesetzt.',
             'Dos filtros cambiados, caudal medido, aviso borrado.', 'Due filtri sostituiti, portata misurata, spia azzerata.'),
         ('filter', 'filter'), 'fault-dirty-filter', 'work-new-filter')],
    'coldroom': [
        (T('Cold room is too warm', 'W chłodni jest za ciepło', 'Kühlraum ist zu warm', 'La cámara está demasiado caliente', 'La cella è troppo calda'),
         T('It shows 9 degrees instead of 4.', 'Pokazuje 9 stopni zamiast 4.', 'Er zeigt 9 Grad statt 4.', 'Marca 9 grados en lugar de 4.', 'Segna 9 gradi invece di 4.'),
         T('Fan replaced, ice removed, back at 4 degrees after one hour.', 'Wymieniono wentylator, usunięto lód, po godzinie znów 4 stopnie.', 'Lüfter ersetzt, Eis entfernt, nach einer Stunde wieder 4 Grad.',
             'Ventilador cambiado, hielo retirado, de nuevo a 4 grados en una hora.', 'Ventola sostituita, ghiaccio rimosso, di nuovo a 4 gradi dopo un’ora.'),
         ('fan-cold',), 'device-coldroom', 'work-gauges'),
        (T('Door does not close tightly', 'Drzwi nie domykają się', 'Tür schließt nicht dicht', 'La puerta no cierra bien', 'La porta non chiude bene'),
         T('There is water on the floor in the morning.', 'Rano na podłodze jest woda.', 'Morgens steht Wasser auf dem Boden.', 'Por la mañana hay agua en el suelo.', 'Al mattino c’è acqua sul pavimento.'),
         T('Door seal replaced, hinge adjusted.', 'Wymieniono uszczelkę drzwi, wyregulowano zawias.', 'Türdichtung ersetzt, Scharnier eingestellt.', 'Junta de la puerta cambiada, bisagra ajustada.', 'Guarnizione della porta sostituita, cerniera regolata.'),
         ('door-seal',), 'device-coldroom', 'device-coldroom')],
    'cylinder': [
        (T('Safety valve keeps dripping', 'Zawór bezpieczeństwa stale kapie', 'Sicherheitsventil tropft ständig', 'La válvula de seguridad gotea', 'La valvola di sicurezza gocciola'),
         T('Day and night, about a cup an hour.', 'Dzień i noc, około szklanki na godzinę.', 'Tag und Nacht, etwa eine Tasse pro Stunde.', 'Día y noche, una taza por hora.', 'Giorno e notte, circa una tazza all’ora.'),
         T('Safety valve replaced, pressure set.', 'Wymieniono zawór bezpieczeństwa, ustawiono ciśnienie.', 'Sicherheitsventil ersetzt, Druck eingestellt.', 'Válvula de seguridad cambiada, presión ajustada.', 'Valvola di sicurezza sostituita, pressione regolata.'),
         ('safety-valve',), 'fault-rust', 'device-cylinder')],
    'pump': [
        (T('The pump hums and does not turn', 'Pompa buczy i się nie kręci', 'Die Pumpe brummt und dreht nicht', 'La bomba zumba y no gira', 'La pompa ronza e non gira'),
         T('The radiators are getting cold.', 'Grzejniki stygną.', 'Die Heizkörper werden kalt.', 'Los radiadores se enfrían.', 'I radiatori si raffreddano.'),
         T('Pump replaced, system filled and bled.', 'Wymieniono pompę, napełniono i odpowietrzono instalację.', 'Pumpe ersetzt, Anlage gefüllt und entlüftet.', 'Bomba cambiada, sistema llenado y purgado.', 'Pompa sostituita, impianto riempito e sfiatato.'),
         ('pump-25',), 'device-pump', 'work-new-pump')],
}
SERVICE_WORD = T('Service', 'Przegląd', 'Wartung', 'Mantenimiento', 'Manutenzione')
INSTALL_WORD = T('Installation', 'Montaż', 'Einbau', 'Instalación', 'Installazione')
SERVICE_TEXT = T('Regular service, agreed with the customer.', 'Okresowy przegląd, uzgodniony z klientem.', 'Regelmäßige Wartung, mit dem Kunden abgestimmt.', 'Mantenimiento periódico, acordado con el cliente.', 'Manutenzione periodica, concordata con il cliente.')
SERVICE_DONE = T('Service done as on the checklist, no fault found.', 'Przegląd wykonany według listy, bez usterek.', 'Wartung nach Checkliste erledigt, keine Mängel.', 'Mantenimiento hecho según la lista, sin fallos.', 'Manutenzione eseguita secondo la lista, nessun difetto.')
INSTALL_TEXT = T('New device: fit it, connect it, start it and show it to the customer.', 'Nowe urządzenie: montaż, podłączenie, uruchomienie i pokazanie klientowi.', 'Neues Gerät: einbauen, anschließen, in Betrieb nehmen und dem Kunden zeigen.',
                 'Equipo nuevo: montar, conectar, poner en marcha y enseñar al cliente.', 'Nuovo apparecchio: montare, collegare, avviare e mostrare al cliente.')
INSTALL_STEP = [T('Old unit out, new unit in place.', 'Stare urządzenie zdjęte, nowe na miejscu.', 'Altes Gerät ausgebaut, neues steht.', 'Equipo antiguo fuera, nuevo en su sitio.', 'Vecchio apparecchio tolto, nuovo in posizione.'),
                T('Pipes and cables connected.', 'Podłączono rury i kable.', 'Rohre und Kabel angeschlossen.', 'Tubos y cables conectados.', 'Tubi e cavi collegati.'),
                T('Started, settings explained to the customer.', 'Uruchomiono, ustawienia omówione z klientem.', 'In Betrieb genommen, Einstellungen erklärt.', 'Puesto en marcha, ajustes explicados al cliente.', 'Avviato, impostazioni spiegate al cliente.')]
PART_NEEDED = T('Fault found, a part is missing. It is ordered, we come back.', 'Znaleziono usterkę, brakuje części. Zamówiona, wrócimy.', 'Fehler gefunden, ein Teil fehlt. Es ist bestellt, wir kommen wieder.',
                'Fallo encontrado, falta una pieza. Está pedida, volveremos.', 'Guasto trovato, manca un pezzo. È ordinato, torneremo.')
SERVICE_PARTS = {'boiler': ('seal',), 'boiler_plant': ('seal', 'electrode'), 'ventilation': ('filter', 'filter'), 'cassette': ('filter-small',)}

# the checklist by skill
CHECKS = {
    'boiler': [T('Gas switched off and secured', 'Gaz zamknięty i zabezpieczony', 'Gas abgestellt und gesichert', 'Gas cerrado y asegurado', 'Gas chiuso e in sicurezza'), T('Burner cleaned', 'Palnik wyczyszczony', 'Brenner gereinigt', 'Quemador limpio', 'Bruciatore pulito'),
               T('Seals checked', 'Uszczelki sprawdzone', 'Dichtungen geprüft', 'Juntas revisadas', 'Guarnizioni controllate'), T('Exhaust measured', 'Spaliny zmierzone', 'Abgas gemessen', 'Gases medidos', 'Fumi misurati'),
                   T('Water pressure noted', 'Ciśnienie wody zapisane', 'Wasserdruck notiert', 'Presión del agua anotada', 'Pressione dell’acqua annotata')],
    'heatpump': [T('Power off and secured', 'Zasilanie wyłączone i zabezpieczone', 'Strom aus und gesichert', 'Corriente cortada y asegurada', 'Corrente staccata e in sicurezza'),
        T('Fan and grille clean', 'Wentylator i kratka czyste', 'Lüfter und Gitter sauber', 'Ventilador y rejilla limpios', 'Ventola e griglia pulite'),
                 T('Defrost cycle tested', 'Odszranianie sprawdzone', 'Abtauung geprüft', 'Desescarche probado', 'Sbrinamento provato'), T('Pressures measured', 'Ciśnienia zmierzone', 'Drücke gemessen', 'Presiones medidas', 'Pressioni misurate'),
                     T('Settings explained to the customer', 'Ustawienia omówione z klientem', 'Einstellungen dem Kunden erklärt', 'Ajustes explicados al cliente', 'Impostazioni spiegate al cliente')],
    'cooling': [T('Power off and secured', 'Zasilanie wyłączone i zabezpieczone', 'Strom aus und gesichert', 'Corriente cortada y asegurada', 'Corrente staccata e in sicurezza'),
        T('Filter cleaned or replaced', 'Filtr wyczyszczony lub wymieniony', 'Filter gereinigt oder ersetzt', 'Filtro limpio o cambiado', 'Filtro pulito o sostituito'),
                T('Drain rinsed', 'Odpływ przepłukany', 'Ablauf gespült', 'Desagüe limpio', 'Scarico sciacquato'), T('Pressures measured', 'Ciśnienia zmierzone', 'Drücke gemessen', 'Presiones medidas', 'Pressioni misurate'),
                    T('Air temperature noted', 'Temperatura nawiewu zapisana', 'Lufttemperatur notiert', 'Temperatura del aire anotada', 'Temperatura dell’aria annotata')],
    'vent': [T('Fan stopped and secured', 'Wentylator zatrzymany i zabezpieczony', 'Ventilator gestoppt und gesichert', 'Ventilador parado y asegurado', 'Ventilatore fermo e in sicurezza'), T('Filters replaced', 'Filtry wymienione', 'Filter ersetzt', 'Filtros cambiados', 'Filtri sostituiti'),
             T('Belt and bearings checked', 'Pasek i łożyska sprawdzone', 'Riemen und Lager geprüft', 'Correa y cojinetes revisados', 'Cinghia e cuscinetti controllati'),
                 T('Air flow measured', 'Przepływ powietrza zmierzony', 'Luftmenge gemessen', 'Caudal de aire medido', 'Portata d’aria misurata'), T('Housing clean and closed', 'Obudowa czysta i zamknięta', 'Gehäuse sauber und geschlossen', 'Carcasa limpia y cerrada', 'Involucro pulito e chiuso')],
    'cold': [T('Goods covered or moved', 'Towar osłonięty lub przeniesiony', 'Ware abgedeckt oder umgeräumt', 'Género tapado o apartado', 'Merce coperta o spostata'),
        T('Fans and coil clean', 'Wentylatory i parownik czyste', 'Lüfter und Verdampfer sauber', 'Ventiladores y batería limpios', 'Ventole e batteria pulite'),
             T('Door seal checked', 'Uszczelka drzwi sprawdzona', 'Türdichtung geprüft', 'Junta de la puerta revisada', 'Guarnizione della porta controllata'),
                 T('Pressures measured', 'Ciśnienia zmierzone', 'Drücke gemessen', 'Presiones medidas', 'Pressioni misurate'), T('Temperature noted', 'Temperatura zapisana', 'Temperatur notiert', 'Temperatura anotada', 'Temperatura annotata')],
    'water': [T('Power off and secured', 'Zasilanie wyłączone i zabezpieczone', 'Strom aus und gesichert', 'Corriente cortada y asegurada', 'Corrente staccata e in sicurezza'),
        T('Valves move freely', 'Zawory działają lekko', 'Ventile gehen leicht', 'Las válvulas se mueven bien', 'Le valvole si muovono bene'),
              T('Safety valve tested', 'Zawór bezpieczeństwa sprawdzony', 'Sicherheitsventil geprüft', 'Válvula de seguridad probada', 'Valvola di sicurezza provata'),
                  T('Joints dry', 'Połączenia suche', 'Verbindungen trocken', 'Uniones secas', 'Raccordi asciutti'), T('Water pressure noted', 'Ciśnienie wody zapisane', 'Wasserdruck notiert', 'Presión del agua anotada', 'Pressione dell’acqua annotata')],
}
ANSWER = {'urgent': 1, 'high': 2, 'normal': 5}
SEASON = {1: 1.12, 2: 1.06, 3: .97, 4: .9, 5: .94, 6: 1.04, 7: 1.08, 8: .92, 9: .96, 10: 1.08, 11: 1.12, 12: .96}

OVERDUE = ((12, 'boiler'), (40, 'heatpump'), (70, 'aircon'))    # from which home on, and which device


class Plan:
    """Who is where when. Minutes count from midnight at the start of today."""

    def __init__(self):
        self.busy = defaultdict(list)
        self.away = {(p, d) for p, a, b, _k, st in ABSENCES if st == 'approved' for d in range(a, b + 1)}

    def works(self, p, d):
        return d % 7 not in TEAM[p][3] and (p, d) not in self.away

    def free(self, p, a, b):
        return all(b + DRIVE <= x or y + DRIVE <= a for x, y in self.busy[p])

    def put(self, p, a, b):
        self.busy[p].append((a, b))
        return p, a, b

    def find(self, skill, d, length, hours=(OPENS, 10 * 60, 13 * 60, 15 * 60)):
        """The first free (person, start, end) with this skill on day d, or None."""
        for a in hours:
            for p in sorted(TECHS, key=lambda p: (len(self.busy[p]), p)):
                s = d * DAY_MIN + a
                if skill in TEAM[p][2] and self.works(p, d) and a + length <= CLOSES and self.free(p, s, s + length):
                    return self.put(p, s, s + length)
        return None


class Story:
    """The customers, their devices, the tickets and the visits, all in days and minutes from today."""

    def __init__(self):
        self.rnd = R = random.Random(2662)
        self.plan, self.tickets, self.visits = Plan(), [], []
        self.customers = [{'name': same(n), 'kind': k, 'address': same(a), 'level': lv, 'contact': person(NAMES_FROM + i)} for i, (n, k, a, lv, _d) in enumerate(FIRMS)]
        self.devices = []
        for c, firm in enumerate(FIRMS):
            self.devices += [{'customer': c, 'kind': k, 'place': p} for k, p in firm[4]]
        for h in range(HOME_COUNT):
            own = HOMES[h % len(HOMES)]
            name = person(NAMES_FROM + len(FIRMS) + h)
            self.customers.append({'name': name, 'kind': 'home', 'address': same(f'{3 + h * 7 % 94} {STREETS[h % len(STREETS)]}'), 'level': 'basic' if h % 4 == 1 else None, 'contact': name})
            self.devices += [{'customer': len(FIRMS) + h, 'kind': k, 'place': p} for k, p in own]
        for n, d in enumerate(self.devices):
            d.update(n=n, code=f'TB-{101 + n}', model=R.choice(KINDS[d['kind']][4]), installed=-R.randint(500, 3600), window=False, days=[])
        # three devices nobody has called about: their service day has passed
        homes = [d for d in self.devices if d['customer'] >= len(FIRMS) and KINDS[d['kind']][2] == 12]
        self.overdue = [next(d for d in homes[at:] if d['kind'] == kind) for at, kind in OVERDUE]
        for d in self.overdue:
            d['window'] = True
        self.scripted()
        self.fill()
        self.history()

    # ---- small parts
    def device(self, customer, kind):
        return next(d for d in self.devices if FIRMS[min(d['customer'], len(FIRMS) - 1)][0] == customer and d['customer'] < len(FIRMS) and d['kind'] == kind and not d['window'])

    def ticket(self, device, kind, priority, reported, answer, fault=None, hour=None):
        device['window'] = True
        t = {'device': device, 'kind': kind, 'priority': priority, 'reported': reported, 'hour': hour or self.rnd.choice((8, 9, 10, 13, 15)) * 60 + self.rnd.choice((5, 20, 45)), 'respond': answer, 'fault': fault, 'visits': []}
        self.tickets.append(t)
        return t

    def visit(self, t, slot, outcome='solved', **more):
        v = {'ticket': t, 'person': slot[0], 'start': slot[1], 'end': slot[2], 'outcome': outcome, **more}
        t['visits'].append(v)
        self.visits.append(v)
        t['device']['days'].append(slot[1] // DAY_MIN)
        return v

    # ---- what must be there on every day
    def scripted(self):
        put, H = self.plan.put, 60
        # the day of whoever looks
        self.visits_first = self.visit(self.ticket(self.device('Hotel Brindlemoor', 'boiler_plant'), 'service', 'normal', -12, 3), put(0, 8 * H, 9 * H + 30))
        self.visit(self.ticket(self.device('Ashlingford Lodge', 'heatpump'), 'fault', 'urgent', -1, 0, 0, 15 * H + 20), put(0, 10 * H, 12 * H))
        self.visit(self.ticket(self.device('Ovenhart Bakery', 'coldroom'), 'service', 'normal', -9, 4), put(0, 13 * H, 14 * H + 30))
        self.visit(self.ticket(self.device('Wrenfield Flower Shop', 'aircon'), 'fault', 'high', -1, 1, 0, 9 * H + 45), put(0, 15 * H, 16 * H))
        # two wait for a part, and somebody comes back once it is here
        for customer, kind, fault, part, was, arrives in (('Velmore Cinema', 'ventilation', 0, 'fan-motor-vent', -2, 1), ('Quillbrook Offices', 'cassette', 0, 'board', -3, 3)):
            t = self.ticket(self.device(customer, kind), 'fault', 'high', was - 1, was + 1, fault)
            t.update(part=part, arrives=arrives)
            skill = KINDS[kind][1]
            first = self.plan.find(skill, was, 90)
            self.visit(t, first, 'part')
            self.visit(t, next(x for x in (self.plan.find(skill, d, 120) for d in range(arrives + 1, arrives + 6)) if x))
        # nobody has planned these yet: one came in this morning, two are past the promised day
        for customer, kind, fault, prio, reported, answer, hour in (
                ('Fairloch Fishmongers', 'coldroom', 0, 'urgent', 0, 0, 8 * H + 40), ('Marrenfold Print', 'ventilation', 1, 'high', -4, -2, 9 * H + 10), ('Copperdyke Studios', 'aircon', 1, 'normal', -6, -1, 13 * H + 30),
                ('Skellbrook Library', 'heatpump', 1, 'normal', -1, 4, 11 * H + 15), ('Dunmarsh Garden Centre', 'pump', 0, 'normal', 0, 5, 9 * H + 25), ('Cobblewick Cafe', 'coldroom', 1, 'normal', -1, 2, 16 * H)):
            self.ticket(self.device(customer, kind), 'fault', prio, reported, answer, fault, hour)

    # ---- two weeks back, ten days ahead
    def pick(self, p, day, fault=False, kinds=None):
        """A device this person can look after: a service once in the calendar, a second visit only for a fault and a week apart."""
        pool = [d for d in self.devices if not d['window'] and KINDS[d['kind']][1] in TEAM[p][2] and (not kinds or d['kind'] in kinds)
                and (all(abs(day - x) > 6 for x in d['days']) if fault else not d['days'])]
        return self.rnd.choice(pool) if pool else None

    def fill(self):
        R, plan = self.rnd, self.plan
        order = [0] + [d for n in range(1, BACK + 1) for d in ((n, -n) if n <= AHEAD else (-n,))]
        # new devices first, they take whole days: person, first day looked at, days of work
        for p, begin, long in ((3, -12, 3), (1, -10, 2), (4, -8, 3), (2, -5, 2), (4, 0, 2), (1, 4, 3), (3, 7, 2)):
            days = [d for d in range(begin, begin + 14) if plan.works(p, d) and plan.free(p, d * DAY_MIN + OPENS, d * DAY_MIN + CLOSES)][:long]
            device = self.pick(p, begin, kinds=('ventilation', 'boiler_plant', 'heatpump', 'cassette', 'boiler'))
            if not device or len(days) < long:
                continue
            device['installed'] = days[-1]
            t = self.ticket(device, 'install', 'normal', begin - 24, days[0] + 2)
            for n, d in enumerate(days):
                self.visit(t, plan.put(p, d * DAY_MIN + OPENS, d * DAY_MIN + 15 * 60 + 30), 'solved' if n == long - 1 else 'goes_on', step=min(2, n if n < long - 1 else 2))
        for d in order:
            for p in TECHS:
                a = d * DAY_MIN + OPENS
                while plan.works(p, d) and a % DAY_MIN < 15 * 60:
                    fault = R.random() < .45
                    device = self.pick(p, d, fault) or self.pick(p, d, True)
                    if not device:
                        break
                    fault = fault or bool(device['days'])
                    _word, _skill, _every, minutes, _models = KINDS[device['kind']]
                    length = R.choice((90, 120, 150)) if fault else minutes
                    if d == 0 and a % DAY_MIN == OPENS:
                        length = max(length, 90)
                    if d > 0 and R.random() < d * .07 or (a + length) % DAY_MIN > CLOSES or not plan.free(p, a, a + length):
                        a += 60
                        continue
                    if fault:
                        prio = R.choices(('urgent', 'high', 'normal'), (2, 3, 5))[0]
                        reported = d - R.randint(1, ANSWER[prio]) if d <= 0 else -R.randint(1, 3)
                        late = d < -1 and R.random() < .1
                        if d > 0:
                            prio = 'normal'
                        t = self.ticket(device, 'fault', prio, reported - (ANSWER[prio] if late else 0), 0, R.randrange(len(FAULTS[device['kind']])))
                        t['respond'] = d - 1 if late else max(d, t['reported'] + ANSWER[prio])
                    else:
                        t = self.ticket(device, 'service', 'normal', d - R.randint(12, 20) if d <= 6 else -R.randint(3, 6), d + R.randint(0, 6))
                    self.visit(t, plan.put(p, a, a + length))
                    device['window'] = False
                    a += length + (DRIVE if (length + DRIVE) % 60 == 0 or length % 60 else 60)

    # ---- twelve months of every device
    def before(self, device, at, minutes):
        """A slot on day `at` or the first free one before it."""
        return next(x for x in (self.plan.find(KINDS[device['kind']][1], d, minutes) for d in range(at, at - 40, -1)) if x)

    def history(self):
        R = self.rnd
        for device in self.devices:
            _word, _skill, every, minutes, _models = KINDS[device['kind']]
            step = round(every * 30.4)
            planned = [v['start'] // DAY_MIN for v in self.visits if v['ticket']['device'] is device and v['ticket']['kind'] == 'service']
            if any(v['ticket']['device'] is device and v['ticket']['kind'] == 'install' for v in self.visits):
                continue
            # the service before the one in the calendar; without one it falls due in the coming months
            at = planned[0] - step + R.randint(5, 12) if planned else -step - 4 - device['n'] % 4 if device in self.overdue else R.randint(max(-step + 12, -330), -BACK - 6)
            at = min(at, -BACK - 3)
            while at > -YEAR - 30:
                slot = self.before(device, at, minutes)
                day = slot[1] // DAY_MIN
                self.visit(self.ticket(device, 'service', 'normal', day - R.randint(12, 20), day + R.randint(0, 6)), slot)
                at = day - step + R.randint(-8, 8)
        for _n in range(70):                    # and what broke in between
            device = R.choice(self.devices)
            day = -R.randint(BACK + 3, YEAR)
            if device in self.overdue or device['installed'] > -400 or any(abs(day - x) < 9 for x in device['days']):
                continue
            prio = R.choices(('urgent', 'high', 'normal'), (2, 3, 5))[0]
            slot = self.before(device, day, R.choice((60, 90, 120)))
            day, wait = slot[1] // DAY_MIN, R.randint(1, ANSWER[prio]) + (2 if R.random() < .08 else 0)
            self.visit(self.ticket(device, 'fault', prio, day - wait, day - wait + ANSWER[prio], R.randrange(len(FAULTS[device['kind']]))), slot)
        for device in self.devices:
            device['last'] = max((v['start'] // DAY_MIN for v in self.visits if v['ticket']['device'] is device and v['ticket']['kind'] != 'fault' and v['outcome'] == 'solved' and state_of(v) == 'done'), default=None)


def device_photo(kind):
    return f'device-{kind.replace("_", "-")}.jpg'


def state_of(v):
    if v['end'] <= NOW:
        return 'done'
    if v['start'] <= NOW:
        return 'onsite'
    return 'onway' if v['start'] <= NOW + 30 else 'planned'


def ticket_state(t):
    states = [state_of(v) for v in t['visits']]
    if not states:
        return 'new'
    if 'onsite' in states:
        return 'progress'
    if all(s == 'done' for s in states):
        return 'closed' if t['visits'][-1]['end'] < -3 * DAY_MIN else 'done'
    if t.get('part'):
        return 'waiting'
    return 'progress' if 'done' in states else 'planned'


def rows(today):
    def day(n):
        return '@today' + (f'{n:+d}' if n else '')

    def at(minute):
        d, m = divmod(minute, DAY_MIN)
        return f'{day(d)}T{m // 60:02d}:{m % 60:02d}'

    s = Story()
    R = random.Random(12)
    s.tickets.sort(key=lambda t: (t['reported'], t['hour'], t['device']['n']))
    first = 4210
    for n, t in enumerate(s.tickets):
        t['n'] = n
        kind = t['device']['kind']
        t['title'] = FAULTS[kind][t['fault']][0] if t['kind'] == 'fault' else join(SERVICE_WORD if t['kind'] == 'service' else INSTALL_WORD, ': ', KINDS[kind][0])
    s.visits.sort(key=lambda v: (v['start'], v['person']))

    def device_name(d):
        return join(same(d['code']), ' ', KINDS[d['kind']][0])

    customers = [{'name': c['name'], 'kind': c['kind'], 'contact': c['contact'], 'address': c['address'], 'phone': phone(NAMES_FROM + n), 'email': f'customer{n + 1}@mail.example'} for n, c in enumerate(s.customers)]
    contracts = []
    for n, c in enumerate(s.customers):
        if c['level']:
            per_year, answer, price = LEVELS[c['level']]
            own = sum(d['customer'] == n for d in s.devices)
            begin = -(20 + n * 37 % 325)
            contracts.append({'name': join(T('Contract', 'Umowa', 'Vertrag', 'Contrato', 'Contratto'), ' ', same(f'C-{301 + len(contracts)}')), 'customer': [n], 'level': c['level'], 'visits_year': per_year, 'answer_days': answer,
                              'price': price if c['kind'] != 'home' else 240, 'devices_n': own, 'start': day(begin), 'end': day(begin + 364)})

    devices = []
    for d in s.devices:
        future = d['installed'] > 0
        step = round(KINDS[d['kind']][2] * 30.4)
        row = {'name': device_name(d), 'kind': d['kind'], 'customer': [d['customer']], 'place': PLACES[d['place']], 'model': same(d['model']), 'serial': same(f'{d["model"][:2]}{48210 + d["n"] * 137}'), 'photo': device_photo(d['kind']),
               'every': KINDS[d['kind']][2], 'state': 'install' if future or d['last'] is None else 'due' if d['last'] + step < 0 else 'works'}
        if not future:
            row.update(installed=day(d['installed']), warranty=day(d['installed'] + 730))
        if d['last'] is not None:
            row.update(last_service=day(d['last']), next_service=day(d['last'] + step))
        devices.append(row)

    tickets = []
    for t in s.tickets:
        d, state = t['device'], ticket_state(t)
        kind = d['kind']
        if t['kind'] == 'fault' and state in ('new', 'progress', 'planned', 'waiting'):
            devices[d['n']]['state'] = 'fault'
        level = s.customers[d['customer']]['level']
        row = {'name': same(f'S-{first + t["n"]}'), 'title': t['title'], 'kind': t['kind'], 'device': [d['n']], 'customer': [d['customer']], 'priority': t['priority'], 'status': state,
               'reported': at(t['reported'] * DAY_MIN + t['hour']), 'respond_by': day(t['respond']), 'photo': FAULTS[kind][t['fault']][4] + '.jpg' if t['kind'] == 'fault' else device_photo(kind),
               'text': FAULTS[kind][t['fault']][1] if t['kind'] == 'fault' else SERVICE_TEXT if t['kind'] == 'service' else INSTALL_TEXT,
               'billing': 'warranty' if t['kind'] == 'fault' and -730 < d['installed'] < 0 else 'contract' if level and t['kind'] != 'install' and (t['kind'] == 'service' or level == 'full') else 'invoice'}
        gone = [v for v in t['visits'] if v['start'] <= NOW]
        if gone:
            row['answered_on'] = day(gone[0]['start'] // DAY_MIN)
        tickets.append(row)

    # ---- visits, their checklists and their parts
    last_of = {}                                # the clock ran on the last finished visit of everybody, and on three of whoever looks
    for n, v in enumerate(s.visits):
        if state_of(v) == 'done':
            last_of.setdefault(v['person'], []).append(n)
    clocked = {n for p, own in last_of.items() for n in own[-3 if p == 0 else -1:]}
    visits, checks, used, times = [], [], [], []

    def take(n, key, pieces, state, day_n):
        used.append({'name': join(PARTS[key][0], ', ', same(f'V-{8101 + n}')), 'visit': [n], 'part': [PART[key]], 'person': [s.visits[n]['person']], 'quantity': pieces, 'state': state, 'day': day(day_n)})

    for n, v in enumerate(s.visits):
        t, state = v['ticket'], state_of(v)
        d, date = t['device'], v['start'] // DAY_MIN
        kind, planned = d['kind'], (v['end'] - v['start']) / 60
        fault = FAULTS[kind][t['fault']] if t['kind'] == 'fault' else None
        row = {'name': same(f'V-{8101 + n}'), 'title': t['title'], 'ticket': [t['n']], 'device': [d['n']], 'customer': [d['customer']], 'person': [v['person']], 'kind': t['kind'], 'start': at(v['start']), 'end': at(v['end']),
               'planned': planned, 'status': state, 'rate': RATE}
        need = [] if v['outcome'] == 'part' else [t['part']] if t.get('part') else list(fault[3]) if fault else list(SERVICE_PARTS.get(kind, ())) if t['kind'] == 'service' else []
        if state in ('done', 'onsite', 'onway') or date <= 3:
            for key in dict.fromkeys(need):
                if state == 'done' or not (t.get('part') and date > 3):
                    take(n, key, need.count(key), 'used' if state == 'done' else 'take', date)
        if state in ('done', 'onsite') and (fault or t['kind'] == 'install'):
            row['photos_before'] = [f'{fault[4]}.jpg' if fault else 'work-van.jpg']
        if state == 'done':
            real = planned if n in clocked else max(.5, round(planned * R.uniform(.8, 1.2) * 4) / 4)
            row.update(outcome=v['outcome'], actual=0 if n in clocked else real, work=PART_NEEDED if v['outcome'] == 'part' else fault[2] if fault else SERVICE_DONE if t['kind'] == 'service' else INSTALL_STEP[v['step']],
                       signature=f'signature-{1 + d["customer"] % 3}.png', signed_by=s.customers[d['customer']]['contact'])
            if v['outcome'] == 'solved' and (fault or t['kind'] == 'install'):
                row['photos_after'] = [f'{fault[5]}.jpg' if fault else device_photo(kind)]
            if v is s.visits_first:             # the finished visit of whoever looks has its report as a file
                row['report'] = {x: f'print-service-report-{x}.pdf' for x in LANGS}
        visits.append(row)
        if n in clocked or (state == 'onsite' and v['start'] < NOW):
            times.append({'name': join(same(f'V-{8101 + n}'), ' ', t['title']), 'visit': [n], 'person': [v['person']], 'start': at(v['start']), 'end': at(min(v['end'], NOW)), 'hours': round((min(v['end'], NOW) - v['start']) / 60, 2)})
        if -1 <= date <= 1:
            done = 5 if state == 'done' else 2 if state == 'onsite' else 0
            checks += [{'name': text, 'visit': [n], 'step': i + 1, 'done': i < done} for i, text in enumerate(CHECKS[KINDS[kind][1]])]

    # ---- parts and purchases: what the next visits take along lies in the store beside the free pieces
    taken = {key: sum(u['quantity'] for u in used if u['part'] == [PART[key]] and u['state'] == 'take') for key in PARTS}
    fitted = {key: sum(u['quantity'] for u in used if u['part'] == [PART[key]] and u['state'] == 'used') for key in PARTS}
    waiting = {t['part']: t for t in s.tickets if t.get('part')}
    parts = [{'name': name, 'photo': f'{photo}.jpg', 'group': group, 'price': price, 'minimum': low, 'opening': (stock if key in waiting else stock + taken[key]) + fitted[key], 'supplier': [sup], 'place': same(shelf)} for key, (name, photo, group, price, low, stock, sup, shelf) in PARTS.items()]
    purchases = []

    def buy(key, pieces, status, ordered, expected, arrived=None):
        row = {'name': PARTS[key][0], 'part': [PART[key]], 'supplier': [PARTS[key][6]], 'quantity': pieces, 'price': round(PARTS[key][3] * .62 * pieces), 'status': status}
        if ordered is not None:
            row['ordered_on'] = day(ordered)
        if expected is not None:
            row['expected'] = day(expected)
        if arrived is not None:
            row['arrived_on'] = day(arrived)
        if key in waiting and arrived is None:
            row['ticket'] = [waiting[key]['n']]
        purchases.append(row)

    for key, pieces, ordered, days in (('filter', 24, -61, 3), ('seal', 30, -52, 2), ('fan-motor', 2, -44, 3), ('electrode', 12, -37, 2), ('pump-25', 3, -30, 2), ('filter-small', 20, -23, 2), ('sensor', 12, -17, 4), ('fan-cold', 4, -11, 3), ('valve', 5, -7, 3)):
        buy(key, pieces, 'arrived', ordered, ordered + days, ordered + days)
    buy('fan-motor-vent', 1, 'confirmed', -2, 1)
    buy('board', 1, 'confirmed', -3, 3)
    buy('drain-pump', 4, 'ordered', -1, 2)
    buy('safety-valve', 6, 'request', None, None)

    # a month of the figures holds as many visits as the two weeks in the calendar say
    monthly = sum(-BACK * DAY_MIN <= v['start'] < 0 for v in s.visits) / BACK * 30
    months = []
    for back in range(12, 0, -1):
        y, m = divmod(today.year * 12 + today.month - 1 - back, 12)
        calls = round(R.uniform(.97, 1.05) * monthly * SEASON[m + 1])
        in_time = round(calls * R.uniform(.9, .97))
        months.append({'name': {x: f'{MONTHS[x][m]} {y}' for x in LANGS}, 'month': day((dt.date(y, m + 1, 1) - today).days), 'visits': calls, 'in_time': in_time, 'solved_first': round(calls * R.uniform(.82, .9)),
                       'revenue': round(calls * R.uniform(182, 204)), 'parts_cost': round(calls * R.uniform(33, 41))})

    for p in purchases:                         # what came in since is counted by itself, so the start is lower by it
        if p['status'] == 'arrived':
            parts[p['part'][0]]['opening'] -= p['quantity']

    return {
        'people': [{'name': name, 'role': role, 'skills': list(skills), 'days': [w for i, w in enumerate(WEEKDAYS) if (i - today.weekday()) % 7 not in off], 'phone': phone(490 + n), 'email': f'team{n + 1}@tarnbeck.example' if n else '@me.email',
                    'photo': f'team-{n + 1}.jpg'} for n, (name, role, skills, off) in enumerate(TEAM)],
        'absences': [{'name': join(TEAM[p][0], ' - ', ABSENCE[kind]), 'person': [p], 'from': day(a), 'to': day(b), 'kind': kind, 'status': status} for p, a, b, kind, status in ABSENCES],
        'customers': customers, 'contracts': contracts, 'devices': devices, 'tickets': tickets, 'visits': visits, 'checks': checks,
        'suppliers': [{'name': same(name), 'days': days, 'contact': person(NAMES_FROM + 105 + n), 'phone': phone(500 + n), 'email': f'supplier{n + 1}@trade.example'} for n, (name, days) in enumerate(SUPPLIERS)],
        'parts': parts, 'used': used, 'purchases': purchases, 'times': times, 'months': months,
    }

