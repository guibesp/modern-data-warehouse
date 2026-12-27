"""Reference vocabulary for the fictitious store. Every name here is invented."""

CITIES = [
    ("São Paulo", "SP", 30),
    ("Campinas", "SP", 9),
    ("Rio de Janeiro", "RJ", 16),
    ("Belo Horizonte", "MG", 11),
    ("Curitiba", "PR", 8),
    ("Porto Alegre", "RS", 7),
    ("Florianópolis", "SC", 5),
    ("Recife", "PE", 6),
    ("Salvador", "BA", 6),
    ("Goiânia", "GO", 4),
]

FIRST_NAMES = [
    "Ana", "Bruno", "Camila", "Diego", "Elisa", "Felipe", "Gabriela", "Hugo", "Isabela", "João",
    "Karina", "Lucas", "Marina", "Nicolas", "Olívia", "Paulo", "Renata", "Sérgio", "Tatiana", "Vitor",
]  # fmt: skip

LAST_NAMES = [
    "Almeida", "Barbosa", "Cardoso", "Dias", "Esteves", "Ferreira", "Gomes", "Henriques", "Lima",
    "Machado", "Nogueira", "Oliveira", "Pereira", "Queiroz", "Ribeiro", "Santos", "Teixeira", "Vieira",
]  # fmt: skip

# category -> (product nouns, min price, max price, unit cost as a share of price)
CATEGORIES = {
    "Home & Kitchen": (["Kettle", "Pan Set", "Knife Block", "Blender", "Storage Jar"], 40, 450, 0.58),
    "Electronics": (["Headphones", "Speaker", "Smart Lamp", "Power Bank", "Webcam"], 90, 1200, 0.72),
    "Sports": (["Yoga Mat", "Dumbbell Pair", "Running Belt", "Water Bottle", "Backpack"], 35, 380, 0.52),
    "Beauty": (["Face Cream", "Shampoo", "Sunscreen", "Perfume", "Lip Balm"], 20, 320, 0.41),
    "Books & Stationery": (["Notebook", "Planner", "Pen Kit", "Desk Organizer", "Sketchbook"], 15, 160, 0.49),
}  # fmt: skip

PRODUCT_LINES = ["Aurora", "Brisa", "Cobalto", "Duna", "Estela"]

WAREHOUSES = [("SP01", 0.7), ("PE01", 0.3)]

# code, name, channel, first active day (offset from simulation start), active days, daily budget BRL
CAMPAIGNS = [
    ("always-on-search", "Always-on Search", "paid_search", 0, 3650, 260.0),
    ("always-on-social", "Always-on Social", "paid_social", 0, 3650, 210.0),
    ("winter-sale", "Winter Sale", "paid_social", 10, 25, 420.0),
    ("fathers-day", "Father's Day", "paid_search", 28, 14, 380.0),
    ("newsletter-weekly", "Weekly Newsletter", "email", 0, 3650, 25.0),
    ("spring-launch", "Spring Launch", "paid_social", 80, 30, 450.0),
    ("affiliate-reviews", "Affiliate Reviews", "affiliate", 45, 3650, 90.0),
]
