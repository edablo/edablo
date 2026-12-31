# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/rental.py -- T2602: Northfield Rentals, the made-up rental company
# of the films, as a template: three weeks back and two ahead, twelve months as monthly figures.
#
# There is ONE story: scripts/demo_rental_story.py simulates the company, its cut_window()
# keeps the part a template carries, and this module only says it in five languages and in
# the notation of a template. Rules: scripts/test_story_rental.py, 400 days in a row. PURE.

import datetime as dt
import re

from ..scripts import demo_rental_story as story
from .clinic import MONTHS, T, join, person, phone, same

BACK, AHEAD = 21, 14
OVERDUE = 8
LANGS = tuple(MONTHS)

# (photo of the fleet list) -> name of the kind of machine
KINDS = {
    'mini-excavator': T('Mini excavator 1.8 t', 'Minikoparka 1,8 t', 'Minibagger 1,8 t', 'Miniexcavadora 1,8 t', 'Miniescavatore 1,8 t'),
    'crawler-excavator': T('Crawler excavator 8 t', 'Koparka gąsienicowa 8 t', 'Raupenbagger 8 t', 'Excavadora de orugas 8 t', 'Escavatore cingolato 8 t'),
    'backhoe-loader': T('Backhoe loader', 'Koparko-ładowarka', 'Baggerlader', 'Retroexcavadora', 'Terna'),
    'wheel-loader': T('Wheel loader', 'Ładowarka kołowa', 'Radlader', 'Cargadora de ruedas', 'Pala gommata'),
    'skid-steer': T('Skid steer loader', 'Ładowarka burtowa', 'Kompaktlader', 'Minicargadora', 'Minipala'),
    'site-dumper': T('Site dumper 3 t', 'Wozidło 3 t', 'Dumper 3 t', 'Dumper 3 t', 'Dumper 3 t'),
    'telehandler': T('Telehandler 14 m', 'Ładowarka teleskopowa 14 m', 'Teleskoplader 14 m', 'Manipulador telescópico 14 m', 'Sollevatore telescopico 14 m'),
    'scissor-lift': T('Scissor lift 10 m', 'Podnośnik nożycowy 10 m', 'Scherenbühne 10 m', 'Plataforma de tijera 10 m', 'Piattaforma a forbice 10 m'),
    'boom-lift': T('Articulated boom 16 m', 'Podnośnik przegubowy 16 m', 'Gelenkbühne 16 m', 'Plataforma articulada 16 m', 'Piattaforma articolata 16 m'),
    'spider-lift': T('Spider lift 17 m', 'Podnośnik pająkowy 17 m', 'Raupenbühne 17 m', 'Plataforma de araña 17 m', 'Piattaforma ragno 17 m'),
    'truck-lift': T('Truck-mounted lift 22 m', 'Podnośnik na aucie 22 m', 'LKW-Bühne 22 m', 'Plataforma sobre camión 22 m', 'Piattaforma autocarrata 22 m'),
    'mast-lift': T('Mast lift', 'Podnośnik masztowy', 'Mastbühne', 'Plataforma de mástil', 'Piattaforma a colonna'),
    'mobile-tower': T('Mobile tower', 'Rusztowanie jezdne', 'Fahrgerüst', 'Torre móvil', 'Trabattello'),
    'scaffolding': T('Facade scaffold set', 'Zestaw rusztowania elewacyjnego', 'Fassadengerüst, Satz', 'Andamio de fachada', 'Ponteggio di facciata'),
    'plate-compactor': T('Plate compactor', 'Zagęszczarka płytowa', 'Rüttelplatte', 'Placa vibratoria', 'Piastra vibrante'),
    'rammer': T('Rammer', 'Skoczek', 'Stampfer', 'Pisón', 'Costipatore'),
    'roller': T('Roller 1.5 t', 'Walec 1,5 t', 'Walze 1,5 t', 'Rodillo 1,5 t', 'Rullo 1,5 t'),
    'concrete-saw': T('Concrete saw', 'Przecinarka do betonu', 'Betonsäge', 'Cortadora de hormigón', 'Tagliacalcestruzzo'),
    'core-drill': T('Core drill', 'Wiertnica diamentowa', 'Kernbohrgerät', 'Perforadora de testigos', 'Carotatrice'),
    'concrete-grinder': T('Concrete grinder', 'Szlifierka do betonu', 'Betonschleifer', 'Pulidora de hormigón', 'Levigatrice per calcestruzzo'),
    'demolition-hammer': T('Demolition hammer', 'Młot wyburzeniowy', 'Abbruchhammer', 'Martillo demoledor', 'Martello demolitore'),
    'laser-level': T('Laser level', 'Niwelator laserowy', 'Rotationslaser', 'Nivel láser', 'Livella laser'),
    'generator': T('Generator 20 kVA', 'Agregat 20 kVA', 'Stromerzeuger 20 kVA', 'Generador 20 kVA', 'Generatore 20 kVA'),
    'light-tower': T('Light tower', 'Maszt oświetleniowy', 'Lichtmast', 'Torre de iluminación', 'Torre faro'),
    'compressor': T('Compressor', 'Sprężarka', 'Kompressor', 'Compresor', 'Compressore'),
    'dehumidifier': T('Dehumidifier', 'Osuszacz', 'Bautrockner', 'Deshumidificador', 'Deumidificatore'),
    'oil-heater': T('Oil heater', 'Nagrzewnica olejowa', 'Ölheizer', 'Calefactor de gasóleo', 'Riscaldatore a gasolio'),
}

