import sqlite3
import os
import csv
import json
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
DB_PATH = os.path.join(DATA_DIR, 'gamergear.db')
GAME_CSV_PATH = os.path.join(
    BASE_DIR, 'raw-dataset', 'pc_games_hardware_requirements_and_benchmarks_2026.csv'
)
GAME_JSON_PATH = os.path.join(DATA_DIR, 'game_requirements.json')

# Pastikan folder 'data' tersedia
os.makedirs(DATA_DIR, exist_ok=True)

# Membuat atau terhubung ke database SQLite
conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# 1. Tabel laptops
cursor.execute('''
CREATE TABLE IF NOT EXISTS laptops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama TEXT NOT NULL,
    merek TEXT,
    cpu TEXT,
    gpu TEXT,
    ram_gb INTEGER,
    ssd_gb INTEGER,
    layar_inci REAL,
    refresh_rate INTEGER,
    harga_listing INTEGER,
    harga_prediksi INTEGER,
    skor_value REAL,
    tier_performa REAL
)
''')

# 2. Tabel peripherals
cursor.execute('''
CREATE TABLE IF NOT EXISTS peripherals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kategori TEXT,
    nama TEXT NOT NULL,
    merek TEXT,
    spesifikasi TEXT,
    harga INTEGER
)
''')

# 3. Tabel reviews
cursor.execute('''
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    id_sumber TEXT,
    produk_id INTEGER,
    sumber TEXT,
    teks_asli TEXT,
    teks_bersih TEXT,
    tanggal TEXT,
    FOREIGN KEY (produk_id) REFERENCES laptops (id)
)
''')
review_columns = {row[1] for row in cursor.execute("PRAGMA table_info(reviews)")}
if 'id_sumber' not in review_columns:
    cursor.execute('ALTER TABLE reviews ADD COLUMN id_sumber TEXT')
cursor.execute('''
CREATE UNIQUE INDEX IF NOT EXISTS idx_reviews_source_id
ON reviews (sumber, id_sumber)
''')

# 4. Tabel sentiment_results
cursor.execute('''
CREATE TABLE IF NOT EXISTS sentiment_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id INTEGER,
    aspek TEXT,
    label_sentimen TEXT,
    skor REAL,
    FOREIGN KEY (review_id) REFERENCES reviews (id)
)
''')

# 5. Tabel complaint_clusters
cursor.execute('''
CREATE TABLE IF NOT EXISTS complaint_clusters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cluster_no INTEGER,
    label TEXT,
    kata_kunci TEXT,
    jumlah_ulasan INTEGER
)
''')

# 6. Tabel game_requirements
cursor.execute('''
CREATE TABLE IF NOT EXISTS game_requirements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama_game TEXT NOT NULL,
    min_cpu TEXT,
    min_gpu TEXT,
    rec_cpu TEXT,
    rec_gpu TEXT,
    storage_gb INTEGER,
    min_cpu_tier INTEGER,
    min_gpu_tier INTEGER,
    min_ram_gb INTEGER,
    rec_cpu_tier INTEGER,
    rec_gpu_tier INTEGER,
    rec_ram_gb INTEGER
)
''')
game_columns = {row[1] for row in cursor.execute("PRAGMA table_info(game_requirements)")}
for column, column_type in (
    ('min_cpu', 'TEXT'),
    ('min_gpu', 'TEXT'),
    ('rec_cpu', 'TEXT'),
    ('rec_gpu', 'TEXT'),
    ('storage_gb', 'INTEGER'),
):
    if column not in game_columns:
        cursor.execute(f'ALTER TABLE game_requirements ADD COLUMN {column} {column_type}')


def parse_requirement_text(value):
    normalized = (value or '').strip()
    return normalized if normalized and normalized.casefold() != 'n/a' else None


def parse_capacity_gb(value):
    normalized = (value or '').strip()
    if not normalized or normalized.casefold() == 'n/a':
        return None
    match = re.search(r'(\d+(?:\.\d+)?)\s*(mb|gb)?', normalized, re.IGNORECASE)
    if not match:
        return None
    amount = float(match.group(1))
    unit = (match.group(2) or 'gb').lower()
    if unit == 'mb':
        amount /= 1024
    return max(1, int(amount + 0.999)) if amount > 0 else None


def compile_tier_patterns(tier_map):
    return [
        (re.compile(r'(?<!\w)' + re.escape(name.casefold()) + r'(?!\w)'), tier)
        for name, tier in tier_map.items()
        if name
    ]


def map_component_tier(value, tier_patterns):
    normalized = (value or '').casefold()
    matches = [
        tier for pattern, tier in tier_patterns
        if pattern.search(normalized)
    ]
    return max(matches) if matches else None


def import_game_requirements():
    if not os.path.exists(GAME_CSV_PATH):
        return 0

    with open(GAME_JSON_PATH, encoding='utf-8') as game_json:
        tier_data = json.load(game_json)
    cpu_patterns = compile_tier_patterns(tier_data.get('cpu_tiers', {}))
    gpu_patterns = compile_tier_patterns(tier_data.get('gpu_tiers', {}))
    existing_names = {
        row[0].strip().casefold()
        for row in cursor.execute("SELECT nama_game FROM game_requirements")
        if row[0] and row[0].strip()
    }

    inserted = 0
    with open(GAME_CSV_PATH, encoding='utf-8-sig', newline='') as csv_file:
        for row in csv.DictReader(csv_file):
            name = (row.get('game_title') or '').strip()
            name_key = name.casefold()
            if not name or name_key in existing_names:
                continue

            min_cpu = parse_requirement_text(row.get('minimum_cpu'))
            min_gpu = parse_requirement_text(row.get('minimum_gpu'))
            rec_cpu = parse_requirement_text(row.get('recommended_cpu'))
            rec_gpu = parse_requirement_text(row.get('recommended_gpu'))
            cursor.execute("""
                INSERT INTO game_requirements (
                    nama_game, min_cpu, min_gpu, min_ram_gb, rec_cpu, rec_gpu,
                    rec_ram_gb, storage_gb, min_cpu_tier, min_gpu_tier,
                    rec_cpu_tier, rec_gpu_tier
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                name,
                min_cpu,
                min_gpu,
                parse_capacity_gb(row.get('minimum_ram')),
                rec_cpu,
                rec_gpu,
                parse_capacity_gb(row.get('recommended_ram')),
                parse_capacity_gb(row.get('storage_requirement')),
                map_component_tier(min_cpu, cpu_patterns),
                map_component_tier(min_gpu, gpu_patterns),
                map_component_tier(rec_cpu, cpu_patterns),
                map_component_tier(rec_gpu, gpu_patterns),
            ))
            existing_names.add(name_key)
            inserted += 1
    return inserted

# 7. Tabel chat_logs
cursor.execute('''
CREATE TABLE IF NOT EXISTS chat_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    waktu TEXT,
    pertanyaan TEXT,
    intent TEXT,
    dijawab BOOLEAN
)
''')

# 8. Tabel unanswered_queries
cursor.execute('''
CREATE TABLE IF NOT EXISTS unanswered_queries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    waktu TEXT,
    pertanyaan TEXT,
    intent_terdekat TEXT,
    status_tinjauan TEXT DEFAULT 'pending'
)
''')

imported_games = import_game_requirements()
conn.commit()
conn.close()
print(
    "Database data/gamergear.db dan seluruh tabel berhasil dibuat! "
    f"Game baru diimpor dari CSV: {imported_games}"
)