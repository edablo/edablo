# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/kitchen.py -- T2607: Quillmere Kitchen, a made-up kitchen that
# cooks and delivers daily meals: four menu lines, about ninety customers, three rounds.
#
# An order runs from a day to a day; nothing is written per day, so the portions of today
# and tomorrow are computed in the database (app_templates/kitchen.json). Small stories:
# one family with three orders, orders that end this week, two customers who owe money,
# one address that is missing, a party tomorrow.
#
# Rules, checked by scripts/test_story_kitchen.py for 400 days in a row: a skipped day is a
# delivery day of its order; a green dish has no meat or fish; nobody but the two owes money;
# the driver of a customer is the one of the round; the diary adds up with the orders.
#
# No field about anybody's health: "leave out" is a choice. PURE.

import datetime as dt
import functools
import random
from collections import Counter

from . import kitchen_recipes
from .clinic import T, person, phone, same

NAMES_FROM = 765                # the clinic and the retreats use the made-up names before this one
MONDAY = dt.date(2024, 1, 1)    # a Monday; the formulas of the template count from it too

# ------------------------------------------------------------------------ the dishes --

# key, name, course, kind, contains, cost of a portion, description
DISHES = [
    ('soup-tomato', T('Roasted tomato soup', 'Zupa z pieczonych pomidorów', 'Suppe aus gerösteten Tomaten', 'Sopa de tomate asado', 'Zuppa di pomodori arrosto'), 'soup',
        'vegetarian', ('gluten', 'milk'), 1.4,
     T('Tomatoes from the oven, basil, a spoon of cream and sourdough bread.', 'Pomidory z pieca, bazylia, łyżka śmietany i chleb na zakwasie.',
         'Tomaten aus dem Ofen, Basilikum, ein Löffel Sahne und Sauerteigbrot.', 'Tomates al horno, albahaca, una cucharada de nata y pan de masa madre.',
         'Pomodori al forno, basilico, un cucchiaio di panna e pane a lievito madre.')),
    ('soup-pumpkin', T('Pumpkin and ginger soup', 'Zupa dyniowa z imbirem', 'Kürbissuppe mit Ingwer', 'Crema de calabaza y jengibre', 'Zuppa di zucca e zenzero'), 'soup', 'vegan', (), 1.3,
     T('Smooth and mild, with toasted pumpkin seeds.', 'Gładka i łagodna, z prażonymi pestkami dyni.', 'Cremig und mild, mit gerösteten Kürbiskernen.',
         'Suave, con pipas de calabaza tostadas.', 'Vellutata e delicata, con semi di zucca tostati.')),
    ('soup-chicken', T('Chicken noodle soup', 'Rosół z makaronem', 'Hühnersuppe mit Nudeln', 'Sopa de pollo con fideos', 'Brodo di pollo con pastina'), 'soup', 'meat', ('gluten', 'egg',
        'celery'), 1.8,
     T('A clear broth, cooked for four hours, with carrots and parsley.', 'Klarowny bulion gotowany cztery godziny, z marchewką i natką.',
         'Klare Brühe, vier Stunden gekocht, mit Karotten und Petersilie.', 'Caldo claro cocido cuatro horas, con zanahoria y perejil.', 'Brodo limpido cotto quattro ore, con carote e prezzemolo.')),
    ('soup-leek', T('Leek and potato soup', 'Zupa porowo-ziemniaczana', 'Lauch-Kartoffel-Suppe', 'Crema de puerro y patata', 'Zuppa di porri e patate'), 'soup', 'vegetarian', ('milk',), 1.2,
     T('Creamy, with chives and black pepper.', 'Kremowa, ze szczypiorkiem i czarnym pieprzem.', 'Cremig, mit Schnittlauch und schwarzem Pfeffer.',
         'Cremosa, con cebollino y pimienta negra.', 'Cremosa, con erba cipollina e pepe nero.')),
    ('soup-lentil', T('Red lentil soup', 'Zupa z czerwonej soczewicy', 'Rote-Linsen-Suppe', 'Sopa de lentejas rojas', 'Zuppa di lenticchie rosse'), 'soup', 'vegetarian', ('milk',), 1.2,
     T('With cumin and lemon, a spoon of yoghurt on top.', 'Z kminem rzymskim i cytryną, z łyżką jogurtu.', 'Mit Kreuzkümmel und Zitrone, dazu ein Löffel Joghurt.',
         'Con comino y limón, y una cucharada de yogur.', 'Con cumino e limone, e un cucchiaio di yogurt.')),
    ('main-roast-chicken', T('Roast chicken with lemon potatoes', 'Pieczony kurczak z cytrynowymi ziemniakami', 'Brathähnchen mit Zitronenkartoffeln', 'Pollo asado con patatas al limón',
        'Pollo arrosto con patate al limone'), 'main', 'meat', (), 4.1,
     T('Thighs from the oven, crisp potatoes, thyme.', 'Udka z pieca, chrupiące ziemniaki, tymianek.', 'Keulen aus dem Ofen, knusprige Kartoffeln, Thymian.',
         'Muslos al horno, patatas crujientes, tomillo.', 'Cosce al forno, patate croccanti, timo.')),
    ('main-beef-stew', T('Beef stew with carrots', 'Gulasz wołowy z marchewką', 'Rinderschmortopf mit Karotten', 'Estofado de ternera con zanahorias',
        'Spezzatino di manzo con carote'), 'main', 'meat', ('milk', 'celery'), 4.8,
     T('Cooked slowly until tender, with mashed potato.', 'Duszony powoli do miękkości, z purée ziemniaczanym.', 'Langsam geschmort, bis es zart ist, mit Kartoffelpüree.',
         'Cocinado a fuego lento hasta que queda tierno, con puré de patata.', 'Cotto lentamente finché è tenero, con purè di patate.')),
    ('main-salmon', T('Baked salmon with dill peas', 'Pieczony łosoś z groszkiem i koperkiem', 'Ofenlachs mit Dill-Erbsen', 'Salmón al horno con guisantes y eneldo',
        'Salmone al forno con piselli e aneto'), 'main', 'fish', ('fish', 'milk'), 5.6,
     T('A fillet with crisp edges, green peas and small potatoes.', 'Filet z chrupiącym brzegiem, zielony groszek i małe ziemniaki.',
         'Filet mit knusprigem Rand, grüne Erbsen und kleine Kartoffeln.', 'Un filete dorado, guisantes y patatas pequeñas.', 'Un filetto dorato, piselli e patatine novelle.')),
    ('main-meatballs', T('Meatballs in tomato sauce', 'Klopsiki w sosie pomidorowym', 'Hackbällchen in Tomatensoße', 'Albóndigas en salsa de tomate', 'Polpette al sugo'), 'main',
        'meat', ('gluten', 'egg', 'milk'), 3.6,
     T('With spaghetti and a little grated cheese.', 'Ze spaghetti i odrobiną tartego sera.', 'Mit Spaghetti und etwas geriebenem Käse.', 'Con espaguetis y un poco de queso rallado.',
         'Con spaghetti e un po’ di formaggio grattugiato.')),
    ('main-parmigiana', T('Baked aubergine with tomato', 'Bakłażan zapiekany z pomidorami', 'Auberginenauflauf mit Tomaten', 'Berenjena al horno con tomate',
        'Parmigiana di melanzane'), 'main', 'vegetarian', ('milk',), 3.4,
     T('Layers of aubergine, tomato sauce and melted cheese.', 'Warstwy bakłażana, sosu pomidorowego i roztopionego sera.', 'Schichten aus Aubergine, Tomatensoße und geschmolzenem Käse.',
         'Capas de berenjena, salsa de tomate y queso fundido.', 'Strati di melanzane, sugo di pomodoro e formaggio filante.')),
    ('main-risotto', T('Mushroom risotto', 'Risotto z grzybami', 'Pilzrisotto', 'Risotto de setas', 'Risotto ai funghi'), 'main', 'vegetarian', ('milk', 'celery'), 3.5,
     T('Browned mushrooms, parsley and thin cheese shavings.', 'Podsmażone grzyby, natka i cienkie wiórki sera.', 'Gebratene Pilze, Petersilie und feine Käsespäne.',
         'Setas doradas, perejil y virutas finas de queso.', 'Funghi rosolati, prezzemolo e scaglie di formaggio.')),
    ('main-curry', T('Chickpea and spinach curry', 'Curry z ciecierzycy i szpinaku', 'Kichererbsen-Spinat-Curry', 'Curry de garbanzos y espinacas', 'Curry di ceci e spinaci'), 'main',
        'vegan', (), 2.7,
     T('Coconut milk, mild spices and rice.', 'Mleczko kokosowe, łagodne przyprawy i ryż.', 'Kokosmilch, milde Gewürze und Reis.', 'Leche de coco, especias suaves y arroz.',
         'Latte di cocco, spezie delicate e riso.')),
    ('main-lentil-pie', T('Lentil pie with mashed potato', 'Zapiekanka z soczewicy z purée', 'Linsenauflauf mit Kartoffelhaube', 'Pastel de lentejas con puré de patata',
        'Pasticcio di lenticchie con purè'), 'main', 'vegetarian', ('gluten', 'milk', 'celery'), 2.8,
     T('Lentils and root vegetables under a golden crust.', 'Soczewica i warzywa korzeniowe pod złotą skorupką.', 'Linsen und Wurzelgemüse unter einer goldenen Kruste.',
         'Lentejas y verduras de raíz bajo una capa dorada.', 'Lenticchie e ortaggi sotto una crosta dorata.')),
    ('main-couscous', T('Couscous with grilled vegetables', 'Kuskus z grillowanymi warzywami', 'Couscous mit Grillgemüse', 'Cuscús con verduras a la parrilla',
        'Cuscus con verdure grigliate'), 'main', 'vegan', ('gluten',), 2.6,
     T('Courgette, red pepper and aubergine, with mint.', 'Cukinia, czerwona papryka i bakłażan, z miętą.', 'Zucchini, rote Paprika und Aubergine, mit Minze.',
         'Calabacín, pimiento rojo y berenjena, con menta.', 'Zucchine, peperoni rossi e melanzane, con menta.')),
    ('main-quinoa-chicken', T('Quinoa bowl with chicken', 'Miska z komosą i kurczakiem', 'Quinoa-Schale mit Hähnchen', 'Bol de quinoa con pollo', 'Ciotola di quinoa con pollo'), 'main',
        'meat', (), 4.4,
     T('Grilled chicken, cucumber, cherry tomatoes and avocado.', 'Grillowany kurczak, ogórek, pomidorki i awokado.', 'Gegrilltes Hähnchen, Gurke, Kirschtomaten und Avocado.',
         'Pollo a la plancha, pepino, tomates cherry y aguacate.', 'Pollo alla griglia, cetriolo, pomodorini e avocado.')),
    ('main-cod', T('Cod with fennel and orange', 'Dorsz z koprem włoskim i pomarańczą', 'Kabeljau mit Fenchel und Orange', 'Bacalao con hinojo y naranja',
        'Merluzzo con finocchio e arancia'), 'main', 'fish', ('fish',), 5.2,
     T('Fish with a crisp skin on soft fennel, fresh orange.', 'Ryba z chrupiącą skórką na miękkim koprze włoskim, świeża pomarańcza.', 'Fisch mit knuspriger Haut auf weichem Fenchel, frische Orange.',
         'Pescado con piel crujiente sobre hinojo tierno, naranja fresca.', 'Pesce con pelle croccante su finocchio morbido, arancia fresca.')),
    ('main-macaroni', T('Macaroni with cheese and broccoli', 'Makaron z serem i brokułami', 'Käsemakkaroni mit Brokkoli', 'Macarrones con queso y brócoli',
        'Maccheroni al formaggio e broccoli'), 'main', 'vegetarian', ('gluten', 'milk'), 2.5,
     T('Baked until golden, with small broccoli florets.', 'Zapiekany na złoto, z małymi różyczkami brokułów.', 'Goldbraun überbacken, mit kleinen Brokkoliröschen.',
         'Gratinados, con ramitos de brócoli.', 'Gratinati, con cimette di broccoli.')),
    ('sweet-crumble', T('Apple crumble', 'Jabłka pod kruszonką', 'Apfel-Crumble', 'Crumble de manzana', 'Crumble di mele'), 'sweet', 'vegetarian', ('gluten', 'milk'), 1.1,
     T('Warm apples under oats, with vanilla cream.', 'Ciepłe jabłka pod płatkami owsianymi, z kremem waniliowym.', 'Warme Äpfel unter Haferstreuseln, mit Vanillecreme.',
         'Manzanas templadas con avena y crema de vainilla.', 'Mele calde sotto l’avena, con crema alla vaniglia.')),
    ('sweet-lemon-cake', T('Lemon yoghurt cake', 'Ciasto cytrynowe z jogurtem', 'Zitronen-Joghurt-Kuchen', 'Bizcocho de limón y yogur', 'Torta al limone e yogurt'), 'sweet',
        'vegetarian', ('gluten', 'milk', 'egg'), 1.0,
     T('Moist, with a thin lemon glaze.', 'Wilgotne, z cienkim lukrem cytrynowym.', 'Saftig, mit dünner Zitronenglasur.', 'Jugoso, con un glaseado fino de limón.',
         'Soffice, con una glassa sottile al limone.')),
    ('sweet-chocolate', T('Chocolate pudding', 'Budyń czekoladowy', 'Schokoladenpudding', 'Pudin de chocolate', 'Budino al cioccolato'), 'sweet', 'vegetarian', ('milk',), 1.2,
     T('Dark chocolate and a few raspberries.', 'Gorzka czekolada i kilka malin.', 'Dunkle Schokolade und ein paar Himbeeren.', 'Chocolate negro y unas frambuesas.',
         'Cioccolato fondente e qualche lampone.')),
    ('sweet-berry-oats', T('Berry oat slice', 'Ciastko owsiane z owocami', 'Haferschnitte mit Beeren', 'Barrita de avena y frutos rojos', 'Quadrotto di avena e frutti di bosco'), 'sweet',
        'vegan', ('gluten',), 0.9,
     T('Oats, dark berries and a crumbly top.', 'Płatki owsiane, ciemne owoce i krucha góra.', 'Hafer, dunkle Beeren und eine mürbe Decke.', 'Avena, frutos rojos y una capa crujiente.',
         'Avena, frutti di bosco e una copertura friabile.')),
    ('sweet-pear', T('Baked pear with honey', 'Pieczona gruszka z miodem', 'Gebackene Birne mit Honig', 'Pera al horno con miel', 'Pera al forno con miele'), 'sweet', 'vegetarian', ('milk',), 1.1,
     T('Cinnamon and a spoon of thick yoghurt.', 'Cynamon i łyżka gęstego jogurtu.', 'Zimt und ein Löffel fester Joghurt.', 'Canela y una cucharada de yogur espeso.',
         'Cannella e un cucchiaio di yogurt denso.')),
]
D = {d[0]: i for i, d in enumerate(DISHES)}