# In the order of story.CUSTOMERS.
CUSTOMERS = [
    T('Riverside Construction', 'Nadrzeczna Budownictwo', 'Flussufer Bau', 'Ribera Construcciones', 'Riva Costruzioni'),
    T('Southern Roads and Bridges', 'Południowe Drogi i Mosty', 'Süd Straßen und Brücken', 'Caminos y Puentes del Sur', 'Strade e Ponti del Sud'),
    T('Havelbau Construction', 'Hawelbud', 'Havelbau', 'Construcciones Havel', 'Costruzioni Havel'),
    T('Regional Highways Agency', 'Regionalny Zarząd Dróg', 'Landesamt für Straßenbau', 'Agencia Regional de Carreteras', 'Agenzia Regionale Strade'),
    T('Spree Civil Works', 'Sprewa Inżynieria', 'Spree Tiefbau', 'Obras Civiles Spree', 'Opere Civili Spree'),
    T('Green Terrace Homes', 'Zielone Tarasy Domy', 'Grüne Terrasse Wohnbau', 'Casas Terraza Verde', 'Case Terrazza Verde'),
    T('Lakeside Council', 'Gmina Nadjeziorna', 'Gemeinde Seeufer', 'Ayuntamiento del Lago', 'Comune del Lago'),
    T('Oakfield Groundworks', 'Dębowe Pole Roboty Ziemne', 'Eichenfeld Erdbau', 'Excavaciones Robledal', 'Scavi Querceto'),
    T('Stonebridge Builders', 'Kamienny Most Budowa', 'Steinbrück Bauunternehmen', 'Constructora Puente de Piedra', 'Edilizia Ponte di Pietra'),
    T('Northgate Facades', 'Brama Północna Elewacje', 'Nordtor Fassaden', 'Fachadas Puerta Norte', 'Facciate Porta Nord'),
    T('Kiefer Landscaping', 'Sosna Ogrody', 'Kiefer Gartenbau', 'Paisajismo Pinar', 'Giardini Pineta'),
    T('Eastbank Demolition', 'Wschodni Brzeg Rozbiórki', 'Ostufer Abbruch', 'Demoliciones Orilla Este', 'Demolizioni Riva Est'),
    T('Westend Scaffolding', 'Zachód Rusztowania', 'Westend Gerüstbau', 'Andamios Poniente', 'Ponteggi Ponente'),
    T('Smith Electrical', 'Kowal Elektryka', 'Schmied Elektro', 'Electricidad Herrero', 'Fabbri Impianti Elettrici'),
    T('Mill Lake Water Board', 'Wodociągi Młyńskie Jezioro', 'Wasserverband Mühlsee', 'Aguas Lago del Molino', 'Acquedotto Lago del Mulino'),
    T('Topline Roofing', 'Szczyt Dachy', 'Firstlinie Dachbau', 'Tejados Línea Alta', 'Coperture Linea Alta'),
    T('Cherry Paving', 'Wiśnia Brukarstwo', 'Kirsch Pflasterbau', 'Pavimentos Cerezo', 'Pavimentazioni Ciliegio'),
    T('Pinewood Timber Frames', 'Sosnowe Konstrukcje', 'Kiefernholz Holzbau', 'Estructuras de Madera Pino', 'Strutture in Legno Pino'),
    T('Parkside Gardens', 'Ogrody przy Parku', 'Parkseite Gärten', 'Jardines del Parque', 'Giardini del Parco'),
    T('Clearview Glazing', 'Jasny Widok Szyby', 'Klarblick Glasbau', 'Cristalería Vista Clara', 'Vetreria Vista Chiara'),
    T('City Building Yard', 'Miejski Zakład Budowlany', 'Städtischer Bauhof', 'Parque Municipal de Obras', 'Cantiere Comunale'),
    T('Redbrick Renovations', 'Czerwona Cegła Remonty', 'Rotstein Sanierung', 'Reformas Ladrillo Rojo', 'Ristrutturazioni Mattone Rosso'),
    T('Brightline Electrical Services', 'Jasna Linia Elektryka', 'Lichtlinie Elektrotechnik', 'Servicios Eléctricos Línea Clara', 'Servizi Elettrici Linea Chiara'),
    T('Aqua Plumbing and Heating', 'Akwa Hydraulika i Ogrzewanie', 'Aqua Sanitär und Heizung', 'Aqua Fontanería y Calefacción', 'Aqua Idraulica e Riscaldamento'),
    T('Greenway Landscapes', 'Zielona Droga Ogrody', 'Grünweg Landschaftsbau', 'Paisajes Vía Verde', 'Paesaggi Via Verde'),
    T('Metro Fit-Out', 'Metro Wykończenia', 'Metro Innenausbau', 'Metro Interiores', 'Metro Interni'),
    T('Hillcrest Homes', 'Domy na Wzgórzu', 'Hügelkamm Wohnbau', 'Casas de la Colina', 'Case della Collina'),
    T('Warmhome Heating', 'Ciepły Dom Ogrzewanie', 'Warmhaus Heizung', 'Calefacción Hogar Cálido', 'Riscaldamento Casa Calda'),
    T('Canalside Developments', 'Nad Kanałem Inwestycje', 'Kanalufer Projektbau', 'Promociones del Canal', 'Sviluppo Lungocanale'),
    T('Linden Court School Trust', 'Fundacja Szkolna Lipowy Dwór', 'Schulträger Lindenhof', 'Fundación Escolar Los Tilos', 'Fondazione Scolastica dei Tigli'),
    T('Bluewater Pools', 'Błękitna Woda Baseny', 'Blauwasser Poolbau', 'Piscinas Agua Azul', 'Piscine Acqua Blu'),
    T('Sunfield Solar Installations', 'Słoneczne Pole Instalacje', 'Sonnenfeld Solartechnik', 'Instalaciones Solares Campo Sol', 'Impianti Solari Campo Sole'),
    T('Fernwood Tree Care', 'Paprocie Pielęgnacja Drzew', 'Farnwald Baumpflege', 'Cuidado de Árboles Helechal', 'Cura Alberi Felceto'),
    T('Summit Roofing', 'Wierzchołek Dachy', 'Gipfel Bedachungen', 'Tejados La Cumbre', 'Tetti La Vetta'),
    T('Birchwood Fencing', 'Brzezina Ogrodzenia', 'Birkenwald Zaunbau', 'Vallados Abedular', 'Recinzioni Betulleto'),
    T('Harbour Logistics Park', 'Portowy Park Logistyczny', 'Logistikpark Hafen', 'Parque Logístico del Puerto', 'Parco Logistico del Porto'),
    T('Orchard Road Homes', 'Domy przy Sadowej', 'Obstgarten Wohnbau', 'Casas del Huerto', 'Case del Frutteto'),
    T('Agnes Owen', 'Agnieszka Owczarek', 'Agnes Ohm', 'Inés Olmo', 'Agnese Olmi'),
    T('Tom Field', 'Tomasz Polny', 'Tom Feld', 'Tomás Campo', 'Tommaso Campi'),
    T('Martin Gray', 'Marcin Szary', 'Martin Grau', 'Martín Pardo', 'Martino Grigi'),
]
CITIES = [
    T('London', 'Warszawa', 'Berlin', 'Madrid', 'Roma'), T('Reading', 'Piaseczno', 'Potsdam', 'Getafe', 'Tivoli'),
    T('Watford', 'Pruszków', 'Falkensee', 'Alcobendas', 'Frascati'), T('Croydon', 'Otwock', 'Teltow', 'Leganés', 'Pomezia'),
    T('Luton', 'Legionowo', 'Oranienburg', 'Móstoles', 'Velletri'), T('Slough', 'Marki', 'Bernau', 'Coslada', 'Ciampino'),
]
TEAM = {
    'Thomas Reed': T('Thomas Reed', 'Tomasz Redzki', 'Thomas Ried', 'Tomás Redondo', 'Tommaso Redi'),
    'Emma Clarke': T('Emma Clarke', 'Emma Klarska', 'Emma Klar', 'Emma Clavero', 'Emma Clari'),
    'Anna Lewis': T('Anna Lewis', 'Anna Lewicka', 'Anna Lewin', 'Ana Luis', 'Anna Luisi'),
    'Jonas Weber': T('Jonas Weber', 'Jonasz Weber', 'Jonas Weber', 'Jonás Vera', 'Giona Tessitore'),
    'Paul Harris': T('Paul Harris', 'Paweł Harasim', 'Paul Harms', 'Pablo Haro', 'Paolo Arrighi'),
    'Mia Novak': T('Mia Novak', 'Mia Nowak', 'Mia Novak', 'Mía Nova', 'Mia Novelli'),
    'Ryan Brooks': T('Ryan Brooks', 'Roman Brzeski', 'Rainer Brock', 'Raúl Arroyo', 'Rino Ruscelli'),
    'Lukas Brandt': T('Lukas Brandt', 'Łukasz Brandt', 'Lukas Brandt', 'Lucas Blanco', 'Luca Brandi'),
    'Sofia Marin': T('Sofia Marin', 'Zofia Marzec', 'Sofia Marin', 'Sofía Marín', 'Sofia Marini'),
}
# (number in story.PARTS, picture) -> name; 24 of the 45 parts
PARTS = {
    0: T('Oil filter, small engine', 'Filtr oleju, mały silnik', 'Ölfilter, kleiner Motor', 'Filtro de aceite, motor pequeño', 'Filtro olio, motore piccolo'),
    1: T('Oil filter, large engine', 'Filtr oleju, duży silnik', 'Ölfilter, großer Motor', 'Filtro de aceite, motor grande', 'Filtro olio, motore grande'),
    2: T('Air filter, small', 'Filtr powietrza, mały', 'Luftfilter, klein', 'Filtro de aire, pequeño', "Filtro aria, piccolo"),
    4: T('Fuel filter', 'Filtr paliwa', 'Kraftstofffilter', 'Filtro de combustible', 'Filtro carburante'),
    5: T('Hydraulic return filter', 'Filtr powrotny hydrauliki', 'Hydraulik-Rücklauffilter', 'Filtro de retorno hidráulico', 'Filtro di ritorno idraulico'),
    7: T('Hydraulic hose 1/2 in, 1 m', 'Wąż hydrauliczny 1/2 cala, 1 m', 'Hydraulikschlauch 1/2 Zoll, 1 m', 'Manguera hidráulica 1/2", 1 m', 'Tubo idraulico 1/2", 1 m'),
    8: T('Hydraulic hose 3/8 in, 0.6 m', 'Wąż hydrauliczny 3/8 cala, 0,6 m', 'Hydraulikschlauch 3/8 Zoll, 0,6 m', 'Manguera hidráulica 3/8", 0,6 m', 'Tubo idraulico 3/8", 0,6 m'),
    11: T('Bucket tooth, mini excavator', 'Ząb łyżki, minikoparka', 'Löffelzahn, Minibagger', 'Diente de cazo, miniexcavadora', 'Dente benna, miniescavatore'),
    12: T('Bucket tooth, 8 t excavator', 'Ząb łyżki, koparka 8 t', 'Löffelzahn, Bagger 8 t', 'Diente de cazo, excavadora 8 t', 'Dente benna, escavatore 8 t'),
    15: T('Tyre, skid steer loader', 'Opona, ładowarka burtowa', 'Reifen, Kompaktlader', 'Neumático, minicargadora', 'Pneumatico, minipala'),
    17: T('Solid tyre, scissor lift', 'Opona pełna, podnośnik nożycowy', 'Vollgummireifen, Scherenbühne', 'Rueda maciza, plataforma de tijera', 'Ruota piena, piattaforma a forbice'),
    18: T('Track pad set', 'Komplet nakładek gąsienic', 'Kettenpolster, Satz', 'Juego de tejas de oruga', 'Set pattini cingolo'),
    19: T('Battery 12 V 74 Ah', 'Akumulator 12 V 74 Ah', 'Batterie 12 V 74 Ah', 'Batería 12 V 74 Ah', 'Batteria 12 V 74 Ah'),
    20: T('Battery 12 V 110 Ah', 'Akumulator 12 V 110 Ah', 'Batterie 12 V 110 Ah', 'Batería 12 V 110 Ah', 'Batteria 12 V 110 Ah'),
    22: T('V-belt, plate compactor', 'Pasek klinowy, zagęszczarka', 'Keilriemen, Rüttelplatte', 'Correa trapezoidal, placa vibratoria', 'Cinghia trapezoidale, piastra vibrante'),
    23: T('Alternator belt', 'Pasek alternatora', 'Lichtmaschinenriemen', 'Correa del alternador', 'Cinghia alternatore'),
    25: T('Cylinder seal kit, boom', 'Uszczelnienia siłownika wysięgnika', 'Dichtsatz Auslegerzylinder', 'Kit de juntas, cilindro de pluma', 'Kit guarnizioni, cilindro braccio'),
    29: T('LED work lamp', 'Lampa robocza LED', 'LED-Arbeitsleuchte', 'Faro de trabajo LED', 'Faro da lavoro LED'),
    31: T('Light tower LED panel', 'Panel LED masztu oświetleniowego', 'LED-Panel für Lichtmast', 'Panel LED de torre de iluminación', 'Pannello LED per torre faro'),
    33: T('Engine oil 10W-40, 5 l', 'Olej silnikowy 10W-40, 5 l', 'Motoröl 10W-40, 5 l', 'Aceite de motor 10W-40, 5 l', 'Olio motore 10W-40, 5 l'),
    34: T('Hydraulic oil HV46, 20 l', 'Olej hydrauliczny HV46, 20 l', 'Hydrauliköl HV46, 20 l', 'Aceite hidráulico HV46, 20 l', 'Olio idraulico HV46, 20 l'),
    38: T('Spark plug, compactor', 'Świeca zapłonowa, zagęszczarka', 'Zündkerze, Rüttelplatte', 'Bujía, placa vibratoria', 'Candela, piastra vibrante'),
    39: T('Spark plug, generator', 'Świeca zapłonowa, agregat', 'Zündkerze, Stromerzeuger', 'Bujía, generador', 'Candela, generatore'),
    41: T('Diamond blade 350 mm', 'Tarcza diamentowa 350 mm', 'Diamantscheibe 350 mm', 'Disco de diamante 350 mm', 'Disco diamantato 350 mm'),
}
SUPPLIERS = [
    T('Brandt Hydraulics Supply', 'Brandt Hydraulika', 'Brandt Hydraulikbedarf', 'Suministros Hidráulicos Brandt', 'Forniture Idrauliche Brandt'),
    T('Lindner Parts Service', 'Lindner Części', 'Lindner Teileservice', 'Recambios Lindner', 'Ricambi Lindner'),
    T('Eastside Spare Parts', 'Wschód Części Zamienne', 'Ostseite Ersatzteile', 'Repuestos del Este', 'Ricambi Lato Est'),
    T('Kessler Filter Trade', 'Kessler Filtry', 'Kessler Filterhandel', 'Filtros Kessler', 'Filtri Kessler'),
]

