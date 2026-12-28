# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/construction.py -- T2664: Marlhaven Building & Installation, a made-up
# building firm of ten people in four crews: bathrooms, kitchens, roofs, extensions, terraces, solar
# panels, heat pumps, shops and offices.
#
# A site has stages, a stage belongs to one crew. The crews' calendar, the site diary, the hours, the
# materials and the photos all follow from the stages, so they cannot say different things. Thirteen
# months back, three weeks ahead; the story's "now" is the early afternoon of a day on which all four
# crews are out and nobody has written the diary of the day yet.
#
# Rules, checked by scripts/test_story_construction.py for 400 days in a row: a crew is at one site at
# a time and never on its day off; the stages of a site follow one another; no stage has begun without
# its material; a diary page belongs to a day of work; one site is late, two payments are late, one
# delivery is late; the twelve monthly figures count the same rows.
#
# The crews take turns and somebody works on every day of the week. The days off are counted from
# today, so the calendar is as full on a Sunday or on New Year's Day as on a Tuesday. About a person
# the story holds a name, a phone number, a trade and a crew. PURE.

import datetime as dt
import random

from .clinic import LANGS, MONTHS, T, join, person, phone, same

NAMES_FROM = 572
BEGIN, RATE, HOURS = -440, 38, 8

# ------------------------------------------------------------------------------ team --

# name, role, trade, crew; the first one installs the template
TEAM = [
    (T('Hannah Corbridge', 'Hanna Korbicka', 'Hanna Korbach', 'Ana Corbera', 'Anna Corbini'), 'lead', T('Site lead, tiler', 'Kierowniczka budowy, glazurniczka', 'Bauleiterin, Fliesenlegerin', 'Jefa de obra, alicatadora', 'Capocantiere, piastrellista'), 0),
    (T('Douglas Fenwright', 'Damian Fenc', 'Detlef Fennrich', 'Darío Fenoll', 'Dario Fenucci'), 'lead', T('Site lead, carpenter', 'Kierownik budowy, cieśla', 'Bauleiter, Zimmermann', 'Jefe de obra, carpintero', 'Capocantiere, carpentiere'), 1),
    (T('Idris Calloway', 'Igor Kalwas', 'Idris Kallweit', 'Isidro Callejo', 'Isidoro Callari'), 'lead', T('Site lead, electrician', 'Kierownik budowy, elektryk', 'Bauleiter, Elektriker', 'Jefe de obra, electricista', 'Capocantiere, elettricista'), 2),
    (T('Petra Lindqvale', 'Petra Lindecka', 'Petra Lindwall', 'Petra Linde', 'Petra Lindori'), 'lead', T('Site lead, joiner', 'Kierowniczka budowy, stolarka', 'Bauleiterin, Schreinerin', 'Jefa de obra, ebanista', 'Capocantiere, falegname'), 3),
    (T('Rory Ashdene', 'Robert Asnyk', 'Rolf Aschdorn', 'Rubén Asenjo', 'Rocco Asteni'), 'crew', T('Carpenter', 'Cieśla', 'Zimmermann', 'Carpintero', 'Carpentiere'), 1),
    (T('Clive Marstow', 'Cezary Marstek', 'Clemens Marstall', 'Claudio Marsal', 'Claudio Marsoni'), 'crew', T('Roofer', 'Dekarz', 'Dachdecker', 'Techador', 'Copritetti'), 1),
    (T('Walter Pennock', 'Walery Pękacz', 'Walter Pennig', 'Walter Penalva', 'Valter Pennacchi'), 'crew', T('Tiler and plasterer', 'Glazurnik i tynkarz', 'Fliesenleger und Verputzer', 'Alicatador y yesero', 'Piastrellista e intonacatore'), 0),
    (T('Simone Araby', 'Sylwia Arabska', 'Simone Arabin', 'Simona Arab', 'Simona Arabia'), 'crew', T('Electrician', 'Elektryczka', 'Elektrikerin', 'Electricista', 'Elettricista'), 2),
    (T('Jamie Thorley', 'Jakub Torlicz', 'Jannik Thorleif', 'Jaime Torla', 'Giacomo Torlai'), 'crew', T('Painter', 'Malarz', 'Maler', 'Pintor', 'Imbianchino'), 3),
    (T('Margaret Osmund', 'Małgorzata Osmańska', 'Margarete Osmers', 'Margarita Osma', 'Margherita Osmani'), 'office', T('Office', 'Biuro', 'Büro', 'Oficina', 'Ufficio'), None),
]
# name, days off (days from today, repeated every week)
CREWS = [
    (T('Walls and tiles', 'Ściany i płytki', 'Wände und Fliesen', 'Paredes y azulejos', 'Pareti e piastrelle'), (4, 5)),
    (T('Roof and timber', 'Dachy i drewno', 'Dach und Holzbau', 'Tejados y madera', 'Tetti e legno'), (2, 3)),
    (T('Electrics and heating', 'Prąd i ogrzewanie', 'Elektro und Heizung', 'Electricidad y calefacción', 'Impianti e riscaldamento'), (5, 6)),
    (T('Finishing', 'Wykończenie', 'Ausbau', 'Acabados', 'Finiture'), (1, 2)),
]
SIZE = [sum(t[3] == c for t in TEAM) for c in range(len(CREWS))]

SUPPLIERS = [('Kestrelwick Timber', 4), ('Stavemoor Tiles', 5), ('Ombersby Electrical', 2), ('Hollinfold Heating', 6), ('Greywether Roofing', 5), ('Paxholme Paints', 2), ('Quernholt Concrete', 3)]

# ---------------------------------------------------------------------------- stages --

