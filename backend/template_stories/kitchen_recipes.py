# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories/kitchen_recipes.py -- T2747: what the dishes of Quillmere Kitchen are
# made of, who sells it and what is on the shelf. The shopping list is computed in the database
# from these rows and the planned portions (app_templates/kitchen.json).
#
# An amount is for ONE portion: g for what is bought by the kilo, ml for what is bought by the
# litre, pieces for the rest. The stock is what somebody counted; it does not follow the days.
#
# Rules, checked by scripts/test_story_kitchen.py: every dish has a recipe; a dish contains what
# its ingredients contain and nothing else; no meat or fish in a green dish. PURE.

from .clinic import T, phone

# key, name, days and hours, contact number
SUPPLIERS = [
    ('green', T('Thornby Greengrocers', 'Warzywa Thornby', 'Gemüsehandel Thornby', 'Frutería Thornby', 'Ortofrutta Thornby'),
     T('Every day, order by 4 pm', 'Codziennie, zamówienie do 16:00', 'Täglich, Bestellung bis 16 Uhr', 'Todos los días, pedido antes de las 16 h', 'Tutti i giorni, ordine entro le 16')),
    ('meat', T('Coldbrook Butchers', 'Rzeźnik Coldbrook', 'Metzgerei Coldbrook', 'Carnicería Coldbrook', 'Macelleria Coldbrook'),
     T('Monday to Saturday, order by noon', 'Od poniedziałku do soboty, zamówienie do 12:00', 'Montag bis Samstag, Bestellung bis 12 Uhr', 'De lunes a sábado, pedido antes de las 12 h',
       'Da lunedì a sabato, ordine entro le 12')),
    ('fish', T('Saltmarsh Fish', 'Ryby Saltmarsh', 'Fischhandel Saltmarsh', 'Pescadería Saltmarsh', 'Pescheria Saltmarsh'),
     T('Every morning, order the day before', 'Każdego ranka, zamówienie dzień wcześniej', 'Jeden Morgen, Bestellung am Vortag', 'Cada mañana, pedido el día anterior',
       'Ogni mattina, ordine il giorno prima')),
    ('dairy', T('Hollin Dairy', 'Mleczarnia Hollin', 'Molkerei Hollin', 'Lácteos Hollin', 'Latteria Hollin'),
     T('Every day, order by 2 pm', 'Codziennie, zamówienie do 14:00', 'Täglich, Bestellung bis 14 Uhr', 'Todos los días, pedido antes de las 14 h', 'Tutti i giorni, ordine entro le 14')),
    ('dry', T('Marrow & Finch Wholesale', 'Hurtownia Marrow & Finch', 'Großhandel Marrow & Finch', 'Mayorista Marrow & Finch', 'Ingrosso Marrow & Finch'),
     T('Twice a week, order two days before', 'Dwa razy w tygodniu, zamówienie dwa dni wcześniej', 'Zweimal pro Woche, Bestellung zwei Tage vorher',
       'Dos veces por semana, pedido dos días antes', 'Due volte a settimana, ordine due giorni prima')),
]