# Every sentence of the story, keyed by its English text (numbers as #).
TEXTS = {x['en']: x for x in (
    T('CONFLICT: a second booking overlaps this one.', 'KONFLIKT: druga rezerwacja nakłada się na tę.', 'KONFLIKT: Eine zweite Buchung überschneidet sich mit dieser.',
      'CONFLICTO: otra reserva se solapa con esta.', 'CONFLITTO: una seconda prenotazione si sovrappone a questa.'),
    T('CONFLICT: machine already reserved for another customer. Swap to a free machine.', 'KONFLIKT: maszyna jest już zarezerwowana dla innego klienta. Zamień na wolną.',
      'KONFLIKT: Maschine ist schon für einen anderen Kunden reserviert. Auf eine freie Maschine tauschen.',
      'CONFLICTO: la máquina ya está reservada para otro cliente. Cambiar por una libre.', 'CONFLITTO: macchina già prenotata per un altro cliente. Passare a una libera.'),
    T('Cancelled by phone: site not ready.', 'Odwołane telefonicznie: budowa niegotowa.', 'Telefonisch storniert: Baustelle nicht bereit.',
      'Cancelado por teléfono: la obra no está lista.', 'Annullato per telefono: cantiere non pronto.'),
    T('Cancelled: credit limit exceeded. Customer has to pay the open invoices first.', 'Anulowane: przekroczony limit kredytowy. Klient musi najpierw zapłacić zaległe faktury.',
      'Storniert: Kreditlimit überschritten. Der Kunde muss zuerst die offenen Rechnungen bezahlen.',
      'Cancelado: límite de crédito superado. El cliente debe pagar antes las facturas pendientes.', 'Annullato: limite di credito superato. Il cliente deve prima pagare le fatture aperte.'),
    T('Customer postponed the job.', 'Klient przełożył prace.', 'Kunde hat den Auftrag verschoben.', 'El cliente ha aplazado el trabajo.', 'Il cliente ha rinviato il lavoro.'),
    T('Do not hand over: statutory inspection expired. Inspection planned first.', 'Nie wydawać: badanie okresowe straciło ważność. Najpierw zaplanowane badanie.',
      'Nicht ausgeben: Prüfung abgelaufen. Zuerst ist die Prüfung geplant.',
      'No entregar: inspección obligatoria caducada. Antes está prevista la inspección.', 'Non consegnare: verifica periodica scaduta. Prima è prevista la verifica.'),
    T('Overdue: customer not answering.', 'Po terminie: klient nie odbiera.', 'Überfällig: Kunde meldet sich nicht.', 'Con retraso: el cliente no contesta.', 'In ritardo: il cliente non risponde.'),
    T('Overdue: customer not answering. Called twice.', 'Po terminie: klient nie odbiera. Dzwoniono dwa razy.', 'Überfällig: Kunde meldet sich nicht. Zweimal angerufen.',
      'Con retraso: el cliente no contesta. Dos llamadas.', 'In ritardo: il cliente non risponde. Chiamato due volte.'),
    T('Took a smaller machine instead.', 'Wziął zamiast tego mniejszą maszynę.', 'Hat stattdessen eine kleinere Maschine genommen.', 'Se llevó una máquina más pequeña.', 'Ha preso una macchina più piccola.'),
    T('Weather: job moved to next season.', 'Pogoda: prace przeniesione na następny sezon.', 'Wetter: Auftrag auf die nächste Saison verschoben.',
      'Tiempo: trabajo aplazado a la próxima temporada.', 'Meteo: lavoro spostato alla prossima stagione.'),
    T('# h service: oil, filters, greasing, check list.', 'Przegląd co # h: olej, filtry, smarowanie, lista kontrolna.', '#-h-Wartung: Öl, Filter, Abschmieren, Checkliste.',
      'Mantenimiento de # h: aceite, filtros, engrase, lista de control.', 'Tagliando delle # h: olio, filtri, ingrassaggio, lista di controllo.'),
    T('Annual statutory inspection of the lifting equipment.', 'Coroczne badanie okresowe podnośnika.', 'Jährliche Prüfung der Hebebühne.',
      'Inspección obligatoria anual del equipo de elevación.', "Verifica periodica annuale dell'apparecchio di sollevamento."),
    T('Boom hit an edge, deep gouge down to the steel.', 'Wysięgnik uderzył o krawędź, głęboka rysa do stali.', 'Ausleger an eine Kante gestoßen, tiefe Kerbe bis auf den Stahl.',
      'La pluma golpeó un canto, marca profunda hasta el acero.', "Il braccio ha urtato uno spigolo, solco profondo fino all'acciaio."),
    T('Bucket edge dented.', 'Wgnieciona krawędź łyżki.', 'Löffelkante verbeult.', 'Borde del cazo abollado.', 'Bordo della benna ammaccato.'),
    T('Bucket linkage worn, bushings to replace.', 'Zużyty mechanizm łyżki, tuleje do wymiany.', 'Löffelgestänge verschlissen, Buchsen zu ersetzen.',
      'Articulación del cazo gastada, cambiar los casquillos.', 'Leveraggio della benna usurato, boccole da sostituire.'),
    T('Frame bent after a fall, must be checked before the next hire.', 'Rama wygięta po upadku, sprawdzić przed następnym wynajmem.', 'Rahmen nach Sturz verbogen, vor der nächsten Vermietung prüfen.',
      'Bastidor doblado tras una caída, revisar antes del próximo alquiler.', 'Telaio piegato dopo una caduta, da controllare prima del prossimo noleggio.'),
    T('Front tyre flat, valve torn off.', 'Przednia opona bez powietrza, urwany zawór.', 'Vorderreifen platt, Ventil abgerissen.', 'Rueda delantera pinchada, válvula arrancada.', 'Pneumatico anteriore a terra, valvola strappata.'),
    T('Front tyre torn, rim damaged.', 'Rozdarta przednia opona, uszkodzona felga.', 'Vorderreifen gerissen, Felge beschädigt.', 'Rueda delantera rajada, llanta dañada.', 'Pneumatico anteriore lacerato, cerchio danneggiato.'),
    T('Housing scraped, paint damaged.', 'Porysowana obudowa, uszkodzony lakier.', 'Gehäuse zerkratzt, Lack beschädigt.', 'Carcasa rayada, pintura dañada.', 'Carcassa graffiata, vernice danneggiata.'),
    T('Planned by the daily check: # h to the next service.', 'Zaplanowane po codziennej kontroli: # h do następnego przeglądu.', 'Bei der täglichen Kontrolle geplant: # h bis zur nächsten Wartung.',
      'Planificado en el control diario: # h hasta el próximo mantenimiento.', 'Pianificato dal controllo giornaliero: # h al prossimo tagliando.'),
    T('Platform control box damaged, no proportional control.', 'Uszkodzony pulpit platformy, brak płynnego sterowania.', 'Steuerpult der Bühne beschädigt, keine Proportionalsteuerung.',
      'Mando de la plataforma dañado, sin control proporcional.', 'Quadro comandi della piattaforma danneggiato, nessun controllo proporzionale.'),
    T('Scratch on the boom, paint damaged.', 'Rysa na wysięgniku, uszkodzony lakier.', 'Kratzer am Ausleger, Lack beschädigt.', 'Arañazo en la pluma, pintura dañada.', 'Graffio sul braccio, vernice danneggiata.'),
    T('Track tensioner damaged, machine pulls to the left.', 'Uszkodzony napinacz gąsienicy, maszyna ściąga w lewo.', 'Kettenspanner beschädigt, Maschine zieht nach links.',
      'Tensor de oruga dañado, la máquina se va a la izquierda.', 'Tendicingolo danneggiato, la macchina tira a sinistra.'),
    T('Undercarriage packed with mud, track guide worn.', 'Podwozie oblepione błotem, zużyta prowadnica gąsienicy.', 'Unterwagen voller Schlamm, Kettenführung verschlissen.',
      'Tren de rodaje lleno de barro, guía de oruga gastada.', 'Sottocarro pieno di fango, guida del cingolo usurata.'),
    T('Work light cracked.', 'Pęknięta lampa robocza.', 'Arbeitsscheinwerfer gesprungen.', 'Faro de trabajo roto.', 'Faro da lavoro incrinato.'),
    T('Worn parts replaced after hire.', 'Zużyte części wymienione po wynajmie.', 'Verschleißteile nach der Miete ersetzt.', 'Piezas gastadas cambiadas tras el alquiler.', 'Parti usurate sostituite dopo il noleggio.'),
    T('Framework contract since 2023. Site managers order by phone; invoices go to Accounts.', 'Umowa ramowa od 2023. Kierownicy budów zamawiają telefonicznie, faktury idą do księgowości.',
      'Rahmenvertrag seit 2023. Bauleiter bestellen telefonisch, Rechnungen gehen an die Buchhaltung.',
      'Contrato marco desde 2023. Los jefes de obra piden por teléfono; las facturas van a contabilidad.', 'Contratto quadro dal 2023. I capicantiere ordinano per telefono; le fatture vanno in contabilità.'),
    T('Public tender framework. Payment 30 days, often later.', 'Umowa z przetargu publicznego. Płatność 30 dni, często później.', 'Rahmen aus öffentlicher Ausschreibung. Zahlung 30 Tage, oft später.',
      'Acuerdo por licitación pública. Pago a 30 días, a menudo más tarde.', 'Accordo da gara pubblica. Pagamento a 30 giorni, spesso più tardi.'),
)}
_NUMBER = re.compile(r'\d+(?:\.\d+)?')