# word, crew, photo, what the diary says on a day in between and on the last day,
# material: name, quantity, unit, price, supplier
KINDS = {
    'demolition': (T('Demolition', 'Rozbiórka', 'Abbruch', 'Demolición', 'Demolizione'), 0, 'work-demolition',
                   T('Old tiles and fittings taken out, floor and stairs covered.', 'Zdjęto stare płytki i armaturę, podłoga i schody zabezpieczone.', 'Alte Fliesen und Armaturen entfernt, Boden und Treppe abgedeckt.',
                       'Azulejos y grifería antiguos retirados, suelo y escalera protegidos.', 'Tolte le vecchie piastrelle e i sanitari, pavimento e scale protetti.'),
                   T('Everything old is out, rubble taken away, room swept.', 'Wszystko stare usunięte, gruz wywieziony, pomieszczenie zamiecione.', 'Alles Alte ist draußen, Schutt abgefahren, Raum besenrein.',
                       'Todo lo viejo fuera, escombros retirados, estancia barrida.', 'Tutto il vecchio è fuori, macerie portate via, locale spazzato.'),
                   [(T('Rubble bags', 'Worki na gruz', 'Schuttsäcke', 'Sacos de escombro', 'Sacchi per macerie'), 20, 'pcs', 1.8, 5)]),
    'pipes': (T('Pipes', 'Rury', 'Rohre', 'Tuberías', 'Tubature'), 2, 'work-pipes',
              T('Pipes laid along the first wall, the water stays on in the rest of the house.', 'Rury ułożone wzdłuż pierwszej ściany, w reszcie domu woda jest.', 'Rohre an der ersten Wand verlegt, im übrigen Haus läuft das Wasser.',
                  'Tuberías colocadas en la primera pared, el resto de la casa tiene agua.', 'Tubi posati lungo la prima parete, nel resto della casa l’acqua c’è.'),
              T('All pipes in place, pressure test held for two hours.', 'Wszystkie rury na miejscu, próba ciśnienia trzymała dwie godziny.', 'Alle Rohre liegen, die Druckprobe hielt zwei Stunden.', 'Todas las tuberías puestas, la prueba de presión aguantó dos horas.',
                  'Tutti i tubi posati, la prova di pressione ha tenuto due ore.'),
              [(T('Water pipe', 'Rura wodna', 'Wasserrohr', 'Tubo de agua', 'Tubo per acqua'), 45, 'm', 4.2, 3), (T('Pipe fittings', 'Złączki', 'Rohrverbinder', 'Accesorios de tubería', 'Raccordi'), 1, 'set', 180, 3)]),
    'wiring': (T('Wiring', 'Elektryka', 'Elektrik', 'Electricidad', 'Impianto elettrico'), 2, 'work-wiring',
               T('Cables pulled, wall boxes set, photo taken before the walls are closed.', 'Kable przeciągnięte, puszki osadzone, zdjęcie zrobione przed zamknięciem ścian.', 'Kabel gezogen, Dosen gesetzt, Foto gemacht, bevor die Wände zu sind.',
                   'Cables tendidos, cajas colocadas, foto hecha antes de cerrar las paredes.', 'Cavi tirati, scatole montate, foto fatta prima di chiudere le pareti.'),
               T('Wiring finished and measured, all values written down.', 'Elektryka gotowa i pomierzona, wyniki zapisane.', 'Elektrik fertig und gemessen, alle Werte notiert.', 'Instalación terminada y medida, valores anotados.', 'Impianto finito e misurato, valori annotati.'),
               [(T('Cable', 'Kabel', 'Kabel', 'Cable', 'Cavo'), 120, 'm', 1.1, 2), (T('Sockets and switches', 'Gniazdka i łączniki', 'Steckdosen und Schalter', 'Enchufes e interruptores', 'Prese e interruttori'), 18, 'pcs', 9.5, 2)]),
    'walls': (T('Plastering', 'Tynkowanie', 'Verputzen', 'Enyesado', 'Intonaco'), 0, 'work-plaster',
              T('First two walls plastered, the windows stay open a little so that it dries.', 'Dwie pierwsze ściany otynkowane, okna uchylone, żeby schło.', 'Die ersten zwei Wände verputzt, Fenster gekippt, damit es trocknet.',
                  'Las dos primeras paredes enyesadas, ventanas entreabiertas para que seque.', 'Intonacate le prime due pareti, finestre socchiuse per asciugare.'),
              T('Plaster finished and smooth, now it has to dry.', 'Tynk gotowy i gładki, teraz musi wyschnąć.', 'Putz fertig und glatt, jetzt muss er trocknen.', 'Yeso terminado y liso, ahora tiene que secar.', 'Intonaco finito e liscio, ora deve asciugare.'),
              [(T('Plaster', 'Tynk', 'Putz', 'Yeso', 'Intonaco'), 22, 'bag', 11, 1), (T('Plasterboard', 'Płyta gipsowa', 'Gipskartonplatte', 'Placa de yeso', 'Cartongesso'), 18, 'pcs', 9.8, 0)]),
    'tiling': (T('Tiling', 'Układanie płytek', 'Fliesen', 'Alicatado', 'Piastrelle'), 0, 'work-tiling',
               T('Tiles laid up to shoulder height, cut pieces for the window are ready.', 'Płytki ułożone do wysokości ramion, docinki przy oknie gotowe.', 'Fliesen bis Schulterhöhe verlegt, Zuschnitte für das Fenster fertig.',
                   'Azulejos puestos hasta la altura del hombro, cortes para la ventana listos.', 'Piastrelle posate fino all’altura delle spalle, tagli per la finestra pronti.'),
               T('All tiles laid and jointed, protected until tomorrow.', 'Wszystkie płytki ułożone i zafugowane, do jutra osłonięte.', 'Alle Fliesen verlegt und verfugt, bis morgen abgedeckt.', 'Todos los azulejos puestos y rejuntados, protegidos hasta mañana.',
                   'Tutte le piastrelle posate e stuccate, protette fino a domani.'),
               [(T('Wall tiles, light grey', 'Płytki ścienne, jasnoszare', 'Wandfliesen, hellgrau', 'Azulejos, gris claro', 'Piastrelle, grigio chiaro'), 24, 'm2', 34, 1), (T('Tile adhesive', 'Klej do płytek', 'Fliesenkleber', 'Cemento cola', 'Colla per piastrelle'),
                   9, 'bag', 17, 1)]),
    'fitting': (T('Fitting the bathroom', 'Montaż armatury', 'Sanitärmontage', 'Montaje de sanitarios', 'Montaggio sanitari'), 2, None,
                T('Shower and washbasin fitted.', 'Zamontowano prysznic i umywalkę.', 'Dusche und Waschtisch montiert.', 'Ducha y lavabo montados.', 'Montati doccia e lavabo.'),
                T('Shower, washbasin and taps fitted, everything dry after an hour of running water.', 'Prysznic, umywalka i baterie zamontowane, po godzinie z wodą wszystko suche.',
                    'Dusche, Waschtisch und Armaturen montiert, nach einer Stunde mit Wasser alles trocken.', 'Ducha, lavabo y grifos montados, todo seco tras una hora con agua.', 'Doccia, lavabo e rubinetti montati, tutto asciutto dopo un’ora con l’acqua.'),
                [(T('Shower and washbasin', 'Prysznic i umywalka', 'Dusche und Waschtisch', 'Ducha y lavabo', 'Doccia e lavabo'), 1, 'set', 1180, 3), (T('Taps', 'Baterie', 'Armaturen', 'Grifos', 'Rubinetti'), 3, 'pcs', 95, 3)]),
    'painting': (T('Painting', 'Malowanie', 'Malerarbeiten', 'Pintura', 'Tinteggiatura'), 3, 'work-painting',
                 T('Frames masked, first coat on ceiling and walls.', 'Ramy oklejone, pierwsza warstwa na suficie i ścianach.', 'Rahmen abgeklebt, erster Anstrich an Decke und Wänden.', 'Marcos cubiertos, primera mano en techo y paredes.',
                     'Telai protetti, prima mano su soffitto e pareti.'),
                 T('Second coat done, masking off, no visible edges.', 'Druga warstwa gotowa, taśmy zdjęte, bez widocznych krawędzi.', 'Zweiter Anstrich fertig, Klebeband ab, keine sichtbaren Kanten.', 'Segunda mano hecha, cintas retiradas, sin bordes visibles.',
                     'Seconda mano finita, nastri tolti, nessun bordo visibile.'),
                 [(T('Wall paint, white', 'Farba ścienna, biała', 'Wandfarbe, weiß', 'Pintura de pared, blanca', 'Pittura per pareti, bianca'), 30, 'l', 4.9, 5)]),
    'floor': (T('Flooring', 'Podłogi', 'Bodenbelag', 'Suelos', 'Pavimenti'), 3, 'work-floor',
              T('Half of the floor laid, the rest of the boards lie in the room to get used to the air.', 'Połowa podłogi ułożona, reszta desek leży w pokoju i się aklimatyzuje.', 'Der halbe Boden liegt, die übrigen Dielen gewöhnen sich im Raum ans Klima.',
                  'Medio suelo colocado, el resto de las tablas se aclimata en la estancia.', 'Metà pavimento posato, le altre tavole si acclimatano nella stanza.'),
              T('Floor laid, skirting fitted, covered with fleece.', 'Podłoga ułożona, listwy zamontowane, przykryta włókniną.', 'Boden verlegt, Leisten montiert, mit Vlies abgedeckt.', 'Suelo colocado, rodapiés montados, cubierto con fieltro.',
                  'Pavimento posato, battiscopa montati, coperto con tessuto.'),
              [(T('Oak floor boards', 'Deski dębowe', 'Eichendielen', 'Tablas de roble', 'Tavole di rovere'), 38, 'm2', 46, 0), (T('Skirting', 'Listwy przypodłogowe', 'Sockelleisten', 'Rodapié', 'Battiscopa'), 42, 'm', 5.5, 0)]),
    'cabinets': (T('Fitting cabinets', 'Montaż szafek', 'Möbelmontage', 'Montaje de muebles', 'Montaggio mobili'), 3, 'work-cabinets',
                 T('Lower cabinets stand level, upper ones are marked on the wall.', 'Dolne szafki wypoziomowane, górne zaznaczone na ścianie.', 'Unterschränke stehen in Waage, Oberschränke sind angezeichnet.',
                     'Muebles bajos nivelados, los altos marcados en la pared.', 'Mobili bassi in bolla, i pensili segnati sulla parete.'),
                 T('All cabinets and the worktop fitted, doors adjusted.', 'Wszystkie szafki i blat zamontowane, drzwiczki wyregulowane.', 'Alle Schränke und die Arbeitsplatte montiert, Türen eingestellt.',
                     'Todos los muebles y la encimera montados, puertas ajustadas.', 'Tutti i mobili e il piano montati, ante regolate.'),
                 [(T('Cabinets, made to measure', 'Szafki na wymiar', 'Schränke nach Maß', 'Muebles a medida', 'Mobili su misura'), 1, 'set', 3900, 0), (T('Worktop, oak', 'Blat dębowy', 'Arbeitsplatte, Eiche', 'Encimera de roble', 'Piano in rovere'), 4, 'm', 160, 0)]),
    'slab': (T('Concrete base', 'Płyta betonowa', 'Betonplatte', 'Losa de hormigón', 'Platea in cemento'), 1, 'work-foundation',
             T('Ground dug out, gravel in, formwork set.', 'Grunt wybrany, żwir wsypany, szalunek ustawiony.', 'Erde ausgehoben, Kies eingebracht, Schalung gestellt.', 'Terreno excavado, grava echada, encofrado puesto.', 'Terreno scavato, ghiaia messa, casseforme montate.'),
             T('Concrete poured and smoothed, covered for the night.', 'Beton wylany i zatarty, na noc przykryty.', 'Beton gegossen und geglättet, für die Nacht abgedeckt.', 'Hormigón vertido y alisado, cubierto para la noche.',
                 'Cemento gettato e lisciato, coperto per la notte.'),
             [(T('Ready-mixed concrete', 'Beton gotowy', 'Fertigbeton', 'Hormigón preparado', 'Calcestruzzo pronto'), 4, 'm3', 128, 6)]),
    'timber': (T('Timber frame', 'Konstrukcja drewniana', 'Holzrahmen', 'Estructura de madera', 'Struttura in legno'), 1, 'work-timber',
               T('Two walls of the frame stand and are braced.', 'Dwie ściany konstrukcji stoją i są usztywnione.', 'Zwei Wände des Rahmens stehen und sind ausgesteift.', 'Dos paredes de la estructura en pie y arriostradas.',
                   'Due pareti della struttura in piedi e controventate.'),
               T('The frame is complete, roof beams in place.', 'Konstrukcja gotowa, belki dachowe na miejscu.', 'Der Rahmen ist fertig, die Dachbalken liegen.', 'Estructura completa, vigas del tejado puestas.', 'Struttura completa, travi del tetto posate.'),
               [(T('Timber beams', 'Belki drewniane', 'Holzbalken', 'Vigas de madera', 'Travi di legno'), 140, 'm', 7.8, 0), (T('Cladding boards', 'Deski elewacyjne', 'Fassadenbretter', 'Tablas de revestimiento', 'Doghe per facciata'), 36, 'm2', 29, 0)]),
    'decking': (T('Terrace boards', 'Deski tarasowe', 'Terrassendielen', 'Tarima exterior', 'Doghe per terrazza'), 1, None,
                T('Frame levelled, first rows of boards screwed down.', 'Rama wypoziomowana, pierwsze rzędy desek przykręcone.', 'Unterbau in Waage, erste Dielenreihen verschraubt.', 'Base nivelada, primeras filas de tablas atornilladas.',
                    'Base in bolla, prime file di doghe avvitate.'),
                T('All boards down, steps built, edges sanded.', 'Wszystkie deski ułożone, schodki zrobione, krawędzie wyszlifowane.', 'Alle Dielen liegen, Stufen gebaut, Kanten geschliffen.', 'Todas las tablas puestas, escalones hechos, bordes lijados.',
                    'Tutte le doghe posate, gradini fatti, bordi carteggiati.'),
                [(T('Terrace boards', 'Deski tarasowe', 'Terrassendielen', 'Tablas de tarima', 'Doghe per terrazza'), 28, 'm2', 52, 0)]),
    'scaffold': (T('Scaffold', 'Rusztowanie', 'Gerüst', 'Andamio', 'Ponteggio'), 1, 'work-scaffold',
                 T('Scaffold put up.', 'Rusztowanie ustawione.', 'Gerüst gestellt.', 'Andamio montado.', 'Ponteggio montato.'),
                 T('Scaffold stands, boards and guard rails checked, the entrance stays free.', 'Rusztowanie stoi, pomosty i barierki sprawdzone, wejście wolne.', 'Gerüst steht, Bohlen und Geländer geprüft, der Eingang bleibt frei.',
                     'Andamio en pie, plataformas y barandillas revisadas, la entrada queda libre.', 'Ponteggio in piedi, tavole e parapetti controllati, l’ingresso resta libero.'),
                 [(T('Scaffold, hired', 'Rusztowanie, wynajem', 'Gerüst, gemietet', 'Andamio, alquiler', 'Ponteggio a noleggio'), 1, 'set', 620, 4)]),
    'roof': (T('Roofing', 'Pokrycie dachu', 'Dacheindeckung', 'Cubierta', 'Copertura del tetto'), 1, 'work-roof',
             T('Next part of the roof opened, membrane and battens on, closed again before the evening.', 'Kolejna część dachu otwarta, membrana i łaty położone, przed wieczorem zamknięta.',
                 'Nächster Abschnitt geöffnet, Bahn und Latten verlegt, vor dem Abend wieder dicht.', 'Abierto otro tramo del tejado, lámina y listones puestos, cerrado antes de la noche.', 'Aperta un’altra parte del tetto, telo e listelli posati, richiusa prima di sera.'),
             T('Last tiles and gutters on, water runs off as it should.', 'Ostatnie dachówki i rynny założone, woda spływa jak trzeba.', 'Letzte Ziegel und Rinnen montiert, das Wasser läuft sauber ab.', 'Últimas tejas y canalones puestos, el agua corre bien.',
                 'Ultime tegole e grondaie montate, l’acqua scorre bene.'),
             [(T('Roof tiles', 'Dachówki', 'Dachziegel', 'Tejas', 'Tegole'), 1450, 'pcs', 1.15, 4), (T('Roof battens', 'Łaty dachowe', 'Dachlatten', 'Listones de tejado', 'Listelli per tetto'), 420, 'm', .95, 4),
                 (T('Roof membrane', 'Membrana dachowa', 'Unterspannbahn', 'Lámina de cubierta', 'Telo sottotegola'), 120, 'm2', 2.4, 4)]),
    'insulation': (T('Insulation', 'Ocieplenie', 'Dämmung', 'Aislamiento', 'Isolamento'), 1, 'work-insulation',
                   T('Insulation cut and pressed in on one side.', 'Izolacja docięta i wciśnięta z jednej strony.', 'Dämmung zugeschnitten und auf einer Seite eingesetzt.', 'Aislamiento cortado y colocado en un lado.', 'Isolante tagliato e inserito su un lato.'),
                   T('All fields closed, joints taped.', 'Wszystkie pola zamknięte, łączenia oklejone.', 'Alle Felder geschlossen, Stöße verklebt.', 'Todos los huecos cerrados, juntas selladas.', 'Tutti i campi chiusi, giunti nastrati.'),
                   [(T('Wood fibre boards', 'Płyty z włókna drzewnego', 'Holzfaserplatten', 'Paneles de fibra de madera', 'Pannelli in fibra di legno'), 64, 'm2', 17, 0)]),
    'windows': (T('Windows and doors', 'Okna i drzwi', 'Fenster und Türen', 'Ventanas y puertas', 'Finestre e porte'), 3, None,
                T('Openings measured again, first window set.', 'Otwory jeszcze raz zmierzone, pierwsze okno osadzone.', 'Öffnungen nachgemessen, erstes Fenster gesetzt.', 'Huecos medidos de nuevo, primera ventana colocada.', 'Aperture rimisurate, prima finestra montata.'),
                T('Windows and doors set and sealed, all open and close easily.', 'Okna i drzwi osadzone i uszczelnione, wszystkie chodzą lekko.', 'Fenster und Türen gesetzt und abgedichtet, alles geht leicht auf und zu.',
                    'Ventanas y puertas colocadas y selladas, todo abre y cierra bien.', 'Finestre e porte montate e sigillate, tutto si apre e chiude bene.'),
                [(T('Windows and doors, made to measure', 'Okna i drzwi na wymiar', 'Fenster und Türen nach Maß', 'Ventanas y puertas a medida', 'Finestre e porte su misura'), 1, 'set', 4200, 0)]),
    'render': (T('Rendering', 'Tynk elewacyjny', 'Außenputz', 'Revoco', 'Intonaco esterno'), 0, None,
               T('Loose render off, mesh and first layer on the lower half.', 'Luźny tynk skuty, siatka i pierwsza warstwa na dolnej połowie.', 'Loser Putz ab, Gewebe und erste Lage auf der unteren Hälfte.',
                   'Revoco suelto retirado, malla y primera capa en la mitad inferior.', 'Tolto l’intonaco staccato, rete e primo strato sulla metà inferiore.'),
               T('Final layer rubbed smooth, the whole front in one go.', 'Ostatnia warstwa zatarta, cała elewacja za jednym razem.', 'Oberputz verrieben, die ganze Front in einem Zug.', 'Capa final fratasada, toda la fachada de una vez.',
                   'Ultimo strato frattazzato, tutta la facciata in una volta.'),
               [(T('Render', 'Tynk elewacyjny', 'Außenputz', 'Mortero de revoco', 'Intonaco esterno'), 60, 'bag', 13, 5), (T('Reinforcing mesh', 'Siatka zbrojąca', 'Armierungsgewebe', 'Malla de refuerzo', 'Rete di armatura'), 110, 'm2', 1.6, 5)]),
    'panels': (T('Solar panels', 'Panele słoneczne', 'Solarmodule', 'Paneles solares', 'Pannelli solari'), 2, None,
               T('Rails fixed to the roof, first row of panels on.', 'Szyny przymocowane do dachu, pierwszy rząd paneli założony.', 'Schienen auf dem Dach befestigt, erste Modulreihe montiert.', 'Raíles fijados al tejado, primera fila de paneles puesta.',
                   'Guide fissate al tetto, prima fila di pannelli montata.'),
               T('All panels connected, inverter started, app explained to the customer.', 'Wszystkie panele podłączone, falownik uruchomiony, aplikacja omówiona z klientem.', 'Alle Module angeschlossen, Wechselrichter gestartet, App dem Kunden erklärt.',
                   'Todos los paneles conectados, inversor en marcha, aplicación explicada al cliente.', 'Tutti i pannelli collegati, inverter avviato, app spiegata al cliente.'),
               [(T('Solar panels', 'Panele słoneczne', 'Solarmodule', 'Paneles solares', 'Pannelli solari'), 10, 'pcs', 118, 2), (T('Inverter', 'Falownik', 'Wechselrichter', 'Inversor', 'Inverter'), 1, 'pcs', 890, 2)]),
    'heatpump': (T('Heat pump', 'Pompa ciepła', 'Wärmepumpe', 'Bomba de calor', 'Pompa di calore'), 2, None,
                 T('Heat pump on its base, tank set up in the cellar.', 'Pompa ciepła na podstawie, zasobnik ustawiony w piwnicy.', 'Wärmepumpe steht auf dem Sockel, Speicher im Keller aufgestellt.', 'Bomba de calor en su base, depósito colocado en el sótano.',
                     'Pompa di calore sulla base, serbatoio sistemato in cantina.'),
                 T('Connected, filled and started, settings explained to the customer.', 'Podłączona, napełniona i uruchomiona, ustawienia omówione z klientem.', 'Angeschlossen, gefüllt und gestartet, Einstellungen dem Kunden erklärt.',
                     'Conectada, llena y en marcha, ajustes explicados al cliente.', 'Collegata, riempita e avviata, impostazioni spiegate al cliente.'),
                 [(T('Heat pump', 'Pompa ciepła', 'Wärmepumpe', 'Bomba de calor', 'Pompa di calore'), 1, 'pcs', 4300, 3), (T('Water tank', 'Zasobnik wody', 'Wasserspeicher', 'Depósito de agua', 'Serbatoio d’acqua'), 1, 'pcs', 620, 3)]),
}
# a second sentence for some days
ALSO = [
    T('The customer came by and is happy with it.', 'Klient zajrzał i jest zadowolony.', 'Der Kunde war kurz da und ist zufrieden.', 'El cliente pasó por aquí y está contento.', 'Il cliente è passato ed è contento.'),
    T('Van parked in the side street, the neighbours know.', 'Samochód stoi w bocznej ulicy, sąsiedzi wiedzą.', 'Der Wagen steht in der Seitenstraße, die Nachbarn wissen Bescheid.', 'Furgoneta en la calle lateral, los vecinos lo saben.',
        'Furgone nella via laterale, i vicini lo sanno.'),
    T('Material for tomorrow is on site.', 'Materiał na jutro jest na budowie.', 'Material für morgen liegt auf der Baustelle.', 'El material para mañana está en la obra.', 'Il materiale per domani è in cantiere.'),
    T('Started half an hour later because of a delivery.', 'Start pół godziny później z powodu dostawy.', 'Eine halbe Stunde später begonnen, wegen einer Lieferung.', 'Empezamos media hora más tarde por una entrega.', 'Iniziato mezz’ora dopo per una consegna.'),
    T('Place left tidy, key is with the customer.', 'Zostawiliśmy porządek, klucz ma klient.', 'Aufgeräumt verlassen, der Schlüssel ist beim Kunden.', 'Todo recogido, la llave la tiene el cliente.', 'Lasciato in ordine, la chiave è dal cliente.'),
]