# key, name, price of a day, colour word, description, soups, mains, sweets (in the order they come round)
_SOUP_A = ('soup-tomato', 'soup-chicken', 'soup-leek', 'soup-pumpkin', 'soup-lentil')
_SOUP_B = ('soup-pumpkin', 'soup-lentil', 'soup-tomato', 'soup-leek')
_SWEET_A = ('sweet-crumble', 'sweet-chocolate', 'sweet-lemon-cake', 'sweet-pear', 'sweet-berry-oats')
_SWEET_B = ('sweet-pear', 'sweet-berry-oats', 'sweet-crumble', 'sweet-chocolate', 'sweet-lemon-cake')
LINES = [
    ('classic', same('Classic'), 14.5, T('Home cooking: soup, a warm main course, something sweet.',
        'Jak w domu: zupa, ciepłe danie główne, coś słodkiego.', 'Hausmannskost: Suppe, ein warmes Hauptgericht, etwas Süßes.',
        'Cocina casera: sopa, un plato caliente y algo dulce.', 'Cucina di casa: zuppa, un piatto caldo, qualcosa di dolce.'),
     _SOUP_A, ('main-roast-chicken', 'main-beef-stew', 'main-salmon', 'main-meatballs', 'main-parmigiana'), _SWEET_A),
    ('green', same('Green'), 13.5, T('No meat and no fish.', 'Bez mięsa i bez ryb.', 'Ohne Fleisch und ohne Fisch.', 'Sin carne ni pescado.', 'Senza carne e senza pesce.'),
     _SOUP_B, ('main-curry', 'main-risotto', 'main-couscous', 'main-parmigiana', 'main-lentil-pie'), _SWEET_A),
    ('light', same('Light'), 15.0, T('More vegetables, more fish, smaller sweets.', 'Więcej warzyw, więcej ryb, mniejsze desery.', 'Mehr Gemüse, mehr Fisch, kleinere Desserts.',
        'Más verdura, más pescado, postres más pequeños.', 'Più verdure, più pesce, dolci più piccoli.'),
     _SOUP_B, ('main-cod', 'main-couscous', 'main-quinoa-chicken', 'main-curry', 'main-salmon'), _SWEET_B),
    ('kids', same('Kids'), 9.5, T('Small portions, mild spices. For families, nurseries and schools.', 'Małe porcje, łagodne przyprawy. Dla rodzin, przedszkoli i szkół.',
        'Kleine Portionen, mild gewürzt. Für Familien, Kitas und Schulen.', 'Raciones pequeñas y suaves. Para familias, guarderías y colegios.',
        'Porzioni piccole, sapori delicati. Per famiglie, asili e scuole.'),
     _SOUP_A, ('main-meatballs', 'main-macaroni', 'main-roast-chicken', 'main-risotto', 'main-lentil-pie'), _SWEET_A),
]
L = {x[0]: i for i, x in enumerate(LINES)}