CATEGORY = {'Earthmoving': 'earth', 'Access': 'height', 'Compaction': 'compaction', 'Concrete & tools': 'building', 'Power & climate': 'power'}
JOB = {'Manager': 'manager', 'Office': 'office', 'Yard': 'yard', 'Mechanic': 'mechanic'}
YARD = {'North yard': 'north', 'South yard': 'south'}
STATE = {'Available': 'available', 'Rented': 'out', 'In service': 'service'}
TYPE = {'Construction company': 'construction', 'Installer': 'installer', 'Landscaping': 'landscaping', 'Public sector': 'public', 'Private person': 'private'}
CREDIT = {'Active': 'active', 'On hold': 'on_hold', 'Blocked': 'blocked'}
TRANSPORT = {'Customer collects': 'collect', 'Delivery': 'delivery', 'Delivery and pickup': 'both'}
FUEL = {'Full': 'full', '3/4': 'three_quarters', '1/2': 'half'}
CONDITION = {'No remarks': 'ok', 'Minor damage': 'minor', 'Serious damage': 'serious'}
WORK = {'Interval service': 'interval', 'Statutory inspection': 'inspection', 'Damage repair': 'damage', 'Wear repair': 'wear'}
PROGRESS = {'Planned': 'planned', 'In progress': 'progress', 'Waiting for parts': 'waiting', 'Done': 'done'}