# key, name, unit, supplier, in stock, contains, comes from (meat, fish, animal or '')
INGREDIENTS = [
    ('potatoes', T('Potatoes', 'Ziemniaki', 'Kartoffeln', 'Patatas', 'Patate'), 'kg', 'green', 35, (), ''),
    ('carrots', T('Carrots', 'Marchew', 'Karotten', 'Zanahorias', 'Carote'), 'kg', 'green', 12, (), ''),
    ('onions', T('Onions', 'Cebula', 'Zwiebeln', 'Cebollas', 'Cipolle'), 'kg', 'green', 18, (), ''),
    ('celeriac', T('Celeriac', 'Seler korzeniowy', 'Knollensellerie', 'Apionabo', 'Sedano rapa'), 'kg', 'green', 5, ('celery',), ''),
    ('tomatoes', T('Tomatoes', 'Pomidory', 'Tomaten', 'Tomates', 'Pomodori'), 'kg', 'green', 6, (), ''),
    ('cherry-tomatoes', T('Cherry tomatoes', 'Pomidorki koktajlowe', 'Kirschtomaten', 'Tomates cherry', 'Pomodorini'), 'kg', 'green', 2, (), ''),
    ('pumpkin', T('Pumpkin', 'Dynia', 'Kürbis', 'Calabaza', 'Zucca'), 'kg', 'green', 14, (), ''),
    ('leeks', T('Leeks', 'Por', 'Lauch', 'Puerros', 'Porri'), 'kg', 'green', 4, (), ''),
    ('aubergines', T('Aubergines', 'Bakłażany', 'Auberginen', 'Berenjenas', 'Melanzane'), 'kg', 'green', 5, (), ''),
    ('courgettes', T('Courgettes', 'Cukinie', 'Zucchini', 'Calabacines', 'Zucchine'), 'kg', 'green', 3, (), ''),
    ('peppers', T('Red peppers', 'Czerwona papryka', 'Rote Paprika', 'Pimientos rojos', 'Peperoni rossi'), 'kg', 'green', 4, (), ''),
    ('broccoli', T('Broccoli', 'Brokuły', 'Brokkoli', 'Brócoli', 'Broccoli'), 'kg', 'green', 2, (), ''),
    ('spinach', T('Spinach', 'Szpinak', 'Spinat', 'Espinacas', 'Spinaci'), 'kg', 'green', 2, (), ''),
    ('fennel', T('Fennel', 'Koper włoski', 'Fenchel', 'Hinojo', 'Finocchi'), 'kg', 'green', 3, (), ''),
    ('mushrooms', T('Mushrooms', 'Pieczarki', 'Champignons', 'Champiñones', 'Funghi champignon'), 'kg', 'green', 3, (), ''),
    ('herbs', T('Fresh herbs', 'Świeże zioła', 'Frische Kräuter', 'Hierbas frescas', 'Erbe fresche'), 'kg', 'green', 3, (), ''),
    ('ginger', T('Ginger', 'Imbir', 'Ingwer', 'Jengibre', 'Zenzero'), 'kg', 'green', 1.5, (), ''),
    ('cucumbers', T('Cucumbers', 'Ogórki', 'Gurken', 'Pepinos', 'Cetrioli'), 'pcs', 'green', 6, (), ''),
    ('avocados', T('Avocados', 'Awokado', 'Avocados', 'Aguacates', 'Avocado'), 'pcs', 'green', 8, (), ''),
    ('lemons', T('Lemons', 'Cytryny', 'Zitronen', 'Limones', 'Limoni'), 'pcs', 'green', 60, (), ''),
    ('oranges', T('Oranges', 'Pomarańcze', 'Orangen', 'Naranjas', 'Arance'), 'pcs', 'green', 10, (), ''),
    ('apples', T('Apples', 'Jabłka', 'Äpfel', 'Manzanas', 'Mele'), 'kg', 'green', 15, (), ''),
    ('pears', T('Pears', 'Gruszki', 'Birnen', 'Peras', 'Pere'), 'pcs', 'green', 40, (), ''),
    ('chicken', T('Chicken thighs', 'Udka z kurczaka', 'Hähnchenkeulen', 'Muslos de pollo', 'Cosce di pollo'), 'kg', 'meat', 4, (), 'meat'),
    ('chicken-breast', T('Chicken breast', 'Pierś z kurczaka', 'Hähnchenbrust', 'Pechuga de pollo', 'Petto di pollo'), 'kg', 'meat', 2, (), 'meat'),
    ('beef', T('Stewing beef', 'Wołowina na gulasz', 'Rindergulasch', 'Ternera para guisar', 'Manzo da spezzatino'), 'kg', 'meat', 3, (), 'meat'),
    ('minced-beef', T('Minced beef', 'Mielona wołowina', 'Rinderhackfleisch', 'Carne picada de ternera', 'Macinato di manzo'), 'kg', 'meat', 3, (), 'meat'),
    ('salmon', T('Salmon fillet', 'Filet z łososia', 'Lachsfilet', 'Filete de salmón', 'Filetto di salmone'), 'kg', 'fish', 0, ('fish',), 'fish'),
    ('cod', T('Cod fillet', 'Filet z dorsza', 'Kabeljaufilet', 'Filete de bacalao', 'Filetto di merluzzo'), 'kg', 'fish', 0, ('fish',), 'fish'),
    ('milk', T('Milk', 'Mleko', 'Milch', 'Leche', 'Latte'), 'l', 'dairy', 20, ('milk',), 'animal'),
    ('cream', T('Cream', 'Śmietana', 'Sahne', 'Nata', 'Panna'), 'l', 'dairy', 5, ('milk',), 'animal'),
    ('butter', T('Butter', 'Masło', 'Butter', 'Mantequilla', 'Burro'), 'kg', 'dairy', 6, ('milk',), 'animal'),
    ('yoghurt', T('Yoghurt', 'Jogurt', 'Joghurt', 'Yogur', 'Yogurt'), 'kg', 'dairy', 6, ('milk',), 'animal'),
    ('hard-cheese', T('Hard cheese', 'Twardy ser', 'Hartkäse', 'Queso curado', 'Formaggio stagionato'), 'kg', 'dairy', 5, ('milk',), 'animal'),
    ('mozzarella', T('Mozzarella', 'Mozzarella', 'Mozzarella', 'Mozzarella', 'Mozzarella'), 'kg', 'dairy', 2, ('milk',), 'animal'),
    ('eggs', T('Eggs', 'Jajka', 'Eier', 'Huevos', 'Uova'), 'pcs', 'dairy', 90, ('egg',), 'animal'),
    ('couscous', T('Couscous', 'Kuskus', 'Couscous', 'Cuscús', 'Cuscus'), 'kg', 'dry', 4, ('gluten',), ''),
    ('rice', T('Rice', 'Ryż', 'Reis', 'Arroz', 'Riso'), 'kg', 'dry', 25, (), ''),
    ('quinoa', T('Quinoa', 'Komosa ryżowa', 'Quinoa', 'Quinoa', 'Quinoa'), 'kg', 'dry', 5, (), ''),
    ('noodles', T('Egg noodles', 'Makaron jajeczny', 'Eiernudeln', 'Fideos al huevo', 'Pastina all’uovo'), 'kg', 'dry', 8, ('gluten', 'egg'), ''),
    ('spaghetti', T('Spaghetti', 'Spaghetti', 'Spaghetti', 'Espaguetis', 'Spaghetti'), 'kg', 'dry', 18, ('gluten',), ''),
    ('macaroni', T('Macaroni', 'Makaron rurki', 'Makkaroni', 'Macarrones', 'Maccheroni'), 'kg', 'dry', 10, ('gluten',), ''),
    ('red-lentils', T('Red lentils', 'Czerwona soczewica', 'Rote Linsen', 'Lentejas rojas', 'Lenticchie rosse'), 'kg', 'dry', 12, (), ''),
    ('brown-lentils', T('Brown lentils', 'Brązowa soczewica', 'Braune Linsen', 'Lentejas pardinas', 'Lenticchie marroni'), 'kg', 'dry', 9, (), ''),
    ('chickpeas', T('Chickpeas', 'Ciecierzyca', 'Kichererbsen', 'Garbanzos', 'Ceci'), 'kg', 'dry', 10, (), ''),
    ('coconut-milk', T('Coconut milk', 'Mleczko kokosowe', 'Kokosmilch', 'Leche de coco', 'Latte di cocco'), 'l', 'dry', 9, (), ''),
    ('tinned-tomatoes', T('Tinned tomatoes', 'Pomidory z puszki', 'Dosentomaten', 'Tomate en conserva', 'Pomodori pelati'), 'kg', 'dry', 30, (), ''),
    ('peas', T('Frozen peas', 'Mrożony groszek', 'Tiefkühlerbsen', 'Guisantes congelados', 'Piselli surgelati'), 'kg', 'dry', 12, (), ''),
    ('bread', T('Sourdough bread', 'Chleb na zakwasie', 'Sauerteigbrot', 'Pan de masa madre', 'Pane a lievito madre'), 'kg', 'dry', 2, ('gluten',), ''),
    ('flour', T('Flour', 'Mąka', 'Mehl', 'Harina', 'Farina'), 'kg', 'dry', 20, ('gluten',), ''),
    ('oats', T('Rolled oats', 'Płatki owsiane', 'Haferflocken', 'Copos de avena', 'Fiocchi d’avena'), 'kg', 'dry', 16, ('gluten',), ''),
    ('sugar', T('Sugar', 'Cukier', 'Zucker', 'Azúcar', 'Zucchero'), 'kg', 'dry', 20, (), ''),
    ('honey', T('Honey', 'Miód', 'Honig', 'Miel', 'Miele'), 'kg', 'dry', 4, (), 'animal'),
    ('chocolate', T('Dark chocolate', 'Gorzka czekolada', 'Dunkle Schokolade', 'Chocolate negro', 'Cioccolato fondente'), 'kg', 'dry', 7, (), ''),
    ('berries', T('Frozen berries', 'Mrożone owoce leśne', 'Tiefkühlbeeren', 'Frutos rojos congelados', 'Frutti di bosco surgelati'), 'kg', 'dry', 10, (), ''),
    ('oil', T('Olive oil', 'Oliwa z oliwek', 'Olivenöl', 'Aceite de oliva', 'Olio d’oliva'), 'l', 'dry', 12, (), ''),
    ('seeds', T('Pumpkin seeds', 'Pestki dyni', 'Kürbiskerne', 'Pipas de calabaza', 'Semi di zucca'), 'kg', 'dry', 3, (), ''),
]
I = {x[0]: i for i, x in enumerate(INGREDIENTS)}