# word, cover, stages with their days, for a firm
TYPES = {
    'bathroom': (T('Bathroom', 'Łazienka', 'Bad', 'Baño', 'Bagno'), 'site-bathroom', [('demolition', 2), ('pipes', 2), ('wiring', 1), ('walls', 2), ('tiling', 4), ('painting', 1), ('fitting', 1)], False),
    'kitchen': (T('Kitchen', 'Kuchnia', 'Küche', 'Cocina', 'Cucina'), 'site-kitchen', [('demolition', 1), ('wiring', 2), ('walls', 2), ('floor', 2), ('cabinets', 3)], False),
    'roof': (T('Roof', 'Dach', 'Dach', 'Tejado', 'Tetto'), 'site-roof', [('scaffold', 1), ('roof', 7)], False),
    'extension': (T('Extension', 'Rozbudowa', 'Anbau', 'Ampliación', 'Ampliamento'), 'site-extension', [('slab', 3), ('timber', 4), ('roof', 3), ('windows', 2), ('wiring', 2), ('insulation', 2), ('walls', 3), ('floor', 2), ('painting', 2)], False),
    'terrace': (T('Terrace', 'Taras', 'Terrasse', 'Terraza', 'Terrazza'), 'site-terrace', [('slab', 1), ('decking', 3)], False),
    'solar': (T('Solar panels', 'Panele słoneczne', 'Solaranlage', 'Paneles solares', 'Pannelli solari'), 'site-solar', [('scaffold', 1), ('panels', 3)], False),
    'heatpump': (T('Heat pump', 'Pompa ciepła', 'Wärmepumpe', 'Bomba de calor', 'Pompa di calore'), 'site-heatpump', [('slab', 1), ('pipes', 2), ('heatpump', 2)], False),
    'shop': (T('Shop', 'Sklep', 'Laden', 'Tienda', 'Negozio'), 'site-shop', [('demolition', 1), ('wiring', 2), ('walls', 2), ('floor', 3), ('painting', 2), ('cabinets', 2)], True),
    'office': (T('Offices', 'Biura', 'Büros', 'Oficinas', 'Uffici'), 'site-office', [('walls', 2), ('wiring', 2), ('floor', 2), ('painting', 2)], True),
    'facade': (T('House front', 'Elewacja', 'Fassade', 'Fachada', 'Facciata'), 'site-facade', [('scaffold', 1), ('render', 5), ('windows', 2), ('painting', 2)], False),
}
CYCLE = ('roof', 'bathroom', 'office', 'heatpump', 'kitchen', 'terrace', 'solar', 'bathroom', 'shop', 'roof', 'extension', 'facade', 'heatpump', 'kitchen')