def say(text):
    """A sentence of the story in every language; one without a translation is an error."""
    if text in TEXTS:
        return TEXTS[text]
    n = _NUMBER.findall(text)
    out = TEXTS[_NUMBER.sub('#', text)]
    for x in n:
        out = {lang: v.replace('#', x if lang == 'en' else x.replace('.', ','), 1) for lang, v in out.items()}
    return out


def settle(S):
    """The big demo has some forty unpaid invoices past their date, enough for its films. A visitor
    of the template would read a company in trouble, so all but OVERDUE of them are paid here.
    Kept: three of the customer who is blocked, the two old ones of the largest customer, then the
    newest. Done before the cut, so balances, credit status and the kept bookings follow."""
    T, day = S.today, dt.timedelta(days=1)
    every = {b['Number']: b for b in S['Bookings']}
    fleet = {e['Inventory number'] for e in S['Equipment'] if e['Category'] != 'Attachments'}
    shown = [i for i in S['Invoices'] if every[i['Booking']]['Equipment'] in fleet]
    late = sorted((i for i in S['Invoices'] if not i['Paid on'] and i['Payment due'] < T),
                  key=lambda i: (i['Payment due'], i['Number']), reverse=True)
    mine = [i for i in late if every[i['Booking']]['Equipment'] in fleet]
    blocked = next((c for c in S['Customers'] if c['Status'] == 'Blocked'), None)
    keep = [i for i in mine if blocked and i['_customer'] == blocked['Name']][:3]
    keep += [i for i in mine if i['_customer'] == S['Customers'][0]['Name'] and i not in keep][-2:]
    keep += [i for i in mine if i not in keep][:max(0, OVERDUE - len(keep))]
    for i in late:
        if not any(i is k for k in keep):
            paid = min(i['Payment due'] + (3 + int(i['Number'][-1])) * day, T - day)
            while paid.weekday() >= 5 and paid > i['Issued on']:
                paid -= day
            i['Paid on'], i['Status'] = paid, 'Paid'
    if blocked:                                # owes less now; the limit goes down with it
        owed = sum(story.calc_invoice_gross(i, every) for i in shown if not i['Paid on'] and i['_customer'] == blocked['Name'])
        blocked['Credit limit'] = float(max(500, int(owed / 1.4 / 500) * 500))
    return S