# dish: {ingredient: g, ml or pieces for one portion}
RECIPES = {
    'soup-tomato': {'tomatoes': 250, 'onions': 30, 'bread': 50, 'cream': 20, 'herbs': 5, 'oil': 5},
    'soup-pumpkin': {'pumpkin': 250, 'onions': 30, 'ginger': 5, 'seeds': 8, 'oil': 5},
    'soup-chicken': {'chicken': 80, 'noodles': 30, 'carrots': 50, 'celeriac': 30, 'herbs': 5},
    'soup-leek': {'leeks': 120, 'potatoes': 150, 'cream': 30, 'herbs': 5},
    'soup-lentil': {'red-lentils': 60, 'carrots': 40, 'onions': 30, 'yoghurt': 20, 'lemons': .2},
    'main-roast-chicken': {'chicken': 220, 'potatoes': 250, 'lemons': .3, 'herbs': 5, 'oil': 10},
    'main-beef-stew': {'beef': 180, 'potatoes': 220, 'carrots': 100, 'celeriac': 30, 'milk': 30, 'butter': 10},
    'main-salmon': {'salmon': 160, 'potatoes': 180, 'peas': 100, 'butter': 10, 'herbs': 5},
    'main-meatballs': {'minced-beef': 130, 'spaghetti': 90, 'tinned-tomatoes': 120, 'eggs': .3, 'bread': 10, 'hard-cheese': 10},
    'main-parmigiana': {'aubergines': 250, 'tinned-tomatoes': 150, 'mozzarella': 70, 'hard-cheese': 15, 'herbs': 5},
    'main-risotto': {'rice': 80, 'mushrooms': 120, 'celeriac': 15, 'hard-cheese': 20, 'butter': 10, 'herbs': 5},
    'main-curry': {'chickpeas': 80, 'spinach': 80, 'coconut-milk': 100, 'rice': 70, 'onions': 40, 'ginger': 5},
    'main-lentil-pie': {'brown-lentils': 70, 'potatoes': 200, 'carrots': 50, 'celeriac': 40, 'butter': 10, 'flour': 10},
    'main-couscous': {'couscous': 60, 'courgettes': 100, 'peppers': 80, 'aubergines': 80, 'herbs': 5, 'oil': 10},
    'main-quinoa-chicken': {'quinoa': 60, 'chicken-breast': 120, 'cherry-tomatoes': 80, 'cucumbers': .3, 'avocados': .5},
    'main-cod': {'cod': 160, 'fennel': 150, 'potatoes': 150, 'oranges': .5, 'oil': 10},
    'main-macaroni': {'macaroni': 90, 'broccoli': 100, 'milk': 100, 'hard-cheese': 40, 'flour': 8},
    'sweet-crumble': {'apples': 150, 'oats': 30, 'cream': 30, 'butter': 15, 'sugar': 15},
    'sweet-lemon-cake': {'flour': 40, 'yoghurt': 40, 'sugar': 30, 'eggs': .5, 'lemons': .3},
    'sweet-chocolate': {'milk': 120, 'chocolate': 30, 'berries': 20, 'sugar': 10},
    'sweet-berry-oats': {'oats': 50, 'berries': 60, 'sugar': 15, 'oil': 10},
    'sweet-pear': {'pears': 1, 'yoghurt': 40, 'honey': 10},
}


def rows(dishes):
    """The three tables. `dishes` = [(key, name)] in the order of the table "dishes"."""
    where = {s[0]: i for i, s in enumerate(SUPPLIERS)}
    return {
        'suppliers': [{'name': name, 'phone': phone(990 + i), 'email': f'{key}@supplier.example', 'orders': when} for i, (key, name, when) in enumerate(SUPPLIERS)],
        'ingredients': [{'name': x[1], 'unit': x[2], 'supplier': [where[x[3]]], 'stock': x[4]} for x in INGREDIENTS],
        'recipes': [{'name': name, 'dish': [n], 'ingredient': [I[key]], 'amount': amount}
                    for n, (dish, name) in enumerate(dishes) for key, amount in RECIPES[dish].items()]}