# ------------------------------------------------------------------------ the people --

TEAM = [('ida', same('Ida Marlow'), 'manager'), ('rafe', same('Rafe Linden'), 'office'), ('sol', same('Sol Verran'), 'kitchen'), ('bea', same('Bea Tolland'), 'kitchen'),
        ('juno', same('Juno Pike'), 'driver'), ('otis', same('Otis Farrow'), 'driver'), ('lena', same('Lena Brook'), 'driver')]
ROUNDS = (('north', 4), ('river', 5), ('hill', 6))
STREETS = T(('Orchard Lane', 'Mill Road', 'Harbour Street', 'Chestnut Avenue', 'Weaver Street', 'Station Road', 'Lark Close', 'Garden Row', 'Bridge Street', 'Quarry Hill', 'Maple Court',
    'Old Market'),
            ('ul. Sadowa', 'ul. Młyńska', 'ul. Portowa', 'ul. Kasztanowa', 'ul. Tkacka', 'ul. Kolejowa', 'ul. Skowronków', 'ul. Ogrodowa', 'ul. Mostowa', 'ul. Kamienna', 'ul. Klonowa',
                'ul. Stary Targ'),
            ('Obstgartenweg', 'Mühlenstraße', 'Hafenstraße', 'Kastanienallee', 'Weberstraße', 'Bahnhofstraße', 'Lerchenweg', 'Gartenstraße', 'Brückenstraße', 'Steinbruchweg', 'Ahornweg',
                'Am Alten Markt'),
            ('Calle del Huerto', 'Calle del Molino', 'Calle del Puerto', 'Calle de los Castaños', 'Calle de los Tejedores', 'Calle de la Estación', 'Calle de la Alondra',
                'Calle del Jardín', 'Calle del Puente', 'Calle de la Cantera', 'Calle del Arce', 'Calle del Mercado Viejo'),
            ('Via del Frutteto', 'Via del Mulino', 'Via del Porto', 'Via dei Castagni', 'Via dei Tessitori', 'Via della Stazione', 'Via delle Allodole', 'Via del Giardino',
                'Via del Ponte', 'Via della Cava', 'Via degli Aceri', 'Via del Mercato Vecchio'))