def cut(today):
    """The year of the big demo, settled and cut to the days the template shows."""
    return story.cut_window(settle(story.build_story(today)), BACK, AHEAD)


def rows(today):
    return tell(cut(today), today)


def tell(S, today):
    """The rows of the template from an already cut story."""

    def day(d):
        n = (d - today).days
        return '@today' + (f'{n:+d}' if n else '')

    def at(moment):
        return f'{day(moment.date())}T{moment:%H:%M}'

    def filled(row):
        return {k: v for k, v in row.items() if v not in (None, '', [])}

    def photos(keys):
        return [f'{k}.jpg' for k in keys]

    people = [e for e in S['Employees'] if e['Job'] != 'Driver']      # routes stay in the big demo
    who = {e['Full name']: [i] for i, e in enumerate(people)}
    machine = {e['Inventory number']: i for i, e in enumerate(S['Equipment'])}
    client = {c['Name']: i for i, c in enumerate(S['Customers'])}
    contacts = {}

    def contact(name):
        """The person who ordered, with one made-up name per person and language."""
        if name in [c[0] for c in story.CUSTOMERS]:
            return CUSTOMERS[client[name]]                            # a private person
        return person(contacts.setdefault(name, 300 + len(contacts)))

    customers = [filled({
        'name': CUSTOMERS[i], 'type': TYPE[c['Type']], 'city': CITIES[0 if c['City'] == 'Berlin' else 1 + i % 5],
        'phone': phone(200 + i), 'email': f'office{i + 1}@customer.example', 'adviser': who[c['Account manager']],
        'credit_limit': c['Credit limit'], 'status': CREDIT[c['Status']], 'notes': c['Notes'] and say(c['Notes'])})
        for i, c in enumerate(S['Customers'])]

    team = [{
        'name': TEAM[e['Full name']], 'photo': e['Photo'] + '.jpg', 'job': JOB[e['Job']], 'yard': YARD[e['Yard']],
        'phone': phone(100 + i), 'email': e['Email'], 'started': day(e['Started on'])} for i, e in enumerate(people)]

    equipment = [filled({
        'name': join(same(e['Inventory number']), ' ', KINDS[e['Photo']]), 'photo': e['Photo'] + '.jpg', 'code': e['Inventory number'],
        'category': CATEGORY[e['Category']], 'maker': same(e['Maker / Model']), 'year': e['Year built'], 'yard': YARD[e['Yard']],
        'status': STATE[e['State']], 'rate': e['Daily rate'], 'deposit': e['Deposit'], 'worth': e['Replacement value'],
        'meter_start': e['_meter'], 'interval': e['Service interval [h]'],
        'last_service': e['_stats']['last_service'] if e['_metered'] else None,
        'inspection_until': e['_stats']['inspection_valid_until'] and day(e['_stats']['inspection_valid_until'])})
        for e in S['Equipment']]

    hire, rentals = {}, []
    for b in S['Bookings']:
        hire[b['Number']] = len(rentals)
        rentals.append(filled({
            'name': join(same(b['Number']), ' - ', CUSTOMERS[client[b['Customer']]]),      # not the machine: a booking can move to another one (T2742)
            'customer': [client[b['Customer']]], 'contact': contact(b['Ordered by']), 'equipment': [machine[b['Equipment']]],
            'booked_on': day(b['Booked on']), 'date_from': day(b['From']), 'date_to': day(b['To']),
            'status': b['Status'].lower(), 'rate': b['Daily rate'], 'discount': b['Discount %'],
            'transport': TRANSPORT[b['Transport']], 'transport_fee': b['Transport fee'], 'adviser': who[b['Adviser']],
            'notes': b['Notes'] and say(b['Notes'])}))

    protocol, handovers = {}, []
    for h in S['Handovers']:
        b = h['_booking']
        protocol[h['Document']] = len(handovers)
        handovers.append(filled({
            'name': h['Document'], 'rental': [hire[h['Booking']]], 'equipment': [machine[b['Equipment']]],
            'customer': [client[b['Customer']]], 'out_at': at(h['Handed over on']), 'out_by': who[h['Handed over by']],
            'hours_out': h['Hours out'], 'fuel_out': FUEL.get(h['Fuel out']), 'photos_out': photos(h['Photos out']),
            'in_at': h['Returned on'] and at(h['Returned on']), 'in_by': h['Taken back by'] and who[h['Taken back by']],
            'hours_in': h['Hours in'], 'fuel_in': FUEL.get(h['Fuel in']), 'photos_in': photos(h['Photos in']),
            'condition': CONDITION.get(h['Condition on return']), 'damage': h['Damage notes'] and say(h['Damage notes'])}))

    service = []
    for s in S['Service orders']:
        origin = s['Origin handover'] and protocol.get(s['Origin handover']['Document'])
        service.append(filled({
            'name': s['Order'], 'equipment': [machine[s['Equipment']]], 'kind': WORK[s['Kind']], 'status': PROGRESS[s['Status']],
            'planned': day(s['Planned date']), 'done_on': s['Done on'] and day(s['Done on']), 'mechanic': who[s['Mechanic']],
            'meter': s['Hour meter'], 'hours': s['_hours'], 'parts_cost': s['_parts'], 'charge': s['Charge the customer'],
            'handover': None if origin is None else [origin], 'photos': photos(s['Photos']), 'description': say(s['Description'])}))

    booking = {b['Number']: b for b in S['Bookings']}
    invoices = [filled({
        'name': i['Number'], 'rental': [hire[i['Booking']]], 'customer': [client[booking[i['Booking']]['Customer']]],
        'kind': 'hire' if i['Kind'] == 'Hire' else 'damage', 'status': i['Status'].lower(), 'issued': day(i['Issued on']),
        'due': day(i['Payment due']), 'other': i['Other charges'], 'paid_on': i['Paid on'] and day(i['Paid on'])})
        for i in S['Invoices']]

    parts = [{
        'name': PARTS[n], 'code': p['Part no.'], 'photo': p['Photo'] + '.jpg', 'price': p['Unit price'], 'stock': p['In stock'],
        'minimum': p['Reorder level'], 'supplier': SUPPLIERS[n % len(SUPPLIERS)]}
        for n, p in enumerate(S['Parts']) if n in PARTS]

    months = [{
        'name': {x: f"{MONTHS[x][m['Month start'].month - 1]} {m['Month start'].year}" for x in LANGS}, 'month': day(m['Month start']),
        'available_days': m['Available machine-days'], 'rented_days': m['Rented machine-days'], 'revenue': m['Revenue']}
        for m in S['Monthly figures']]

    tables = {'customers': customers, 'team': team, 'equipment': equipment, 'rentals': rentals, 'handovers': handovers,
              'service': service, 'invoices': invoices, 'parts': parts, 'months': months}
    # 13000.0 is refused by a field without decimals, 13000 is not
    return {tk: [{k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in row.items()} for row in table]
            for tk, table in tables.items()}