FIRMS = [('Ambrelow Shoes', 'shop'), ('Wexholt Architects', 'office'), ('Tolvane Books', 'shop'), ('Dunvale Surveyors', 'office'), ('Ostrelle Hair', 'shop'), ('Myrefield Vets', 'office'), ('Corvenna Cafe', 'shop'), ('Brackmoor Housing', 'office')]
HOMES = 34
STREETS = {
    'en': 'Elm Grove|Mill Lane|Rowan Close|Station Road|Church Walk|Orchard Way|Quay Street|Meadow Rise|Cooper Row|Hazel Bank|Bridge End',
    'pl': 'ul. Lipowa|ul. Młyńska|ul. Jarzębinowa|ul. Dworcowa|ul. Kościelna|ul. Sadowa|ul. Portowa|ul. Łąkowa|ul. Bednarska|ul. Leszczynowa|ul. Mostowa',
    'de': 'Lindenweg|Mühlgasse|Ebereschenweg|Bahnhofstraße|Kirchweg|Obstgartenweg|Hafenstraße|Wiesenweg|Böttchergasse|Haselweg|Brückenstraße',
    'es': 'Calle del Olmo|Calle del Molino|Calle del Serbal|Calle de la Estación|Calle de la Iglesia|Calle del Huerto|Calle del Puerto|Calle del Prado|Calle del Tonel|Calle del Avellano|Calle del Puente',
    'it': 'Via dei Tigli|Via del Mulino|Via dei Sorbi|Via della Stazione|Via della Chiesa|Via del Frutteto|Via del Porto|Via dei Prati|Via dei Bottai|Via dei Noccioli|Via del Ponte',
}