NOTES = [T('Ring twice, please.', 'Proszę dzwonić dwa razy.', 'Bitte zweimal klingeln.', 'Llamar dos veces, por favor.', 'Suonare due volte, per favore.'),
         T('Leave the bag with the neighbour on the left.', 'Torbę zostawić u sąsiada po lewej.', 'Tasche beim Nachbarn links abgeben.', 'Dejar la bolsa al vecino de la izquierda.',
             'Lasciare la borsa al vicino a sinistra.'),
         T('Side entrance, second floor.', 'Wejście z boku, drugie piętro.', 'Seiteneingang, zweiter Stock.', 'Entrada lateral, segundo piso.', 'Ingresso laterale, secondo piano.'),
         T('Before eight o’clock.', 'Przed ósmą.', 'Vor acht Uhr.', 'Antes de las ocho.', 'Prima delle otto.'),
         T('There is a friendly dog.', 'Jest przyjazny pies.', 'Es gibt einen freundlichen Hund.', 'Hay un perro simpático.', 'C’è un cane tranquillo.')]
# name, kind, line, portions, days, round
FIRMS = [
    (T('Halden & Rowe Architects', 'Halden & Rowe Architekci', 'Halden & Rowe Architekten', 'Halden & Rowe Arquitectos', 'Halden & Rowe Architetti'), 'office', 'classic', 14, 0),
    (T('Tidewell Studio', 'Studio Tidewell', 'Tidewell Studio', 'Estudio Tidewell', 'Studio Tidewell'), 'office', 'light', 8, 1),
    (T('Fernlea Nursery', 'Przedszkole Fernlea', 'Kita Fernlea', 'Guardería Fernlea', 'Asilo Fernlea'), 'school', 'kids', 26, 2),
    (T('Moss Bank School', 'Szkoła Moss Bank', 'Schule Moss Bank', 'Colegio Moss Bank', 'Scuola Moss Bank'), 'school', 'kids', 34, 0),
    (T('Corvane Print Shop', 'Drukarnia Corvane', 'Druckerei Corvane', 'Imprenta Corvane', 'Tipografia Corvane'), 'office', 'classic', 6, 1),
    (T('Penrow Bicycle Works', 'Warsztat rowerowy Penrow', 'Fahrradwerkstatt Penrow', 'Taller de bicicletas Penrow', 'Officina bici Penrow'), 'office', 'green', 5, 2),
    (T('Ashwick Community Hall', 'Dom Kultury Ashwick', 'Gemeindehaus Ashwick', 'Centro cívico Ashwick', 'Centro civico Ashwick'), 'office', 'classic', 10, 2),
    (T('Lindle Theatre', 'Teatr Lindle', 'Theater Lindle', 'Teatro Lindle', 'Teatro Lindle'), 'office', 'green', 7, 1),
]
PRIVATE = 82
LEAVE_OUT = ('fish', 'mushrooms', 'cheese', 'onions', 'spicy')
SKIPS = [T('Away for the day', 'Dzień poza domem', 'Einen Tag unterwegs', 'Fuera todo el día', 'Fuori per la giornata'), T('Visiting family', 'Wizyta u rodziny', 'Besuch bei der Familie',
    'Visita a la familia', 'Visita alla famiglia'),
         T('Eating out', 'Jedzenie na mieście', 'Essen gehen', 'Comida fuera de casa', 'Cena fuori'), T('On a trip', 'Wyjazd', 'Auf Reisen', 'De viaje', 'In viaggio')]
