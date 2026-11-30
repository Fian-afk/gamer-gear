"""
Unit test suite komprehensif untuk Flask API endpoints GamerGear (app/routes.py).
Menguji seluruh endpoint sesuai spesifikasi:
- GET /
- GET /api/options
- POST /api/check-game
- POST /api/predict
- GET /api/recommend (dengan berbagai opsi query parameter)
- GET /api/sentiment/<produk_id> & GET /api/sentiment/overview
- GET /api/clusters
- GET /api/compare
- POST /api/chat
- GET /admin/unanswered & POST /admin/unanswered/<query_id>/resolve
"""

import os
import sqlite3
import sys

# Tambahkan root path proyek ke sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from app import create_app
import app.routes as routes


@pytest.fixture(scope="module")
def client():
    app = create_app({"TESTING": True})
    with app.test_client() as client:
        yield client


# =============================================================================
# 1. GET /: Halaman Utama
# =============================================================================

def test_get_index(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"GamerGear" in response.data
    assert b'id="analitik"' not in response.data
    assert b"Analitik Pasar" not in response.data
    assert b"Rangkuman Isu" in response.data


# =============================================================================
# 2. GET /api/options: Opsi Dropdown & Filter
# =============================================================================

def test_get_options(client):
    response = client.get("/api/options")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert isinstance(data["games"], list)
    assert data["total_games"] == len(data["games"])
    assert data["total_games"] >= 392
    assert data["games"] == sorted(data["games"], key=str.casefold)
    assert "Grand Theft Auto VI" in data["games"]
    assert isinstance(data["cpu_tiers"], list)
    assert len(data["cpu_tiers"]) > 0
    assert isinstance(data["gpu_tiers"], list)
    assert len(data["gpu_tiers"]) > 0
    assert isinstance(data["merek"], list)
    assert len(data["merek"]) > 0


# =============================================================================
# 3. POST /api/check-game: Kompatibilitas Game & Rekomendasi Laptop
# =============================================================================

def test_check_game_valid(client):
    payload = {
        "game": "Black Myth: Wukong",
        "cpu": "Intel Core i5-12450H",
        "gpu": "RTX 3050 4GB",
        "ram_gb": 8
    }
    response = client.post("/api/check-game", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert "game" in data
    assert data["game"]["nama_game"] == "Black Myth: Wukong"
    assert "status" in data
    assert data["status"] in ["Rekomendasi", "Minimum", "Tidak Kompatibel"]
    assert "komponen" in data
    assert "cpu" in data["komponen"]
    assert "gpu" in data["komponen"]
    assert "ram" in data["komponen"]
    assert "estimasi_performa" in data
    assert 0 <= data["elapsed_ms"] < 20
    assert routes.CACHED_LAPTOPS
    assert all(
        "cpu_tier" in laptop and "gpu_tier" in laptop
        for laptop in routes.CACHED_LAPTOPS
    )

    # Karena status adalah 'Minimum' atau 'Tidak Kompatibel', harus ada rekomendasi_laptop
    if data["status"] in ["Minimum", "Tidak Kompatibel"]:
        assert "rekomendasi_laptop" in data
        assert isinstance(data["rekomendasi_laptop"], list)
        assert len(data["rekomendasi_laptop"]) <= 6
        if len(data["rekomendasi_laptop"]) > 0:
            item = data["rekomendasi_laptop"][0]
            for field in ["id", "nama", "merek", "cpu", "gpu", "ram_gb", "ssd_gb", "harga_listing", "skor_value", "performa_game"]:
                assert field in item


def test_check_game_from_sqlite_catalog(client):
    response = client.post("/api/check-game", json={
        "game": "Grand Theft Auto VI",
        "cpu": "Intel Core i7 13700H",
        "gpu": "RTX 4060",
        "ram_gb": 16,
    })

    assert response.status_code == 200
    data = response.get_json()
    assert data["game"]["nama_game"] == "Grand Theft Auto VI"
    assert data["elapsed_ms"] < 10


def test_check_game_recommendation_tier(client):
    # Spek tinggi untuk game ringan -> harus lolos Rekomendasi
    payload = {
        "game": "Valorant",
        "cpu": "Intel Core i7 13700H",
        "gpu": "RTX 4060",
        "ram_gb": 16
    }
    response = client.post("/api/check-game", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "Rekomendasi"
    assert "60+ FPS" in data["estimasi_performa"]
    assert data["elapsed_ms"] < 20


def test_check_game_not_found(client):
    payload = {
        "game": "Game antah berantah 1234xyz",
        "cpu": "i5",
        "gpu": "gtx 1650",
        "ram_gb": 8
    }
    response = client.post("/api/check-game", json=payload)
    assert response.status_code == 404
    data = response.get_json()
    assert data["success"] is False
    assert "elapsed_ms" in data


def test_check_game_uses_cached_laptop_tiers(client, monkeypatch):
    def unexpected_database_connection():
        pytest.fail("The check-game route must use the startup laptop cache.")

    monkeypatch.setattr(routes, "get_db_connection", unexpected_database_connection)
    response = client.post("/api/check-game", json={
        "game": "Black Myth: Wukong",
        "cpu": "unknown cpu model",
        "gpu": "unknown gpu model",
        "ram_gb": 4,
    })

    assert response.status_code == 200
    assert response.get_json()["rekomendasi_laptop"]


def test_exact_and_substring_lookups_skip_rapidfuzz(client, monkeypatch):
    def unexpected_fuzzy_match(*args, **kwargs):
        pytest.fail("Exact or substring matches should not use RapidFuzz.")

    monkeypatch.setattr(routes.process, "extractOne", unexpected_fuzzy_match)
    monkeypatch.setattr(routes, "get_chatbot_engine", unexpected_fuzzy_match)
    routes.find_game.cache_clear()
    routes.get_cpu_tier.cache_clear()
    routes.get_gpu_tier.cache_clear()

    assert routes.find_game("Valorant")["nama_game"] == "Valorant"
    assert routes.find_game("Saya ingin bermain Valorant sekarang")["nama_game"] == "Valorant"

    cpu_name = routes._cpu_tier_names[0]
    gpu_name = routes._gpu_tier_names[0]
    assert routes.get_cpu_tier(cpu_name) == routes._cpu_tier_lookup[cpu_name]
    assert routes.get_cpu_tier(f"CPU: {cpu_name}") == routes._cpu_tier_lookup[cpu_name]
    assert routes.get_gpu_tier(gpu_name) == routes._gpu_tier_lookup[gpu_name]
    assert routes.get_gpu_tier(f"GPU: {gpu_name}") == routes._gpu_tier_lookup[gpu_name]


def test_check_game_missing_game(client):
    response = client.post("/api/check-game", json={"cpu": "i5", "gpu": "RTX 3050"})
    assert response.status_code == 400


# =============================================================================
# 4. POST /api/predict: Estimasi Harga Wajar ML
# =============================================================================

def test_predict_price_valid(client):
    payload = {
        "ram_gb": 16,
        "ssd_gb": 512,
        "layar_inci": 15.6,
        "refresh_rate": 120,
        "tier_performa": 2.5,
        "harga_listing": 18000000
    }
    response = client.post("/api/predict", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    model = routes.get_price_model()
    model_features = [
        payload[name] for name in model.feature_names_in_
    ]
    expected_price = int(round(model.predict(
        routes.pd.DataFrame([model_features], columns=model.feature_names_in_)
    )[0]))
    assert data["success"] is True
    assert data["harga_prediksi"] == expected_price
    assert data["harga_prediksi"] > 0
    assert "harga_prediksi_formatted" in data
    assert "status_kelayakan" in data
    assert data["status_kelayakan"] in ["Worth It", "Harga Wajar", "Overpriced"]
    assert "selisih_harga" in data
    assert "skor_value" in data
    assert "status_value" in data
    assert data["parsed_input"]["refresh_rate"] == 120
    assert data["parsed_input"]["harga_listing"] == 18000000
    assert data["elapsed_ms"] < 50
    assert routes.get_price_model().n_jobs == 1


def test_component_tier_substring_lookup_skips_chatbot_and_fuzzy(client, monkeypatch):
    cpu_name = routes._cpu_tier_names[0]
    expected_tier = routes._cpu_tier_lookup[cpu_name]

    def unexpected_fallback(*args, **kwargs):
        pytest.fail("A known tier substring should not use chatbot or RapidFuzz.")

    monkeypatch.setattr(routes, "get_chatbot_engine", unexpected_fallback)
    monkeypatch.setattr(routes.process, "extractOne", unexpected_fallback)

    assert routes.map_component_to_tier(f"CPU: {cpu_name}", "cpu") == expected_tier


def test_predict_price_invalid(client):
    # Payload kosong
    r1 = client.post("/api/predict", json={})
    assert r1.status_code == 400

    # Nilai non-positif
    r2 = client.post("/api/predict", json={"ram_gb": -4, "ssd_gb": 512, "layar_inci": 15.6, "refresh_rate": 144})
    assert r2.status_code == 400


# =============================================================================
# 5. GET /api/recommend: Rekomendasi Laptop
# =============================================================================

def test_recommend_laptops_valid_budget(client):
    response = client.get("/api/recommend?budget=15000000")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["budget"] == 15000000
    assert len(data["data"]) > 0
    assert data["data"][0]["harga_listing"] <= 15000000


def test_recommend_laptops_text_budget(client):
    response = client.get("/api/recommend?budget=15jt")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["budget"] == 15000000


def test_recommend_laptops_alternative(client):
    # Budget sangat kecil -> 3 alternatif termurah
    response = client.get("/api/recommend?budget=5000000")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["is_alternative"] is True
    assert len(data["data"]) == 3


def test_recommend_laptops_optional_params(client):
    # Panggilan tanpa budget (budget opsional)
    response = client.get("/api/recommend")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert len(data["data"]) > 0

    # Filter merek dan sort termurah
    r_filter = client.get("/api/recommend?merek=asus&sort=termurah&limit=5")
    assert r_filter.status_code == 200
    d_filter = r_filter.get_json()
    assert d_filter["success"] is True
    for item in d_filter["data"]:
        assert item["merek"].lower() == "asus"


def test_recommend_laptops_pagination_is_limited_to_12(client):
    first_page = client.get("/api/recommend?page=1&limit=50").get_json()
    second_page = client.get("/api/recommend?page=2&limit=50").get_json()

    assert first_page["success"] is True
    assert first_page["per_page"] == 12
    assert len(first_page["data"]) == 12
    assert first_page["total_pages"] == (first_page["total"] + 11) // 12
    assert first_page["page"] == 1
    assert second_page["page"] == 2
    assert len(second_page["data"]) <= 12
    assert not {
        laptop["id"] for laptop in first_page["data"]
    }.intersection(laptop["id"] for laptop in second_page["data"])


def test_recommend_laptops_invalid_budget(client):
    # Budget bukan angka
    response = client.get("/api/recommend?budget=-1000")
    assert response.status_code == 400


# =============================================================================
# 6. GET /api/sentiment/<produk_id> & GET /api/sentiment/overview
# =============================================================================

def test_extract_series_keywords():
    assert routes.extract_series_keywords("Lenovo LOQ 15IRX9", "Lenovo") == ["loq"]
    assert routes.extract_series_keywords("ASUS ROG Strix G16", "ASUS") == ["rog", "strix", "zephyrus"]
    assert routes.extract_series_keywords("ASUS TUF A15", "ASUS") == ["tuf"]
    assert routes.extract_series_keywords("Lenovo V14", "Lenovo") == []
    assert routes.extract_series_keywords("Lenovo IdeaPad Gaming 3", "Lenovo") == []
    assert routes.extract_series_keywords("Razer Blade 18", "Razer") == []
    assert routes.contains_series_keyword("Review ROG G16", "rog") is True
    assert routes.contains_series_keyword("program ini progress", "rog") is False
    rog_keywords = routes.extract_series_keywords("ASUS ROG Strix G16", "ASUS")
    assert not any(
        routes.contains_series_keyword("ASUS TUF A15", keyword)
        for keyword in rog_keywords
    )


def test_get_sentiment_product_matches_series_reviews(client):
    # Ulasan YouTube menyebut seri LOQ meskipun produk_id ulasan bernilai NULL.
    response = client.get("/api/sentiment/1")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["is_global_fallback"] is False
    assert data["matched_series"] == "loq"
    assert data["total_ulasan"] > 0
    assert isinstance(data["sentiment_by_aspect"], list)
    assert isinstance(data["rangkuman_isu"], str)
    assert isinstance(data["top_isu"], list)
    assert isinstance(data["kata_kunci_keluhan"], list)
    assert isinstance(data["contoh_keluhan"], list)
    assert "ringkasan_sentimen" in data
    assert "persentase" in data
    assert data["issue_tags_are_global"] is True
    if data["issue_tags"]:
        assert all("label" in tag and "jumlah_ulasan" in tag for tag in data["issue_tags"])


def test_get_sentiment_product_uses_global_fallback_when_series_has_no_reviews(
    client, tmp_path, monkeypatch
):
    db_path = tmp_path / "sentiment-fallback.db"
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE laptops (id INTEGER PRIMARY KEY, nama TEXT, merek TEXT);
        CREATE TABLE reviews (
            id INTEGER PRIMARY KEY, produk_id INTEGER, teks_asli TEXT,
            teks_bersih TEXT, sumber TEXT
        );
        CREATE TABLE sentiment_results (
            review_id INTEGER, aspek TEXT, label_sentimen TEXT, skor REAL
        );
        CREATE TABLE complaint_clusters (
            cluster_no INTEGER, label TEXT, jumlah_ulasan INTEGER
        );
        INSERT INTO laptops VALUES (1, 'Model Unik 15', 'Merek Contoh');
        INSERT INTO reviews VALUES (
            1, NULL, 'Komentar ulasan untuk produk berbeda dengan keluhan baterai yang cukup panjang.',
            'komentar ulasan produk berbeda keluhan baterai panjang', 'YouTube'
        );
        INSERT INTO sentiment_results VALUES (1, 'baterai', 'negatif', 0.1);
    """)
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(db_path))

    response = client.get("/api/sentiment/1")

    assert response.status_code == 200
    data = response.get_json()
    assert data["is_global_fallback"] is True
    assert data["matched_series"] is None
    assert data["total_ulasan"] == 1
    assert data["top_isu"][0]["aspek"] == "baterai"
    assert data["contoh_keluhan"] == []
    assert "ulasan pasar global" in data["rangkuman_isu"]


def test_get_sentiment_product_filters_substrings_and_comparison_quotes(
    client, tmp_path, monkeypatch
):
    db_path = tmp_path / "sentiment-series-match.db"
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE laptops (id INTEGER PRIMARY KEY, nama TEXT, merek TEXT);
        CREATE TABLE reviews (
            id INTEGER PRIMARY KEY, produk_id INTEGER, teks_asli TEXT,
            teks_bersih TEXT, sumber TEXT
        );
        CREATE TABLE sentiment_results (
            review_id INTEGER, aspek TEXT, label_sentimen TEXT, skor REAL
        );
        CREATE TABLE complaint_clusters (
            cluster_no INTEGER, label TEXT, jumlah_ulasan INTEGER
        );
        INSERT INTO laptops VALUES (1, 'Lenovo LOQ 15IRX9', 'Lenovo');
        INSERT INTO reviews VALUES
            (1, NULL, 'Program ini mengalami progress, tetapi membahas laptop lain.',
             'program progress membahas laptop lain', 'YouTube'),
            (2, NULL, 'Lenovo V14 ini tidak cocok dan membuat pengguna kecewa.',
             'lenovo v14 tidak cocok membuat pengguna kecewa', 'YouTube'),
            (3, NULL, 'LOQ baterainya boros dan kipasnya berisik saat dipakai lama.',
             'loq baterai boros kipas berisik dipakai lama', 'YouTube'),
            (4, NULL, 'Pongo, TUF, Nitro atau LOQ? Bingung memilih untuk kuliah.',
             'pongo tuf nitro loq bingung memilih kuliah', 'YouTube'),
            (5, NULL, 'Ada yang tahu LOQ ini bagus atau tidak untuk dibeli?',
             'loq bagus dibeli', 'YouTube'),
            (6, NULL, 'LOQ cepat panas dan kipas berisik ketika menjalankan game.',
             'loq panas kipas berisik menjalankan game', 'YouTube');
        INSERT INTO sentiment_results VALUES
            (1, 'umum', 'negatif', 0.1),
            (2, 'umum', 'negatif', 0.1),
            (3, 'baterai', 'negatif', 0.1),
            (3, 'suhu', 'negatif', 0.1),
            (4, 'umum', 'negatif', 0.1),
            (5, 'umum', 'negatif', 0.1),
            (6, 'baterai', 'negatif', 0.1);
    """)
    conn.close()
    monkeypatch.setattr(routes, "DB_PATH", str(db_path))

    response = client.get("/api/sentiment/1")

    assert response.status_code == 200
    data = response.get_json()
    assert data["is_global_fallback"] is False
    assert data["total_ulasan"] == 4
    assert data["top_isu"][0]["aspek"] == "baterai"
    assert len(data["contoh_keluhan"]) == 2
    assert all(
        routes.contains_series_keyword(quote["teks_asli"], "loq")
        for quote in data["contoh_keluhan"]
    )
    assert all("program" not in keyword for keyword in data["kata_kunci_keluhan"])
    assert set(data["kata_kunci_keluhan"]).intersection({"baterai", "boros", "kipas", "berisik", "panas"})


def test_get_sentiment_overview(client):
    response = client.get("/api/sentiment/overview")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["total_ulasan"] > 0
    assert "ringkasan_sentimen" in data


def test_get_sentiment_not_found(client):
    response = client.get("/api/sentiment/999999")
    assert response.status_code == 404


# =============================================================================
# 7. GET /api/clusters: Klaster Keluhan Pengguna
# =============================================================================

def test_get_clusters(client):
    response = client.get("/api/clusters")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["total_klaster"] == 4
    assert len(data["data"]) == 4
    assert "label" in data["data"][0]
    assert "kata_kunci" in data["data"][0]


# =============================================================================
# 8. POST /api/chat: Mesin Chatbot
# =============================================================================

def test_chat_endpoint_valid(client):
    payload = {"message": "Halo, selamat pagi!"}
    response = client.post("/api/chat", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["intent"] == "sapaan_bantuan"
    assert "GamerGear AI" in data["response"]


def test_chat_endpoint_empty(client):
    response = client.post("/api/chat", json={"message": ""})
    assert response.status_code == 400


# =============================================================================
# 9. GET /api/compare: Komparasi Laptop
# =============================================================================

def test_compare_laptops_valid(client):
    response = client.get("/api/compare?ids=1,2")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["count"] == 2
    assert "analysis" in data
    assert "cheapest" in data["analysis"]
    assert "highest_performance" in data["analysis"]
    assert "best_value" in data["analysis"]


def test_compare_laptops_invalid(client):
    # Kurang dari 2 ID
    r1 = client.get("/api/compare?ids=1")
    assert r1.status_code == 400

    # Tanpa parameter
    r2 = client.get("/api/compare")
    assert r2.status_code == 400


# =============================================================================
# 10. GET /admin/unanswered & POST /admin/unanswered/<id>/resolve
# =============================================================================

def test_admin_unanswered_html(client):
    # Akses biasa merender template admin_unanswered.html
    response = client.get("/admin/unanswered")
    assert response.status_code == 200
    assert b"Daftar Pertanyaan Belum Terjawab" in response.data


def test_admin_unanswered_json(client):
    # Akses dengan Accept: application/json mengembalikan JSON
    response = client.get("/admin/unanswered", headers={"Accept": "application/json"})
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert "total" in data
    assert isinstance(data["data"], list)


def test_admin_unanswered_resolve(client):
    # Tandai pertanyaan ID 1 sebagai reviewed
    response = client.post("/admin/unanswered/1/resolve")
    assert response.status_code == 200
    data = response.get_json()
    assert data["success"] is True
    assert data["status_tinjauan"] == "reviewed"

    # Query dengan ID fiktif -> 404
    r_not_found = client.post("/admin/unanswered/999999/resolve")
    assert r_not_found.status_code == 404