# --------------------------------------------------------- defects, extras, handover --

# what, where, crew, photo, photo after, on which sites
DEFECTS = {
    'tile': (T('Cracked wall tile', 'Pęknięta płytka na ścianie', 'Gesprungene Wandfliese', 'Azulejo agrietado', 'Piastrella crepata'),
        T('Bathroom, wall by the window', 'Łazienka, ściana przy oknie', 'Bad, Wand am Fenster', 'Baño, pared de la ventana', 'Bagno, parete della finestra'), 0, 'defect-tile', 'defect-tile-fixed', ('bathroom',)),
    'silicone': (T('Gap in the shower joint', 'Szczelina w fudze przy prysznicu', 'Lücke in der Duschfuge', 'Hueco en la junta de la ducha', 'Fessura nel giunto della doccia'),
        T('Bathroom, shower', 'Łazienka, prysznic', 'Bad, Dusche', 'Baño, ducha', 'Bagno, doccia'), 0, 'defect-silicone', None, ('bathroom',)),
    'paint': (T('Paint is peeling by the door', 'Farba łuszczy się przy drzwiach', 'Farbe blättert neben der Tür', 'La pintura se levanta junto a la puerta', 'La vernice si stacca vicino alla porta'),
        T('Entrance, beside the door', 'Wejście, obok drzwi', 'Eingang, neben der Tür', 'Entrada, junto a la puerta', 'Ingresso, accanto alla porta'), 3, 'defect-paint', 'defect-paint-fixed', ('shop', 'office', 'extension', 'kitchen')),
    'door': (T('Door hangs crooked', 'Drzwi wiszą krzywo', 'Tür hängt schief', 'La puerta está torcida', 'La porta è storta'), T('Back room', 'Pokój na tyłach', 'Hinterzimmer', 'Cuarto trasero', 'Stanza sul retro'), 3, 'defect-door', None, ('office', 'extension', 'shop')),
    'floor': (T('Scratch in the oak floor', 'Rysa na dębowej podłodze', 'Kratzer im Eichenboden', 'Arañazo en el suelo de roble', 'Graffio sul pavimento di rovere'),
        T('In front of the window', 'Przed oknem', 'Vor dem Fenster', 'Delante de la ventana', 'Davanti alla finestra'), 3, 'defect-floor', None, ('kitchen', 'extension', 'shop')),
    'socket': (T('Socket sits crooked', 'Gniazdko jest krzywo osadzone', 'Steckdose sitzt schief', 'Enchufe mal nivelado', 'Presa montata storta'),
        T('Beside the light switch', 'Obok włącznika światła', 'Neben dem Lichtschalter', 'Junto al interruptor', 'Accanto all’interruttore'), 2, None, None, ('office', 'shop', 'kitchen')),
    'gutter': (T('Gutter drips at the joint', 'Rynna kapie na łączeniu', 'Dachrinne tropft an der Naht', 'El canalón gotea en la unión', 'La grondaia gocciola al giunto'),
        T('Front, left corner', 'Front, lewy róg', 'Vorderseite, linke Ecke', 'Delante, esquina izquierda', 'Davanti, angolo sinistro'), 1, None, None, ('roof', 'extension', 'facade')),
    'render': (T('Fine crack in the render', 'Drobna rysa w tynku', 'Feiner Riss im Putz', 'Grieta fina en el revoco', 'Crepa sottile nell’intonaco'),
        T('Front, above the door', 'Front, nad drzwiami', 'Vorderseite, über der Tür', 'Fachada, sobre la puerta', 'Facciata, sopra la porta'), 0, None, None, ('facade',)),
    'radiator': (T('Radiator stays cold at the top', 'Grzejnik zimny u góry', 'Heizkörper bleibt oben kalt', 'El radiador queda frío arriba', 'Il radiatore resta freddo in alto'),
        T('Upper floor, small room', 'Piętro, mały pokój', 'Obergeschoss, kleines Zimmer', 'Planta alta, cuarto pequeño', 'Piano superiore, stanza piccola'), 2, None, None, ('heatpump',)),
}
EXTRAS = {
    'bathroom': (T('Second niche in the shower wall', 'Druga wnęka w ścianie prysznica', 'Zweite Nische in der Duschwand', 'Segundo hueco en la pared de la ducha', 'Seconda nicchia nella parete della doccia'), 240), 'kitchen': (T('Two more sockets above the worktop',
        'Dwa dodatkowe gniazdka nad blatem', 'Zwei weitere Steckdosen über der Arbeitsplatte', 'Dos enchufes más sobre la encimera', 'Altre due prese sopra il piano'), 180),
    'roof': (T('Roof window in the attic', 'Okno dachowe na poddaszu', 'Dachfenster im Speicher', 'Ventana de tejado en el desván', 'Finestra da tetto in soffitta'), 1150), 'extension': (T('Wider glass door to the garden', 'Szersze drzwi szklane do ogrodu',
        'Breitere Glastür zum Garten', 'Puerta de cristal más ancha al jardín', 'Porta a vetri più larga verso il giardino'), 1480),
    'terrace': (T('Lights in the steps', 'Oświetlenie stopni', 'Licht in den Stufen', 'Luces en los escalones', 'Luci nei gradini'), 320), 'solar': (T('Two more panels on the garage', 'Dwa panele więcej na garażu', 'Zwei weitere Module auf der Garage',
        'Dos paneles más en el garaje', 'Altri due pannelli sul garage'), 560),
    'heatpump': (T('New radiator in the hall', 'Nowy grzejnik w przedpokoju', 'Neuer Heizkörper im Flur', 'Radiador nuevo en el pasillo', 'Nuovo radiatore nel corridoio'), 410), 'shop': (T('Three more lights above the counter', 'Trzy dodatkowe lampy nad ladą',
        'Drei weitere Leuchten über der Theke', 'Tres luces más sobre el mostrador', 'Altre tre luci sopra il banco'), 390),
    'office': (T('Sound-absorbing ceiling in the meeting room', 'Sufit akustyczny w sali spotkań', 'Schalldecke im Besprechungsraum', 'Techo acústico en la sala de reuniones', 'Soffitto fonoassorbente nella sala riunioni'), 860),
        'facade': (T('New letter box and house lamp', 'Nowa skrzynka na listy i lampa', 'Neuer Briefkasten und Hauslampe', 'Buzón y farol nuevos', 'Nuova cassetta delle lettere e lampada'), 210),
}
CHECKS = [T('All defects on the list are fixed', 'Wszystkie usterki z listy usunięte', 'Alle Mängel auf der Liste behoben', 'Todos los defectos de la lista corregidos', 'Tutti i difetti della lista sistemati'),
    T('Site cleaned, rubbish taken away', 'Budowa posprzątana, śmieci wywiezione', 'Baustelle gereinigt, Müll abgefahren', 'Obra limpia, basura retirada', 'Cantiere pulito, rifiuti portati via'),
          T('Everything tested with the customer', 'Wszystko sprawdzone z klientem', 'Alles mit dem Kunden geprüft', 'Todo probado con el cliente', 'Tutto provato con il cliente'),
              T('Papers and guarantees handed over', 'Dokumenty i gwarancje przekazane', 'Unterlagen und Garantien übergeben', 'Documentos y garantías entregados', 'Documenti e garanzie consegnati'),
          T('Keys given back', 'Klucze oddane', 'Schlüssel zurückgegeben', 'Llaves devueltas', 'Chiavi restituite'), T('Photos of the finished work taken', 'Zdjęcia gotowej pracy zrobione', 'Fotos der fertigen Arbeit gemacht', 'Fotos del trabajo terminado hechas',
              'Foto del lavoro finito fatte')]