CLOSED = T('Closed for one day', 'Zamknięte przez jeden dzień', 'Einen Tag geschlossen', 'Cerrado un día', 'Chiuso per un giorno')

# offset of the day, name, customer (index), guests, price a guest, status, hour, place, dishes
EVENTS = [
    (-37, T('Gallery opening', 'Wernisaż', 'Ausstellungseröffnung', 'Inauguración de una exposición', 'Inaugurazione di una mostra'), 1, 60, 19, 'done', 18, ('sweet-lemon-cake',
        'main-couscous', 'soup-pumpkin')),
    (-23, T('Retirement party', 'Pożegnanie na emeryturę', 'Feier zum Ruhestand', 'Fiesta de jubilación', 'Festa di pensionamento'), 30, 35, 27, 'done', 17, ('main-roast-chicken',
        'main-parmigiana', 'sweet-chocolate')),
    (-9, T('School concert buffet', 'Bufet po koncercie szkolnym', 'Büfett zum Schulkonzert', 'Bufé del concierto escolar',
        'Buffet del concerto scolastico'), 3, 90, 12, 'done', 16, ('main-macaroni', 'main-meatballs', 'sweet-berry-oats')),
    (1, T('Team lunch', 'Lunch zespołu', 'Team-Mittagessen', 'Comida de equipo', 'Pranzo aziendale'), 0, 45, 24, 'confirmed', 13, None),
    (6, T('Birthday dinner', 'Kolacja urodzinowa', 'Geburtstagsessen', 'Cena de cumpleaños', 'Cena di compleanno'), 41, 24, 34, 'confirmed', 19, ('soup-tomato', 'main-salmon',
        'main-risotto', 'sweet-chocolate')),
    (12, T('Theatre premiere', 'Premiera w teatrze', 'Theaterpremiere', 'Estreno teatral', 'Prima a teatro'), 7, 80, 21, 'confirmed', 21, ('main-couscous', 'main-quinoa-chicken', 'sweet-lemon-cake')),
    (19, T('Family reunion', 'Zjazd rodzinny', 'Familientreffen', 'Reunión familiar', 'Riunione di famiglia'), 55, 38, 29, 'offer', 14, ('soup-chicken', 'main-beef-stew',
        'main-lentil-pie', 'sweet-crumble')),
    (27, T('Neighbourhood supper', 'Kolacja sąsiedzka', 'Nachbarschaftsessen', 'Cena de vecinos', 'Cena di quartiere'), 6, 70, 18, 'offer', 18, ('main-curry', 'main-meatballs', 'sweet-pear')),
    (41, T('Wedding dinner', 'Przyjęcie weselne', 'Hochzeitsessen', 'Banquete de boda', 'Pranzo di nozze'), 62, 110, 46, 'enquiry', 17, ('soup-pumpkin', 'main-salmon', 'main-beef-stew',
        'main-risotto', 'sweet-lemon-cake')),
    (54, T('Workshop lunch', 'Lunch na warsztatach', 'Workshop-Mittagessen', 'Comida del taller', 'Pranzo del workshop'), 4, 55, 15, 'enquiry', 12, ('main-macaroni', 'main-couscous',
        'sweet-berry-oats')),
]