PARTS = [T('Part 1, start', 'Rata 1, start', 'Rate 1, Beginn', 'Pago 1, inicio', 'Rata 1, inizio'), T('Part 2, halfway', 'Rata 2, półmetek', 'Rate 2, Halbzeit', 'Pago 2, a mitad', 'Rata 2, metà lavori'),
    T('Part 3, handover', 'Rata 3, odbiór', 'Rate 3, Abnahme', 'Pago 3, entrega', 'Rata 3, consegna')]
SHARE = (.3, .4, .3)
# the same firm had us in before: which part of the house it was this time
PART_OF = [T('upper floor', 'piętro', 'Obergeschoss', 'planta alta', 'piano superiore'), T('back rooms', 'zaplecze', 'hintere Räume', 'parte trasera', 'stanze sul retro'), T('entrance', 'wejście', 'Eingangsbereich', 'entrada', 'ingresso'),
    T('basement', 'piwnica', 'Untergeschoss', 'sótano', 'seminterrato'), T('staff room', 'pokój socjalny', 'Pausenraum', 'sala de personal', 'sala del personale')]
DAY_WORD = T('day', 'dzień', 'Tag', 'día', 'giorno')
WEATHER = {1: 'cloud snow rain cloud', 2: 'cloud rain sun snow', 3: 'cloud sun rain wind', 4: 'sun rain cloud', 5: 'sun sun cloud rain', 6: 'sun sun cloud', 7: 'sun sun cloud rain', 8: 'sun sun cloud', 9: 'sun cloud rain', 10: 'cloud rain wind sun',
    11: 'cloud rain wind', 12: 'cloud rain snow sun'}

# The sites one sees today. type, customer, status, promised day, stages: (kind, not before, days, days planned)
NOW = [
    ('bathroom', 0, 'running', 6, [('demolition', -15, 2), ('pipes', -12, 2), ('wiring', -10, 1), ('walls', -8, 2), ('tiling', -1, 4), ('painting', 3, 1), ('fitting', 4, 1)]),
    ('kitchen', 1, 'running', 2, [('demolition', -18, 1), ('wiring', -14, 2), ('walls', -12, 2), ('floor', -8, 2), ('cabinets', -2, 3)]),
    ('roof', 2, 'running', -1, [('scaffold', -8, 1), ('roof', -7, 7, 5)]),
    ('heatpump', 3, 'running', 3, [('slab', -10, 1), ('pipes', -7, 2), ('heatpump', 0, 2)]),
    ('extension', 4, 'running', 26, [('slab', -27, 3), ('timber', -22, 4), ('roof', -15, 3), ('windows', 4, 2), ('wiring', 7, 2), ('insulation', 11, 2), ('walls', 14, 3), ('floor', 18, 2), ('painting', 20, 2)]),
    ('bathroom', 5, 'running', 17, [('demolition', -6, 2), ('pipes', -4, 2), ('wiring', 2, 1), ('walls', 3, 2), ('tiling', 8, 4), ('painting', 14, 1), ('fitting', 15, 1)]),
    ('shop', 'Tolvane Books', 'running', 15, [('demolition', -26, 1), ('wiring', -24, 2), ('walls', -20, 2), ('floor', 6, 2), ('painting', 10, 2), ('cabinets', 12, 2)]),
    ('office', 'Wexholt Architects', 'handover', 1, [('walls', -28, 2), ('wiring', -21, 2), ('floor', -11, 2), ('painting', -4, 2)]),
    ('facade', 6, 'handover', 2, [('scaffold', -43, 1), ('render', -41, 5), ('windows', -31, 2), ('painting', -16, 2)]),
    ('terrace', 7, 'planned', 9, [('slab', 4, 1), ('decking', 5, 3)]),
    ('shop', 'Ambrelow Shoes', 'planned', 31, [('demolition', 7, 1), ('wiring', 9, 2), ('walls', 13, 1), ('floor', 13, 2), ('painting', 21, 1), ('cabinets', 24, 2)]),
    ('solar', 8, 'planned', 18, [('scaffold', 8, 1), ('panels', 14, 3)]),
    ('roof', 9, 'planned', 27, [('scaffold', 13, 1), ('roof', 14, 7)]),
    ('kitchen', 10, 'quote', 45, []), ('terrace', 11, 'quote', 38, []), ('office', 'Myrefield Vets', 'quote', 52, []),
]
A, B, C, D, F, B2, SHOP, OFFICE, FRONT, TERRACE, SHOP2, SOLAR, ROOF2 = range(13)      # places in NOW
NO_CREW = (SHOP2, 'floor')                  # nobody has been given this stage yet
LATE_GOODS = (F, 'windows')                 # should have come yesterday
GOODS_TODAY = ((A, 'painting'), (B2, 'walls'))
ORDER_TODAY = (SHOP, 'floor')               # nobody has ordered the boards, today is the last good day
LATE_MONEY = (FRONT, 1)                     # and the last part of one finished site
# site, defect, state, reported, due, found by
OPEN_DEFECTS = [(A, 'tile', 'open', -1, 1, 'us'), (B, 'floor', 'open', -1, 2, 'us'), (OFFICE, 'paint', 'working', -2, 0, 'customer'), (OFFICE, 'door', 'open', -2, -1, 'customer'), (OFFICE, 'floor', 'open', -2, 4, 'us'),
                (FRONT, 'render', 'open', -4, 3, 'customer'), (FRONT, 'gutter', 'open', -4, 4, 'us')]
OPEN_EXTRAS = [(A, -1, 'asked'), (SHOP, -4, 'asked'), (F, -20, 'approved'), (OFFICE, -12, 'approved'), (C, -5, 'refused')]


class Plan:
    """Which crew is where on which day."""

    def __init__(self):
        self.taken = [set() for _c in CREWS]

    def works(self, c, d):
        return d % 7 not in CREWS[c][1]

    def take(self, c, begin, n, last=None):
        """The first n working days in a row, from `begin` on, on which the crew is free; None when they end after `last`."""
        d = begin
        while last is None or d <= last:
            days, x = [], d
            while len(days) < n and x not in self.taken[c]:
                if self.works(c, x):
                    days.append(x)
                x += 1
            if len(days) == n and self.works(c, d):
                if last is not None and days[-1] > last:
                    return None
                self.taken[c].update(range(days[0], days[-1] + 1))
                return days
            d += 1
        return None

    def give_back(self, c, days):
        self.taken[c].difference_update(range(days[0], days[-1] + 1))