# ------------------------------------------------------------------------- the days --


def off(n, hour=None):
    return f'@today{n:+d}' + (f'T{hour:02d}:00' if hour is not None else '')


def cooks(order, n, today):
    """Is day `n` (from today) a delivery day of this order, skipped or not?"""
    a, b, days = order
    return a <= n <= b and (days == 'every' or (today + dt.timedelta(days=n)).weekday() < 5)


def menu_of(line, date):
    """(soup, main, sweet) of a line on a date, as dish keys."""
    k = (date - MONDAY).days
    return tuple(pool[k % len(pool)] for pool in LINES[line][4:7])


@functools.lru_cache(maxsize=4)
def _orders(today):
    """[(customer, line, portions, start, end, days, leave out)], the older ones first."""
    rnd = random.Random(2607)
    weekday = today.weekday()

    def friday(n):                                  # a Monday-to-Friday order ends on a Friday
        return n + (4 - weekday - n) % 7

    def monday(n):
        return n - (weekday + n) % 7
    out = []
    for i, (_n, kind, line, portions, _r) in enumerate(FIRMS):
        soon = i in (4, 7)
        start = monday(-24 - i)
        out.append((i, L[line], portions, start - 28, start - 3, 'weekdays', None))
        out.append((i, L[line], portions, start, friday(0 if soon else 9 + 3 * i), 'weekdays', None))
    lines = [L['classic']] * 9 + [L['green']] * 6 + [L['light']] * 7
    for p in range(PRIVATE):
        c, line = len(FIRMS) + p, rnd.choice(lines)
        portions = 2 if rnd.random() < .3 else 1
        leave = rnd.choice([x for x in LEAVE_OUT if line != L['green'] or x != 'fish']) if rnd.random() < .22 else None
        if p < 12:                                  # ends within a week: day 0 to 7
            start, end = -20 + p % 5, (0, 1, 1, 2, 3, 3, 4, 5, 5, 6, 7, 7)[p]
        elif p < 18:                                # starts soon
            start = p - 10
            end = start + 27
        elif p < 26:                                # over
            start, end = -40 + p % 6, -12 + p % 9
        else:
            start = -rnd.randint(2, 24)
            end = start + rnd.choice((34, 41, 55)) if start < -19 else start + rnd.choice((27, 34, 41, 55))
        if 12 <= p < 18:
            out.append((c, line, portions, start - 40, start - 13, 'every', leave))
        elif start > -45 and p >= 26 or p < 12:
            out.append((c, line, portions, start - 30, start - 1 - p % 3, 'every', leave))
        out.append((c, line, portions, start, end, 'every', leave))
        if p == 30:                                 # the family with three orders
            out.append((c, L['green'], 1, start + 1, end, 'every', None))
            out.append((c, L['kids'], 2, start + 1, end, 'every', 'mushrooms'))
    return sorted(out, key=lambda o: (o[3], o[0], o[1]))