def _site(kind, customer, status, end, stages):
    return {'kind': kind, 'customer': customer, 'status': status, 'end': end, 'stages': stages}


def _build():
    """The sites with their stages, in days from today. The same for every day."""
    R, plan, sites = random.Random(2664), Plan(), []
    firm = {n: k for k, (n, _k) in enumerate(FIRMS)}
    for kind, customer, status, end, wanted in NOW:
        stages = []
        for k, begin, n, *planned in wanted:
            stages.append({'kind': k, 'days': plan.take(KINDS[k][1], begin, n), 'planned': planned[0] if planned else n})
        sites.append(_site(kind, firm[customer] if customer in firm else len(FIRMS) + customer, status, end, stages))
    # what was finished before: each site begins when a crew is free, and is left out when it would reach into today
    used, begin, home, firm_n = {(s['kind'], s['customer']) for s in sites}, BEGIN, 0, 0
    for n in range(200):
        kind = CYCLE[n % len(CYCLE)]
        begin += R.randint(3, 7)
        if begin > -12:
            break
        after, stages = begin, []
        for k, days in TYPES[kind][2]:
            real = days + (R.random() < .14)
            got = plan.take(KINDS[k][1], after, real, -5)
            if not got:
                break
            stages.append({'kind': k, 'days': got, 'planned': days})
            after = got[-1] + (3 if k in ('walls', 'slab') else 1)
        if len(stages) < len(TYPES[kind][2]):
            for s in stages:
                plan.give_back(KINDS[s['kind']][1], s['days'])
            continue
        while True:
            if TYPES[kind][3]:
                pool = [i for i, (_n, k) in enumerate(FIRMS) if k == kind]
                customer, firm_n = pool[firm_n % len(pool)], firm_n + 1
                break
            customer, home = len(FIRMS) + home % HOMES, home + 1
            if (kind, customer) not in used:
                break
        used.add((kind, customer))
        finished = min(-1, stages[-1]['days'][-1] + R.randint(1, 4))
        late = R.random() < .13
        sites.append({**_site(kind, customer, 'done', finished - R.randint(1, 4) if late else finished + R.randint(0, 6), stages), 'finished': finished})
    return sites


def _address(c):
    n = 3 + c * 13 % 87
    return {x: (lambda s: f'{n} {s}' if x == 'en' else f'{s} {n}')(STREETS[x].split('|')[c % 11]) for x in LANGS}


def day(n):
    return '@today' + (f'{n:+d}' if n else '')