def _skips(orders, today):
    """{(order, day): reason}: always a delivery day of the order."""
    rnd, out = random.Random(26), {}
    running = [i for i, o in enumerate(orders) if o[3] <= -2 and o[4] >= 2]
    private = [i for i in running if o_private(orders[i])]
    rnd.shuffle(private)
    for i, n in zip(private, (0, 1, 1, 1, 2, 2, 3, 4, 5, 6, 7, 8, -1, -2, -3, -3, -4, -5, -6, -8, -9, -10)):
        a, b = orders[i][3], orders[i][4]
        n = min(max(n, a), b)
        out[(i, n)] = SKIPS[(i + n) % 4]
        if n in (4, 6) and n + 1 <= b:
            out[(i, n + 1)] = out[(i, n)]
    firm = next(i for i in running if orders[i][0] == 1)
    day = next(n for n in range(2, 9) if cooks(orders[firm][3:6], n, today))
    out[(firm, day)] = CLOSED
    return out


def o_private(order):
    return order[0] >= len(FIRMS)


def rows(today):
    rnd = random.Random(72607)
    orders = _orders(today)
    skipped = _skips(orders, today)
    pause = {}
    for (i, n) in skipped:
        pause.setdefault(i, set()).add(n)

    def eaten(i, until):
        o = orders[i]
        return sum(cooks(o[3:6], n, today) and n not in pause.get(i, ()) for n in range(o[3], min(o[4], until) + 1))

    # customers: the stops of a round are numbered in the order the van drives
    n_customers, firsts = len(FIRMS) + PRIVATE, {}
    for o in orders:
        firsts[o[0]] = min(firsts.get(o[0], 0), o[3])
    stops, customers = Counter(), []
    no_address = next(o[0] for o in orders if o_private(o) and o[3] < 0 and o[4] > 20 and o[0] > 45)
    for c in range(n_customers):
        firm = FIRMS[c] if c < len(FIRMS) else None
        r = firm[4] if firm else rnd.randrange(3)
        stops[r] += 1
        k, number = rnd.randrange(12), rnd.randint(1, 88)
        row = {'name': firm[0] if firm else person(NAMES_FROM + c), 'kind': firm[1] if firm else 'private', 'phone': phone(NAMES_FROM + c),
               'email': f'customer{c + 1}@mail.example', 'round': ROUNDS[r][0], 'stop': (r + 1) * 100 + stops[r], 'driver': [ROUNDS[r][1]]}
        if c != no_address:
            row['address'] = {x: f'{number} {STREETS[x][k]}' if x == 'en' else f'{STREETS[x][k]} {number}' for x in STREETS}
        if firm or rnd.random() < .3:
            row['note'] = NOTES[2] if firm else rnd.choice(NOTES)
        customers.append(row)

    out_orders, running_today = [], set()
    for i, (c, line, portions, a, b, days, leave) in enumerate(orders):
        row = {'name': same(f'{LINES[line][1]["en"]} {1001 + i}'), 'customer': [c], 'line': [line], 'portions': portions, 'start': off(a), 'end': off(b), 'days': days, 'price': LINES[line][2]}
        if leave:
            row['leave_out'] = leave
        if cooks((a, b, days), 0, today) and 0 not in pause.get(i, ()):
            running_today.add(c)
        out_orders.append(row)
    for n, c in enumerate(sorted(running_today, key=lambda c: customers[c]['stop'])):
        if customers[c]['stop'] % 100 <= 14:        # the vans are on the road
            customers[c]['delivered'] = off(0)

    # payments: the whole order when it starts, some in two parts; two customers owe
    ways, payments = ('transfer', 'transfer', 'card', 'cash'), []
    running = [i for i, o in enumerate(orders) if o[3] <= -14 and o[4] >= 8]
    owing = {next(i for i in running if orders[i][0] == 5), next(i for i in running if o_private(orders[i]) and orders[i][0] not in (30, 41, 55, 62))}

    def pay(c, day, amount, way=None):
        payments.append({'name': customers[c]['name'], 'customer': [c], 'day': day, 'amount': round(amount, 2), 'way': way or rnd.choice(ways)})
    for i, (c, line, portions, a, b, days, _l) in enumerate(orders):
        rate = portions * LINES[line][2]
        whole, so_far = rate * eaten(i, b), rate * eaten(i, 0)
        first = min(0, a - rnd.randint(0, 3))
        if i in owing:
            pay(c, first, round(so_far * .4 / 10) * 10)
        elif a > 0 and i % 2:
            continue                                # has not started and has not paid yet
        elif i % 7 == 3 and so_far <= whole / 2:
            pay(c, first, whole / 2)                # the second half is still to come
        elif i % 7 == 3 and b > 0:
            pay(c, first, whole / 2)
            pay(c, max(first, -rnd.randint(1, 6)), whole / 2)
        else:
            pay(c, first, whole, 'transfer' if c < len(FIRMS) else None)
    for n, _name, c, guests, price, status, *_ in EVENTS:
        if status == 'done':
            pay(c, n + 5 if n < -5 else n, guests * price, 'transfer')
    pay(len(FIRMS) + 50, -4, 300, 'cash')           # on account
    payments.sort(key=lambda p: -p['day'])

    menu = []
    first = -today.weekday() - 7
    for n in range(first, first + 21):
        for line in range(len(LINES)):
            for course, key in zip(('soup', 'main', 'sweet'), menu_of(line, today + dt.timedelta(days=n))):
                menu.append({'name': DISHES[D[key]][1], 'day': off(n), 'line': [line], 'course': course, 'dish': [D[key]], 'photo': f'{key}.jpg'})

    events = []
    for n, name, c, guests, price, status, hour, dishes in EVENTS:
        if dishes is None:                          # tomorrow's party eats what the kitchen cooks anyway
            t = today + dt.timedelta(days=1)
            dishes = tuple(dict.fromkeys(menu_of(L['classic'], t) + menu_of(L['green'], t)[1:2]))
        row = {'name': name, 'customer': [c], 'at': off(n, hour), 'guests': guests, 'price': price, 'status': status, 'dishes': [D[k] for k in dishes]}
        if 'address' in customers[c]:
            row['place'] = customers[c]['address']
        events.append(row)

    diary = []
    parties = {n: g for n, _x, _c, g, _p, s, *_ in EVENTS if s == 'done'}
    for n in range(-35, 0):
        needed = parties.get(n, 0) + sum(o[2] for i, o in enumerate(orders) if cooks(o[3:6], n, today) and n not in pause.get(i, ()))
        spare = rnd.randint(2, 9)
        diary.append({'name': same((today + dt.timedelta(days=n)).strftime('%d.%m.')), 'day': off(n), 'cooked': needed + spare, 'left': rnd.randint(max(0, spare - 3), spare)})
    return {
        'team': [{'name': name, 'role': role, 'phone': phone(980 + n), 'email': f'{key}@quillmere.example' if n else '@me.email'} for n, (key, name, role) in enumerate(TEAM)],
        'lines': [{'name': x[1], 'price': x[2], 'description': x[3]} for x in LINES],
        'dishes': [{'name': d[1], 'course': d[2], 'kind': d[3], 'contains': list(d[4]), 'cost': d[5], 'description': d[6], 'photo': f'{d[0]}.jpg'} for d in DISHES],
        'menu': menu, 'customers': customers, 'orders': out_orders,
        'skips': [{'name': why, 'order': [i], 'day': off(n)} for (i, n), why in sorted(skipped.items(), key=lambda x: (x[0][1], x[0][0]))],
        'payments': [{**p, 'day': off(p['day'])} for p in payments], 'events': events, 'diary': diary,
        **kitchen_recipes.rows([d[:2] for d in DISHES])}