def rows(today):
    R, sites = random.Random(17), _build()
    order = sorted(range(len(sites)), key=lambda i: (sites[i]['stages'][0]['days'][0] if sites[i]['stages'] else 99, i))
    at = {i: n for n, i in enumerate(order)}            # place in _build() -> row
    out = {k: [] for k in ('sites', 'stages', 'materials', 'diary', 'photos', 'defects', 'extras', 'checks', 'payments')}
    leads = [next(n for n, t in enumerate(TEAM) if t[3] == c) for c in range(len(CREWS))]
    album = []
    slow = max((i for i, s in enumerate(sites) if -28 <= s.get('finished', -99) <= -18), key=lambda i: sites[i]['finished'], default=None)

    def photo(site, stage, d, kind, name, file, who, text):
        row = {'name': name, 'photo': f'{file}.jpg', 'site': [site], 'day': day(d), 'kind': kind, 'person': [who], 'note': text}
        if stage is not None:
            row['stage'] = [stage]
        album.append((d, file, row))

    seen_customer = {}
    for n, i in enumerate(order):
        s = sites[i]
        word, cover, _recipe, _firm = TYPES[s['kind']]
        address = _address(s['customer'])
        title = join(word, ', ', address)
        seen_customer[title['en']] = seen_customer.get(title['en'], 0) + 1
        where, times = address, seen_customer[title['en']]
        if times > 1:                                   # the same firm had us in before
            where = join(address, ', ', PART_OF[times - 2])
            title = join(word, ', ', where)
        cost = 0
        first = s['stages'][0]['days'][0] if s['stages'] else s['end'] - 14
        lead = leads[KINDS[max(s['stages'], key=lambda x: len(x['days']))['kind']][1]] if s['stages'] else 0
        s['lead'] = lead
        for x in s['stages']:
            word_, crew, picture, going, finished, goods = KINDS[x['kind']]
            stage, days = len(out['stages']), x['days']
            nobody = (i, x['kind']) == NO_CREW
            state = 'done' if days[-1] < 0 else 'running' if days[0] <= 0 else 'planned'
            name = join(word_, ', ', where)
            if any(r['name'] == name for r in out['stages']):
                name = join(word_, ', ', title)
            row = {'name': name, 'site': [n], 'kind': x['kind'], 'start': day(days[0]), 'end': day(days[-1]), 'days': x['planned'], 'status': state}
            if not nobody:
                row.update(crew=[crew], lead=[leads[crew]])
            out['stages'].append(row)
            cost += x['planned'] * SIZE[crew] * HOURS * RATE
            # the material is there before the crew
            big = {'extension': .7 if x['kind'] in ('roof', 'floor') else 1, 'office': 1.4, 'shop': 1.3}.get(s['kind'], 1)
            for name_, q, unit, price, sup in goods:
                if unit != 'set':
                    q = max(1, round(q * big * R.uniform(.85, 1.15)))
                lead_time = SUPPLIERS[sup][1]
                m = {'name': join(name_, ', ', where), 'site': [n], 'stage': [stage], 'supplier': [sup], 'quantity': q, 'unit': unit, 'price': price, 'needed_on': day(days[0]), 'order_by': day(days[0] - lead_time - 2)}
                if not nobody:
                    m['person'] = [leads[crew]]
                cost += q * price
                if (i, x['kind']) == LATE_GOODS:
                    m.update(status='ordered', ordered_on=day(-9), expected=day(-1))
                elif days[0] <= 2:
                    came = min(-1 if days[0] > 0 else 0, days[0] - R.randint(1, 3))
                    m.update(status='here', ordered_on=day(came - lead_time - 1), expected=day(came), arrived_on=day(came))
                elif days[0] - lead_time <= 4 and (i, x['kind']) != ORDER_TODAY:
                    due = 0 if (i, x['kind']) in GOODS_TODAY else max(1, days[0] - R.randint(1, 2))
                    m.update(status='ordered', ordered_on=day(min(-1, due - lead_time)), expected=day(due))
                else:
                    m['status'] = 'to_order'
                out['materials'].append(m)
            # the diary: one page for each crew and day of work
            for k, d in enumerate(days):
                if d > 0:
                    break
                page = {'name': join(name, ', ', join(DAY_WORD, ' ', same(str(k + 1)))), 'site': [n], 'stage': [stage], 'crew': [crew], 'person': [leads[crew]], 'day': day(d)}
                if d == 0 or (d == -1 and x['kind'] == 'cabinets'):
                    page['status'] = 'open'
                else:
                    text = finished if d == days[-1] else going
                    more = ALSO[R.randrange(len(ALSO))] if R.random() < .45 else None
                    sky = WEATHER[(today + dt.timedelta(days=d)).month].split()      # one random number, whatever the month
                    page.update(status='written', hours=SIZE[crew] * HOURS + R.choice((0, 0, 0, 0, -1, 1, 2)), people=SIZE[crew], weather=sky[int(R.random() * len(sky))], text=join(text, ' ', more) if more else text)
                out['diary'].append(page)
            if picture and -60 <= days[0] <= 0:
                d = min(-1, days[-1]) if days[0] < 0 else 0
                photo(n, stage, d, 'before' if x['kind'] == 'demolition' else 'progress', name, picture, leads[crew], finished if d == days[-1] else going)
        price = s['price'] = round((cost if s['stages'] else {'kitchen': 9800, 'terrace': 3400, 'office': 7900}[s['kind']]) * (R.uniform(1.28, 1.52) if s['stages'] else 1.25) / 10) * 10
        site = {'name': title, 'number': same(f'B-{301 + n}'), 'kind': s['kind'], 'customer': [s['customer']], 'address': address, 'status': s['status'], 'lead': [lead], 'start': day(first), 'end': day(s['end']), 'price': price, 'rate': RATE}
        gone = [x for x in s['stages'] if x['days'][0] <= 0 and KINDS[x['kind']][2]]
        site['photo'] = f'{KINDS[gone[-1]["kind"]][2] if s["status"] == "running" and gone else cover}.jpg'
        finished_on = s.get('finished')
        if finished_on is not None:
            site.update(finished_on=day(finished_on), signature=f'signature-{1 + n % 3}.png', signed_by=person(NAMES_FROM + s['customer']))
        if s['status'] in ('done', 'handover'):
            d = finished_on if finished_on is not None else s['stages'][-1]['days'][-1] + 1
            if d >= -60:
                photo(n, None, d, 'finished', title, cover, lead, T('Finished.', 'Gotowe.', 'Fertig.', 'Terminado.', 'Finito.'))
                done = {'office': 4, 'facade': 5}.get(s['kind'], 6) if finished_on is None else 6
                miss = 0 if done < 6 else None
                points = [(k, c) for k, c in enumerate(CHECKS)]
                for k, text in points:
                    out['checks'].append({'name': text, 'site': [n], 'step': k + 1, 'done': finished_on is not None or (k != miss and not (done == 4 and k == 4))})
        out['sites'].append(site)
        s['where'] = where

        # ---- what the customer wanted on top
        if finished_on is not None and R.random() < .4:
            last = s['stages'][-1]['days'][-1]
            _t, amount = EXTRAS[s['kind']]
            asked = R.randint(first, last)
            yes = R.random() < .8
            out['extras'].append({'name': join(EXTRAS[s['kind']][0], ', ', where), 'site': [n], 'price': amount, 'status': 'approved' if yes else 'refused', 'asked_on': day(asked), 'answered_on': day(min(-1, asked + R.randint(1, 3)))})
        # ---- payments: three parts
        if s['stages']:
            last = s['stages'][-1]['days'][-1]
            half = s['stages'][len(s['stages']) // 2]['days'][0]
            on_top = sum(x['price'] for x in out['extras'] if x['site'] == [n] and x['status'] == 'approved') + sum(EXTRAS[s['kind']][1] for j, _d, state in OPEN_EXTRAS if j == i and state == 'approved')
            parts = [round(price * SHARE[0]), round(price * SHARE[1])]
            parts.append(price + on_top - sum(parts))
            when = [first - 8, half, finished_on + 1 if finished_on is not None else max(last, s['end']) + 1]
            for k, d in enumerate(when):
                if when[k] > 0 and s['status'] in ('planned', 'running', 'handover') or d <= 0:
                    row = {'name': join(PARTS[k], ', ', title), 'site': [n], 'amount': parts[k], 'issue_on': day(d), 'due': day(d + 14)}
                    waits = (i, k) in (LATE_MONEY, (slow, 2))
                    if d > 0:
                        row['status'] = 'planned'
                    elif waits or d + 14 >= 0:
                        early = not waits and d + 14 < 9 and n % 3 == 0
                        row['status'] = 'paid' if early else 'sent'
                        if early:
                            row['paid_on'] = day(-R.randint(0, 2) if d < -2 else 0)
                    else:
                        row.update(status='paid', paid_on=day(min(-1, d + 14 + R.randint(-9, 3))))
                    out['payments'].append(row)
        # ---- what was wrong and is repaired
        if finished_on is not None:
            fit = [k for k, v in DEFECTS.items() if s['kind'] in v[5]]
            for k in R.sample(fit, min(len(fit), R.choice((0, 1, 1, 2)))):
                found = finished_on - R.randint(1, 3)
                repaired = min(-1, found + R.randint(0, 5))
                _defect(out, k, n, where, 'accepted' if repaired < -8 else 'fixed', found, found + R.randint(3, 6), R.choice(('us', 'customer')), leads, repaired)

    for i, k, state, found, due, by in OPEN_DEFECTS:
        _defect(out, k, at[i], sites[i]['where'], state, found, due, by, leads)
    # the album: the newest two of every picture
    count = {}
    for d, file, row in sorted(album, key=lambda x: -x[0]):
        count[file] = count.get(file, 0) + 1
        if count[file] <= 2:
            out['photos'].append(row)
    # the customer of the last finished bathroom has called
    last_bath = max((n for n, s in enumerate(out['sites']) if s['kind'] == 'bathroom' and s['status'] == 'done'), key=lambda n: sites[order[n]]['finished'])
    name = join(DEFECTS['silicone'][0], ', ', sites[order[last_bath]]['where'])
    out['defects'] = [d for d in out['defects'] if d['name'] != name]
    _defect(out, 'silicone', last_bath, sites[order[last_bath]]['where'], 'open', -1, 3, 'customer', leads)
    for i, asked, state in OPEN_EXTRAS:
        kind = sites[i]['kind']
        row = {'name': join(EXTRAS[kind][0], ', ', sites[i]['where']), 'site': [at[i]], 'price': EXTRAS[kind][1], 'status': state, 'asked_on': day(asked)}
        if state != 'asked':
            row['answered_on'] = day(asked + 2)
        out['extras'].append(row)

    customers = []
    for c in range(len(FIRMS) + HOMES):
        who = person(NAMES_FROM + c)
        customers.append({'name': same(FIRMS[c][0]) if c < len(FIRMS) else who, 'kind': 'firm' if c < len(FIRMS) else 'home', 'contact': who, 'address': _address(c), 'phone': phone(585 + c), 'email': f'customer{c + 1}@mail.example'})
    return {
        'people': [{'name': name, 'role': role, 'trade': trade, 'photo': f'team-{n + 1}.jpg', 'phone': phone(640 + n), 'email': f'team{n + 1}@marlhaven.example' if n else '@me.email', **({'crew': [c]} if c is not None else {})} for n, (name, role, trade, c) in enumerate(TEAM)],
        'crews': [{'name': name, 'lead': [leads[c]]} for c, (name, _off) in enumerate(CREWS)],
        'customers': customers,
        'suppliers': [{'name': same(name), 'days': days, 'contact': person(NAMES_FROM + len(customers) + k), 'phone': phone(655 + k), 'email': f'supplier{k + 1}@trade.example'} for k, (name, days) in enumerate(SUPPLIERS)],
        **out, 'months': _months(today, out),
    }


def _defect(out, k, site, address, state, found, due, by, leads, repaired=None):
    what, where, crew, before, after, _on = DEFECTS[k]
    row = {'name': join(what, ', ', address), 'site': [site], 'place': where, 'crew': [crew], 'person': [leads[crew]], 'status': state, 'found_by': by, 'found_on': day(found), 'due': day(due)}
    if before:
        row['photo'] = f'{before}.jpg'
    if repaired is not None:
        row['fixed_on'] = day(repaired)
        if after:
            row['photo_after'] = f'{after}.jpg'
    out['defects'].append(row)


def _months(today, out):
    """The twelve finished months, counted from the rows themselves."""
    def month_of(token):
        d = today + dt.timedelta(days=int(token[6:] or 0))
        return d.year * 12 + d.month - 1
    result, now = [], today.year * 12 + today.month - 1
    for back in range(12, 0, -1):
        y, m = divmod(now - back, 12)
        ended = [s for s in out['sites'] if 'finished_on' in s and month_of(s['finished_on']) == now - back]
        result.append({'name': {x: f'{MONTHS[x][m]} {y}' for x in LANGS}, 'month': day((dt.date(y, m + 1, 1) - today).days), 'finished': len(ended), 'on_time': sum(int(s['finished_on'][6:] or 0) <= int(s['end'][6:] or 0) for s in ended),
                       'invoiced': sum(p['amount'] for p in out['payments'] if p['status'] != 'planned' and month_of(p['issue_on']) == now - back),
                       'labour': sum(d['hours'] for d in out['diary'] if 'hours' in d and month_of(d['day']) == now - back) * RATE,
                       'materials': round(sum(x['quantity'] * x['price'] for x in out['materials'] if 'arrived_on' in x and month_of(x['arrived_on']) == now - back))})
    return result
