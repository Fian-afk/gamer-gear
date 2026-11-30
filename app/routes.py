"""
Modul Endpoint REST API Flask untuk GamerGear (app/routes.py).
Menyediakan endpoint web, opsi filter, cek kompatibilitas game & rekomendasi upgrade,
estimasi harga wajar ML, rekomendasi laptop, analisis sentimen ulasan & klaster,
chatbot rule-based, komparasi laptop, serta panel admin unanswered queries.
"""

import os
import re
import json
import math
import sqlite3
import time
from collections import Counter, defaultdict
from functools import lru_cache
from typing import Optional, Dict, Any, List, Tuple, Set

import joblib
import numpy as np
import pandas as pd
from flask import Blueprint, render_template, request, jsonify, current_app
from rapidfuzz import process, fuzz

from app.services.chatbot_engine import ChatbotEngine, format_rupiah


# Blueprint Flask GamerGear
main_bp = Blueprint("main", __name__)

# =============================================================================
# 1. Konfigurasi Path Absolut & Helper Koneksi Resource
# =============================================================================

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.path.join(BASE_DIR, "data", "gamergear.db")
GAME_REQ_PATH = os.path.join(BASE_DIR, "data", "game_requirements.json")

# Mendukung folder 'models' maupun 'model'
PRIMARY_MODEL_PATH = os.path.join(BASE_DIR, "models", "laptop_price_model.pkl")
SECONDARY_MODEL_PATH = os.path.join(BASE_DIR, "model", "laptop_price_model.pkl")
MODEL_PATH = PRIMARY_MODEL_PATH if os.path.exists(PRIMARY_MODEL_PATH) else SECONDARY_MODEL_PATH

# Cache resource agar efisien
_cached_price_model = None
_cached_price_forest = None
_cached_chatbot_engine = None
_cached_game_data = None
_cpu_tier_lookup = None
_gpu_tier_lookup = None
_cpu_tier_names = None
_gpu_tier_names = None
_game_lookup = None
_game_phrases = None
CACHED_LAPTOPS = None
CACHED_GAMES = None
_prediction_resources_initialized = False
_game_check_cache_initialized = False


def get_db_connection() -> sqlite3.Connection:
    """Membuat koneksi ke database SQLite lokal gamergear.db dengan sqlite3.Row."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_price_model():
    """
    Memuat model regresi estimasi harga (laptop_price_model.pkl) menggunakan joblib.load
    dengan blok try-except sebagai pengaman.
    """
    global _cached_price_model
    if _cached_price_model is None:
        try:
            target_path = PRIMARY_MODEL_PATH if os.path.exists(PRIMARY_MODEL_PATH) else SECONDARY_MODEL_PATH
            if not os.path.exists(target_path):
                raise FileNotFoundError(f"Model file tidak ditemukan di {PRIMARY_MODEL_PATH} atau {SECONDARY_MODEL_PATH}")
            _cached_price_model = joblib.load(target_path)
        except Exception as e:
            raise RuntimeError(f"Gagal memuat model laptop_price_model.pkl: {str(e)}")
    if hasattr(_cached_price_model, "n_jobs"):
        _cached_price_model.n_jobs = 1
    return _cached_price_model


def get_chatbot_engine() -> ChatbotEngine:
    """Memuat instance ChatbotEngine dari app/services/chatbot_engine.py."""
    global _cached_chatbot_engine
    if _cached_chatbot_engine is None:
        _cached_chatbot_engine = ChatbotEngine(
            db_path=DB_PATH,
            json_path=GAME_REQ_PATH,
            knowledge_base=get_game_requirements_data(),
        )
    return _cached_chatbot_engine


def get_game_requirements_data() -> Dict[str, Any]:
    """Memuat knowledge base dari data/game_requirements.json dengan caching."""
    global _cached_game_data
    if _cached_game_data is None:
        if not os.path.exists(GAME_REQ_PATH):
            raise FileNotFoundError(f"File data/game_requirements.json tidak ditemukan di: {GAME_REQ_PATH}")
        with open(GAME_REQ_PATH, "r", encoding="utf-8") as f:
            _cached_game_data = json.load(f)
    return _cached_game_data


def load_all_games() -> List[Dict[str, Any]]:
    """Ambil katalog game gabungan SQLite dan JSON dari cache chatbot startup."""
    global CACHED_GAMES
    if CACHED_GAMES is None:
        CACHED_GAMES = get_chatbot_engine().games
    return CACHED_GAMES


def predict_single_row(model: Any, model_features: Dict[str, float]) -> float:
    """Prediksi satu baris tanpa joblib parallel overhead untuk RandomForestRegressor."""
    feature_names = [
        str(name) for name in getattr(
            model,
            "feature_names_in_",
            ["ram_gb", "ssd_gb", "layar_inci", "refresh_rate", "tier_performa"],
        )
    ]
    ordered_values = [model_features[name] for name in feature_names]

    if _cached_price_forest and _cached_price_forest["model"] is model:
        forest = _cached_price_forest
        rows = np.arange(forest["tree_count"])
        nodes = np.zeros(forest["tree_count"], dtype=np.intp)
        input_values = np.asarray(ordered_values)
        while True:
            left_children = forest["children_left"][rows, nodes]
            active_rows = rows[left_children != -1]
            if active_rows.size == 0:
                break

            active_nodes = nodes[active_rows]
            feature_indexes = forest["features"][active_rows, active_nodes]
            go_left = (
                input_values[feature_indexes]
                <= forest["thresholds"][active_rows, active_nodes]
            )
            nodes[active_rows] = np.where(
                go_left,
                forest["children_left"][active_rows, active_nodes],
                forest["children_right"][active_rows, active_nodes],
            )

        return float(np.mean(forest["values"][rows, nodes]))

    estimators = getattr(model, "estimators_", None)
    if (
        model.__class__.__name__ == "RandomForestRegressor"
        and estimators
        and getattr(model, "n_outputs_", 1) == 1
    ):
        total_prediction = 0.0
        for estimator in estimators:
            tree = estimator.tree_
            node = 0
            while tree.children_left[node] != -1:
                feature_index = tree.feature[node]
                if ordered_values[feature_index] <= tree.threshold[node]:
                    node = tree.children_left[node]
                else:
                    node = tree.children_right[node]
            total_prediction += float(tree.value[node][0][0])
        return total_prediction / len(estimators)

    input_df = pd.DataFrame([ordered_values], columns=feature_names)
    return float(model.predict(input_df)[0])


def _prepare_price_forest(model: Any) -> None:
    global _cached_price_forest
    estimators = getattr(model, "estimators_", None)
    if (
        model.__class__.__name__ != "RandomForestRegressor"
        or not estimators
        or getattr(model, "n_outputs_", 1) != 1
    ):
        _cached_price_forest = None
        return

    tree_count = len(estimators)
    max_nodes = max(estimator.tree_.node_count for estimator in estimators)
    children_left = np.full((tree_count, max_nodes), -1, dtype=np.intp)
    children_right = np.full((tree_count, max_nodes), -1, dtype=np.intp)
    features = np.full((tree_count, max_nodes), -1, dtype=np.intp)
    thresholds = np.zeros((tree_count, max_nodes), dtype=np.float64)
    values = np.zeros((tree_count, max_nodes), dtype=np.float64)

    for row, estimator in enumerate(estimators):
        tree = estimator.tree_
        node_count = tree.node_count
        children_left[row, :node_count] = tree.children_left
        children_right[row, :node_count] = tree.children_right
        features[row, :node_count] = tree.feature
        thresholds[row, :node_count] = tree.threshold
        values[row, :node_count] = tree.value[:, 0, 0]

    _cached_price_forest = {
        "model": model,
        "tree_count": tree_count,
        "children_left": children_left,
        "children_right": children_right,
        "features": features,
        "thresholds": thresholds,
        "values": values,
    }


def _build_component_tier_lookups(data: Dict[str, Any]) -> None:
    global _cpu_tier_lookup, _gpu_tier_lookup, _cpu_tier_names, _gpu_tier_names

    cpu_tiers = data.get("cpu_tiers", {})
    gpu_tiers = data.get("gpu_tiers", {})
    _cpu_tier_lookup = {str(name).casefold().strip(): tier for name, tier in cpu_tiers.items()}
    _gpu_tier_lookup = {str(name).casefold().strip(): tier for name, tier in gpu_tiers.items()}
    _cpu_tier_names = sorted(_cpu_tier_lookup, key=len, reverse=True)
    _gpu_tier_names = sorted(_gpu_tier_lookup, key=len, reverse=True)


def initialize_prediction_resources() -> None:
    """Muat model prediksi dan data tier sekali saat aplikasi dimulai."""
    global _prediction_resources_initialized
    if _prediction_resources_initialized:
        return

    model = get_price_model()
    _prepare_price_forest(model)
    _build_component_tier_lookups(get_game_requirements_data())
    warmup_features = {
        "ram_gb": 16,
        "ssd_gb": 512,
        "layar_inci": 15.6,
        "refresh_rate": 144,
        "tier_performa": 2.5,
    }
    predict_single_row(model, warmup_features)
    _prediction_resources_initialized = True


def parse_budget_input(budget_raw: Any) -> Optional[int]:
    """Helper untuk mem-parsing input budget angka maupun teks seperti '15jt', '15.000.000'."""
    if budget_raw is None:
        return None
    if isinstance(budget_raw, (int, float)):
        return int(budget_raw)

    text = str(budget_raw).strip()
    if text.startswith("-"):
        return -1

    engine = get_chatbot_engine()
    budget_parsed = engine.extract_budget(text)
    if budget_parsed is not None:
        return budget_parsed

    try:
        return int(text)
    except ValueError:
        pass

    digits_only = re.sub(r"\D", "", text)
    if digits_only and re.search(r"\d", text):
        return int(digits_only)
    return None


def parse_prediction_listing_price(value: Any) -> Optional[int]:
    """Parse harga dari format angka, pemisah ribuan, atau singkatan juta tanpa chatbot."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, (int, float)):
        return int(value) if math.isfinite(value) and value > 0 else None

    normalized = re.sub(r"^(?:rp|idr)\s*", "", str(value).strip().casefold())
    normalized = normalized.replace(" ", "")
    multiplier = 1
    suffix_match = re.search(r"(juta|jt|million|m)$", normalized)
    if suffix_match:
        multiplier = 1_000_000
        normalized = normalized[:suffix_match.start()]
        normalized = normalized.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", normalized):
        normalized = re.sub(r"[.,]", "", normalized)
    else:
        normalized = normalized.replace(",", ".")

    try:
        amount = float(normalized) * multiplier
    except ValueError:
        return None
    if not math.isfinite(amount) or amount <= 0:
        return None
    return int(amount)


def map_component_to_tier(
    text: Any,
    comp_type: str,
    fallback_tier: Optional[float] = None
) -> int:
    """
    Memetakan teks CPU atau GPU ke tier numerik (1-10) berdasarkan game_requirements.json.
    Jika input berupa angka tier langsung, gunakan angka tersebut.
    Jika nama komponen tidak cocok persis, gunakan RapidFuzz atau fallback_tier.
    """
    if text is None:
        return int(round(fallback_tier)) if fallback_tier is not None else 1

    # Jika user mengirim angka tier langsung
    if isinstance(text, (int, float)):
        return max(1, min(10, int(round(text))))
    text_str = str(text).strip()
    if not text_str:
        if fallback_tier is not None and fallback_tier > 0:
            return max(1, min(10, int(round(fallback_tier))))
        return 2
    if text_str.isdigit():
        return max(1, min(10, int(text_str)))

    if _cpu_tier_lookup is None or _gpu_tier_lookup is None:
        _build_component_tier_lookups(get_game_requirements_data())

    normalized_text = text_str.casefold()
    if comp_type.lower() == "cpu":
        tier_lookup = _cpu_tier_lookup
        tier_names = _cpu_tier_names
        extract_components = lambda engine: engine.extract_cpus(text_str)
    elif comp_type.lower() == "gpu":
        tier_lookup = _gpu_tier_lookup
        tier_names = _gpu_tier_names
        extract_components = lambda engine: engine.extract_gpus(text_str)
    else:
        tier_lookup = {}
        tier_names = []
        extract_components = None

    exact_tier = tier_lookup.get(normalized_text)
    if exact_tier is not None:
        return max(1, min(10, int(round(exact_tier))))

    for tier_name in tier_names:
        if tier_name in normalized_text:
            return max(1, min(10, int(round(tier_lookup[tier_name]))))

    if extract_components:
        engine = get_chatbot_engine()
        extracted = extract_components(engine)
        if extracted and "tier" in extracted[0]:
            return extracted[0]["tier"]

        if tier_names:
            match = process.extractOne(
                normalized_text,
                tier_names,
                scorer=fuzz.partial_ratio,
            )
            if match and match[1] >= 65:
                return max(1, min(10, int(round(tier_lookup[match[0]]))))

    # Fallback ke fallback_tier (misalnya tier_performa laptop) atau default 2
    if fallback_tier is not None and fallback_tier > 0:
        return max(1, min(10, int(round(fallback_tier))))

    return 2


@lru_cache(maxsize=1024)
def get_cpu_tier(text: str, fallback_tier: Optional[float] = None) -> int:
    return map_component_to_tier(text, "cpu", fallback_tier)


@lru_cache(maxsize=1024)
def get_gpu_tier(text: str, fallback_tier: Optional[float] = None) -> int:
    return map_component_to_tier(text, "gpu", fallback_tier)


def _build_game_lookup(games: List[Dict[str, Any]]) -> None:
    global _game_lookup, _game_phrases
    game_lookup = {}
    for game in games:
        name = str(game.get("nama_game") or "").strip().casefold()
        if name:
            game_lookup[name] = game
        for alias in game.get("aliases", []):
            alias_key = str(alias).strip().casefold()
            if alias_key:
                game_lookup[alias_key] = game
    _game_lookup = game_lookup
    _game_phrases = sorted(game_lookup, key=len, reverse=True)


@lru_cache(maxsize=1024)
def find_game(game_name: str) -> Optional[Dict[str, Any]]:
    """
    Cari game melalui exact match, substring terpanjang, lalu RapidFuzz.
    """
    if not game_name or not str(game_name).strip():
        return None

    if _game_lookup is None or _game_phrases is None:
        _build_game_lookup(load_all_games())

    query_clean = str(game_name).strip().casefold()
    exact_match = _game_lookup.get(query_clean)
    if exact_match:
        return exact_match

    for phrase in _game_phrases:
        if re.search(r"\b" + re.escape(phrase) + r"\b", query_clean):
            return _game_lookup[phrase]

    match = process.extractOne(
        query_clean,
        _game_phrases,
        scorer=fuzz.token_sort_ratio,
    )
    if match and match[1] >= 60:
        return _game_lookup[match[0]]

    return None


find_game_data = find_game


def initialize_game_check_cache() -> None:
    """Cache spesifikasi laptop dan tier CPU/GPU saat aplikasi mulai."""
    global CACHED_LAPTOPS, CACHED_GAMES, _game_check_cache_initialized
    if _game_check_cache_initialized:
        return

    CACHED_GAMES = get_chatbot_engine().games
    _build_game_lookup(CACHED_GAMES)
    connection = get_db_connection()
    try:
        rows = connection.execute("""
            SELECT id, nama, merek, cpu, gpu, ram_gb, ssd_gb, layar_inci,
                   refresh_rate, harga_listing, harga_prediksi, skor_value,
                   tier_performa
            FROM laptops
        """).fetchall()
    finally:
        connection.close()

    laptops = []
    for row in rows:
        laptop = dict(row)
        fallback_tier = laptop["tier_performa"] or 3.0
        laptop["ram_gb"] = laptop["ram_gb"] or 8
        laptop["cpu_tier"] = get_cpu_tier(
            str(laptop["cpu"] or ""), fallback_tier
        )
        laptop["gpu_tier"] = get_gpu_tier(
            str(laptop["gpu"] or ""), fallback_tier
        )
        laptops.append(laptop)

    CACHED_LAPTOPS = laptops
    _game_check_cache_initialized = True


# =============================================================================
# 2. GET /: Merender Halaman Utama (index.html)
# =============================================================================

@main_bp.route("/", methods=["GET"])
def index():
    """Merender antarmuka web utama GamerGear."""
    return render_template("index.html")


# =============================================================================
# 3. GET /api/options: Mengembalikan Daftar Opsi Dropdown Searchable
# =============================================================================

@main_bp.route("/api/options", methods=["GET"])
def get_options():
    """
    Mengembalikan JSON berisi:
    - daftar nama game dari SQLite dan game_requirements.json
    - daftar kunci cpu_tiers dari game_requirements.json
    - daftar kunci gpu_tiers dari game_requirements.json
    - daftar unik merek dari tabel laptops di gamergear.db
    """
    try:
        data = get_game_requirements_data()
        games_list = [
            game["nama_game"]
            for game in load_all_games()
            if game.get("nama_game")
        ]
        cpu_keys = sorted(list(data.get("cpu_tiers", {}).keys()))
        gpu_keys = sorted(list(data.get("gpu_tiers", {}).keys()))

        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT DISTINCT merek
                FROM laptops
                WHERE merek IS NOT NULL AND TRIM(merek) != ''
                ORDER BY merek ASC
            """)
            merek_list = [row["merek"].strip() for row in cursor.fetchall() if row["merek"]]

        return jsonify({
            "success": True,
            "games": games_list,
            "total_games": len(games_list),
            "cpu_tiers": cpu_keys,
            "gpu_tiers": gpu_keys,
            "merek": merek_list
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Gagal mengambil opsi filter: {str(e)}"
        }), 500


# =============================================================================
# 4. POST /api/check-game: Cek Kompatibilitas Game & Rekomendasi Upgrade
# =============================================================================

@main_bp.route("/api/check-game", methods=["POST"])
def check_game_compatibility():
    """
    Menerima JSON: {"cpu": "...", "gpu": "...", "ram_gb": 8, "game": "..."}
    Memeriksa kompatibilitas spesifikasi terhadap syarat minimum & rekomendasi game.
    Jika status 'Tidak Kompatibel' atau 'Minimum', memberikan rekomendasi hingga 6 laptop
    yang memenuhi syarat spesifikasi game.
    """
    started_at = time.perf_counter()

    def response_with_elapsed(payload: Dict[str, Any], status_code: int):
        payload["elapsed_ms"] = round((time.perf_counter() - started_at) * 1000, 3)
        return jsonify(payload), status_code

    try:
        data = request.get_json(silent=True) or request.form.to_dict()
        if not isinstance(data, dict) or not data:
            return response_with_elapsed({
                "success": False,
                "error": "Body request tidak boleh kosong. Kirimkan JSON dengan field 'game', 'cpu', 'gpu', dan 'ram_gb'."
            }, 400)

        game_name = data.get("game")
        if not game_name or not str(game_name).strip():
            return response_with_elapsed({
                "success": False,
                "error": "Field 'game' wajib diisi."
            }, 400)

        # Cari data game di knowledge base
        game_data = find_game(str(game_name).strip())
        if not game_data:
            return response_with_elapsed({
                "success": False,
                "error": f"Game '{game_name}' tidak ditemukan di basis data kami."
            }, 404)

        # Parsing RAM input
        raw_ram = data.get("ram_gb")
        user_ram = 8
        if raw_ram is not None:
            try:
                digits = re.sub(r"\D", "", str(raw_ram))
                if digits:
                    user_ram = int(digits)
            except Exception:
                user_ram = 8

        # Petakan CPU dan GPU user ke tier
        user_cpu_text = str(data.get("cpu", "")).strip()
        user_gpu_text = str(data.get("gpu", "")).strip()

        user_cpu_tier = get_cpu_tier(user_cpu_text)
        user_gpu_tier = get_gpu_tier(user_gpu_text)

        # Ambil syarat spesifikasi game
        min_cpu = game_data.get("min_cpu_tier", 2)
        min_gpu = game_data.get("min_gpu_tier", 3)
        min_ram = game_data.get("min_ram_gb", 8)

        rec_cpu = game_data.get("rec_cpu_tier", 4)
        rec_gpu = game_data.get("rec_gpu_tier", 5)
        rec_ram = game_data.get("rec_ram_gb", 16)

        # Evaluasi per komponen
        def evaluate_component(user_val: int, min_val: int, rec_val: int) -> str:
            if user_val >= rec_val:
                return "Rekomendasi"
            elif user_val >= min_val:
                return "Minimum"
            return "Tidak Kompatibel"

        status_cpu = evaluate_component(user_cpu_tier, min_cpu, rec_cpu)
        status_gpu = evaluate_component(user_gpu_tier, min_gpu, rec_gpu)
        status_ram = evaluate_component(user_ram, min_ram, rec_ram)

        # Evaluasi status keseluruhan
        if status_cpu == "Rekomendasi" and status_gpu == "Rekomendasi" and status_ram == "Rekomendasi":
            status_keseluruhan = "Rekomendasi"
            estimasi_performa = "1080p High/Ultra 60+ FPS"
        elif status_cpu != "Tidak Kompatibel" and status_gpu != "Tidak Kompatibel" and status_ram != "Tidak Kompatibel":
            status_keseluruhan = "Minimum"
            estimasi_performa = "1080p Low-Medium 30-45 FPS"
        else:
            status_keseluruhan = "Tidak Kompatibel"
            estimasi_performa = "Lag Berat / Tidak Disarankan"

        # Rekomendasi Laptop jika status "Tidak Kompatibel" atau "Minimum"
        rekomendasi_laptop = []
        if status_keseluruhan in ["Tidak Kompatibel", "Minimum"]:
            if not _game_check_cache_initialized:
                initialize_game_check_cache()

            kandidat_laptop = [
                laptop for laptop in CACHED_LAPTOPS
                if laptop["ram_gb"] >= min_ram
                and laptop["cpu_tier"] >= min_cpu
                and laptop["gpu_tier"] >= min_gpu
            ]
            laptop_rekomendasi = []
            for laptop in kandidat_laptop:
                is_rec = (
                    laptop["ram_gb"] >= rec_ram
                    and laptop["cpu_tier"] >= rec_cpu
                    and laptop["gpu_tier"] >= rec_gpu
                )
                laptop_rekomendasi.append({
                    "id": laptop["id"],
                    "nama": (laptop["nama"] or "").strip(),
                    "merek": laptop["merek"],
                    "cpu": laptop["cpu"],
                    "gpu": laptop["gpu"],
                    "ram_gb": laptop["ram_gb"],
                    "ssd_gb": laptop["ssd_gb"],
                    "harga_listing": laptop["harga_listing"],
                    "harga_listing_formatted": format_rupiah(laptop["harga_listing"]),
                    "skor_value": round(laptop["skor_value"] or 0.0, 4),
                    "performa_game": (
                        "Lancar High/Ultra (Rekomendasi)"
                        if is_rec
                        else "Bisa Jalan Low-Medium (Minimum)"
                    ),
                    "is_rec": is_rec,
                })

            # Prioritaskan yang lolos rec_* (True) lalu skor_value tertinggi
            laptop_rekomendasi.sort(
                key=lambda x: (1 if x["is_rec"] else 0, x["skor_value"]),
                reverse=True
            )

            # Batasi maksimal 6 laptop rekomendasi
            rekomendasi_laptop = laptop_rekomendasi[:6]

        return response_with_elapsed({
            "success": True,
            "game": {
                "nama_game": game_data.get("nama_game"),
                "kategori": game_data.get("kategori", "Gaming"),
                "storage_gb": game_data.get("storage_gb", 50),
                "requirements": {
                    "min_cpu": game_data.get("min_cpu"),
                    "min_gpu": game_data.get("min_gpu"),
                    "rec_cpu": game_data.get("rec_cpu"),
                    "rec_gpu": game_data.get("rec_gpu"),
                    "storage_gb": game_data.get("storage_gb", 50),
                    "min_cpu_tier": min_cpu,
                    "min_gpu_tier": min_gpu,
                    "min_ram_gb": min_ram,
                    "rec_cpu_tier": rec_cpu,
                    "rec_gpu_tier": rec_gpu,
                    "rec_ram_gb": rec_ram,
                }
            },
            "user_specs": {
                "cpu": user_cpu_text or "Tidak disebutkan",
                "cpu_tier": user_cpu_tier,
                "gpu": user_gpu_text or "Tidak disebutkan",
                "gpu_tier": user_gpu_tier,
                "ram_gb": user_ram
            },
            "status": status_keseluruhan,
            "status_keseluruhan": status_keseluruhan,
            "estimasi_performa": estimasi_performa,
            "komponen": {
                "cpu": {
                    "user_tier": user_cpu_tier,
                    "min_tier": min_cpu,
                    "rec_tier": rec_cpu,
                    "status": status_cpu
                },
                "gpu": {
                    "user_tier": user_gpu_tier,
                    "min_tier": min_gpu,
                    "rec_tier": rec_gpu,
                    "status": status_gpu
                },
                "ram": {
                    "user_ram_gb": user_ram,
                    "min_ram_gb": min_ram,
                    "rec_ram_gb": rec_ram,
                    "status": status_ram
                }
            },
            "rekomendasi_laptop": rekomendasi_laptop
        }, 200)

    except Exception as e:
        return response_with_elapsed({
            "success": False,
            "error": f"Gagal mengecek kompatibilitas game: {str(e)}"
        }, 500)


# =============================================================================
# 5. POST /api/predict: Estimasi Harga Wajar Laptop Gaming (ML Model)
# =============================================================================

@main_bp.route("/api/predict", methods=["POST"])
def predict_price():
    """
    Memprediksi harga wajar laptop dari spesifikasi yang dikirim pengguna.
    Kembalikan harga_prediksi, selisih harga, dan status kelayakan harga ('Worth It', 'Harga Wajar', 'Overpriced').
    """
    started_at = time.perf_counter()
    try:
        data = request.get_json(silent=True) or request.form.to_dict()
        if not data:
            return jsonify({
                "success": False,
                "error": "Body request tidak boleh kosong. Kirimkan data JSON atau Form."
            }), 400

        cpu_name = str(data.get("cpu") or "").strip()
        gpu_name = str(data.get("gpu") or "").strip()
        try:
            ram_value = float(data.get("ram_gb", 0))
            ssd_value = float(data.get("ssd_gb", 0))
            layar_inci = float(data.get("layar_inci", 0))
            refresh_value = float(data.get("refresh_rate", 0))
        except (ValueError, TypeError) as e:
            return jsonify({
                "success": False,
                "error": f"Format spesifikasi numerik tidak valid: {e}"
            }), 400

        numeric_values = (ram_value, ssd_value, layar_inci, refresh_value)
        if not all(math.isfinite(value) for value in numeric_values):
            return jsonify({
                "success": False,
                "error": "Semua spesifikasi numerik harus berupa angka yang valid."
            }), 400
        if (
            ram_value <= 0
            or ssd_value <= 0
            or layar_inci <= 0
            or refresh_value <= 0
            or not ram_value.is_integer()
            or not ssd_value.is_integer()
            or not refresh_value.is_integer()
        ):
            return jsonify({
                "success": False,
                "error": "RAM, SSD, dan Refresh Rate harus bilangan bulat positif; ukuran layar harus lebih besar dari 0."
            }), 400

        ram_gb = int(ram_value)
        ssd_gb = int(ssd_value)
        refresh_rate = int(refresh_value)
        tier_performa_raw = data.get("tier_performa")
        if tier_performa_raw is not None and str(tier_performa_raw).strip() != "":
            try:
                tier_performa = float(tier_performa_raw)
            except (ValueError, TypeError) as e:
                return jsonify({
                    "success": False,
                    "error": f"Format tier_performa tidak valid: {e}"
                }), 400
            if not math.isfinite(tier_performa) or tier_performa <= 0:
                return jsonify({
                    "success": False,
                    "error": "tier_performa harus berupa angka positif yang valid."
                }), 400
        else:
            c_tier = map_component_to_tier(cpu_name, "cpu") if cpu_name else 3
            g_tier = map_component_to_tier(gpu_name, "gpu") if gpu_name else 3
            tier_performa = round((c_tier + g_tier) / 2.0, 1)

        model = get_price_model()
        features = getattr(
            model,
            "feature_names_in_",
            ["ram_gb", "ssd_gb", "layar_inci", "refresh_rate", "tier_performa"]
        )

        parsed_input = {
            "cpu": cpu_name,
            "gpu": gpu_name,
            "ram_gb": ram_gb,
            "ssd_gb": ssd_gb,
            "layar_inci": layar_inci,
            "refresh_rate": refresh_rate,
            "harga_listing": parse_prediction_listing_price(data.get("harga_listing")),
            "tier_performa": tier_performa
        }
        model_features = {
            "ram_gb": ram_gb,
            "ssd_gb": ssd_gb,
            "layar_inci": layar_inci,
            "refresh_rate": refresh_rate,
            "tier_performa": tier_performa,
        }
        feature_names = [str(name) for name in features]
        missing_features = [name for name in feature_names if name not in model_features]
        if missing_features:
            raise ValueError(f"Fitur model tidak didukung: {', '.join(missing_features)}")

        predicted_raw = predict_single_row(model, model_features)
        harga_prediksi = int(round(predicted_raw))

        # Analisis Kelayakan Harga (Worth It, Harga Wajar, Overpriced)
        skor_value = None
        status_kelayakan = None
        selisih_harga = None

        harga_listing = parsed_input["harga_listing"]

        if harga_listing and harga_prediksi > 0:
            selisih_harga = harga_prediksi - harga_listing
            skor_value = round(selisih_harga / harga_prediksi, 4)

            if skor_value > 0.05:
                status_kelayakan = "Worth It"
            elif skor_value >= -0.05:
                status_kelayakan = "Harga Wajar"
            else:
                status_kelayakan = "Overpriced"

        elapsed_ms = round((time.perf_counter() - started_at) * 1000, 3)
        return jsonify({
            "success": True,
            "harga_prediksi": harga_prediksi,
            "harga_prediksi_formatted": format_rupiah(harga_prediksi),
            "harga_listing": harga_listing,
            "harga_listing_formatted": format_rupiah(harga_listing) if harga_listing else None,
            "selisih_harga": selisih_harga,
            "selisih_harga_formatted": format_rupiah(abs(selisih_harga)) if selisih_harga is not None else None,
            "status_kelayakan": status_kelayakan,
            "skor_value": skor_value,
            "status_value": status_kelayakan,
            "features_used": {
                "ram_gb": ram_gb,
                "ssd_gb": ssd_gb,
                "layar_inci": layar_inci,
                "refresh_rate": refresh_rate,
                "tier_performa": tier_performa
            },
            "parsed_input": parsed_input,
            "elapsed_ms": elapsed_ms
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Terjadi kesalahan saat memproses estimasi harga: {str(e)}"
        }), 500


# =============================================================================
# 6. GET /api/recommend: Rekomendasi Laptop dengan Filter Opsional
# =============================================================================

@main_bp.route("/api/recommend", methods=["GET"])
def recommend_laptops():
    """
    Rekomendasi laptop dengan query parameter opsional:
    - budget: batas harga maksimal (cth: 15000000 atau 15jt)
    - merek: filter merek tertentu (cth: ASUS, Acer, Lenovo)
    - min_ram: minimal RAM GB (cth: 16)
    - search: pencarian nama, cpu, gpu
    - sort: skor_tertinggi (default), termurah, termahal
    - page: nomor halaman (default 1)
    - limit: jumlah data per halaman (maksimal 12)
    """
    try:
        budget_raw = request.args.get("budget")
        budget = None
        if budget_raw is not None and str(budget_raw).strip() != "":
            budget = parse_budget_input(budget_raw)
            if budget is None or budget <= 0:
                return jsonify({
                    "success": False,
                    "error": "Format parameter 'budget' tidak valid. Contoh: 15000000 atau 15jt."
                }), 400

        merek = request.args.get("merek")
        min_ram_raw = request.args.get("min_ram")
        min_ram = None
        if min_ram_raw:
            try:
                min_ram = int(re.sub(r"\D", "", str(min_ram_raw)))
            except Exception:
                min_ram = None

        search = request.args.get("search")
        sort_by = request.args.get("sort", "skor_tertinggi").lower()
        limit = request.args.get("limit", default=12, type=int)
        limit = max(1, min(limit, 12))
        page = request.args.get("page", default=1, type=int)
        page = max(1, page)

        # Bangun query dinamis
        query_conditions = ["1=1"]
        query_params = []

        if budget is not None:
            query_conditions.append("harga_listing <= ?")
            query_params.append(budget)

        if merek and str(merek).strip():
            query_conditions.append("LOWER(merek) = ?")
            query_params.append(str(merek).strip().lower())

        if min_ram is not None and min_ram > 0:
            query_conditions.append("ram_gb >= ?")
            query_params.append(min_ram)

        if search and str(search).strip():
            search_pattern = f"%{str(search).strip()}%"
            query_conditions.append("(nama LIKE ? OR cpu LIKE ? OR gpu LIKE ?)")
            query_params.extend([search_pattern, search_pattern, search_pattern])

        where_clause = " AND ".join(query_conditions)

        # Pengurutan
        if sort_by == "termurah":
            order_clause = "harga_listing ASC, id ASC"
        elif sort_by == "termahal":
            order_clause = "harga_listing DESC, id ASC"
        else:  # skor_tertinggi (default)
            order_clause = (
                "(COALESCE(skor_value, 0) + COALESCE(tier_performa, 0)) DESC, "
                "harga_listing ASC, id ASC"
            )

        count_sql = f"SELECT COUNT(*) FROM laptops WHERE {where_clause}"
        sql = f"""
            SELECT id, nama, merek, cpu, gpu, ram_gb, ssd_gb, layar_inci,
                   refresh_rate, harga_listing, harga_prediksi, skor_value, tier_performa,
                   (COALESCE(skor_value, 0) + COALESCE(tier_performa, 0)) AS skor_gabungan
            FROM laptops
            WHERE {where_clause}
            ORDER BY {order_clause}
            LIMIT ?
            OFFSET ?
        """

        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(count_sql, query_params)
            total = cursor.fetchone()[0]
            is_alternative = total == 0 and budget is not None

            if is_alternative:
                # Jika budget tidak mendapatkan hasil, tampilkan hingga 3 laptop termurah.
                cursor.execute("""
                    SELECT COUNT(*) FROM laptops
                """)
                total = min(3, cursor.fetchone()[0])

            total_pages = (total + limit - 1) // limit
            page = min(page, max(total_pages, 1))
            offset = (page - 1) * limit

            if is_alternative:
                cursor.execute("""
                    SELECT id, nama, merek, cpu, gpu, ram_gb, ssd_gb, layar_inci,
                           refresh_rate, harga_listing, harga_prediksi, skor_value, tier_performa,
                           (COALESCE(skor_value, 0) + COALESCE(tier_performa, 0)) AS skor_gabungan
                    FROM laptops
                    ORDER BY harga_listing ASC
                    LIMIT ? OFFSET ?
                """, (min(3, limit), offset))
                rows = cursor.fetchall()
            else:
                cursor.execute(sql, [*query_params, limit, offset])
                rows = cursor.fetchall()

        laptops_data = []
        for r in rows:
            laptops_data.append({
                "id": r["id"],
                "nama": r["nama"].strip(),
                "merek": r["merek"],
                "cpu": r["cpu"],
                "gpu": r["gpu"],
                "ram_gb": r["ram_gb"],
                "ssd_gb": r["ssd_gb"],
                "layar_inci": r["layar_inci"],
                "refresh_rate": r["refresh_rate"],
                "harga_listing": r["harga_listing"],
                "harga_listing_formatted": format_rupiah(r["harga_listing"]),
                "harga_prediksi": r["harga_prediksi"],
                "harga_prediksi_formatted": format_rupiah(r["harga_prediksi"]) if r["harga_prediksi"] else None,
                "skor_value": round(r["skor_value"], 4) if r["skor_value"] is not None else None,
                "tier_performa": r["tier_performa"],
                "skor_gabungan": round(r["skor_gabungan"], 4) if r["skor_gabungan"] is not None else None,
            })

        message = (
            f"Ditemukan {total} laptop."
            if not is_alternative
            else f"Tidak ada laptop yang sesuai dengan budget {format_rupiah(budget)}. "
                 f"Menampilkan {total} laptop termurah sebagai alternatif."
        )

        return jsonify({
            "success": True,
            "budget": budget,
            "budget_formatted": format_rupiah(budget) if budget else None,
            "is_alternative": is_alternative,
            "message": message,
            "total": total,
            "page": page,
            "per_page": limit,
            "total_pages": total_pages,
            "data": laptops_data
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Gagal mengambil rekomendasi laptop: {str(e)}"
        }), 500


# =============================================================================
# 7. GET /api/sentiment: Analisis Sentimen Ulasan Aspek
# =============================================================================

def aggregate_sentiment_rows(stats_rows: List[sqlite3.Row]) -> Dict[str, Any]:
    """Helper untuk merangkum hasil query agregasi sentimen."""
    summary = {"positif": 0, "netral": 0, "negatif": 0}
    aspek_map = {}
    total_reviews = 0
    total_score_sum = 0.0

    for r in stats_rows:
        lbl = str(r["label_sentimen"]).lower()
        cnt = r["count"]
        aspek = r["aspek"]
        avg_skor = r["avg_score"] or 0.0

        if lbl in summary:
            summary[lbl] += cnt
        total_reviews += cnt
        total_score_sum += (avg_skor * cnt)

        if aspek not in aspek_map:
            aspek_map[aspek] = {"positif": 0, "netral": 0, "negatif": 0, "total": 0}
        if lbl in aspek_map[aspek]:
            aspek_map[aspek][lbl] += cnt
        aspek_map[aspek]["total"] += cnt

    persentase = {
        k: round((v / total_reviews * 100), 2) if total_reviews > 0 else 0.0
        for k, v in summary.items()
    }
    skor_rata_rata = round(total_score_sum / total_reviews, 4) if total_reviews > 0 else 0.0

    return {
        "total_ulasan": total_reviews,
        "ringkasan_sentimen": summary,
        "persentase": persentase,
        "skor_rata_rata": skor_rata_rata,
        "aspek": [{"nama_aspek": k, **v} for k, v in aspek_map.items()]
    }


SERIES_FAMILY_BY_KEYWORD = {
    "loq": "loq",
    "legion": "legion",
    "rog": "rog",
    "strix": "rog",
    "zephyrus": "rog",
    "tuf": "tuf",
    "nitro": "nitro",
    "predator": "predator",
    "helios": "predator",
    "aspire": "aspire",
    "victus": "victus",
    "omen": "omen",
    "katana": "katana",
    "cyborg": "cyborg",
    "thin": "thin",
    "bravo": "bravo",
    "gf63": "gf63",
    "pongo": "pongo",
}

SERIES_KEYWORD_STOPWORDS = {
    word for keyword in SERIES_FAMILY_BY_KEYWORD for word in keyword.split()
}
BRAND_STOPWORDS = {
    "asus", "lenovo", "acer", "hp", "msi", "axioo", "razer", "dell",
    "alienware", "gigabyte", "infinix", "tecno", "avita", "chuwi", "huawei",
    "honor", "samsung", "microsoft", "apple", "xiaomi", "hasee", "advan",
}
COMPLAINT_STOPWORDS = {
    "tidak", "bisa", "ada", "yang", "buat", "beli", "kalau", "kalo", "sama",
    "sudah", "udah", "masih", "tapi", "cuma", "cuman", "aja", "bang", "min",
    "mau", "punya", "pakai", "pake", "lebih", "baik", "banget", "untuk", "dari",
    "dengan", "juga", "atau", "ini", "itu", "saya", "aku", "nya", "di", "ke",
    "yg", "ga", "gak", "gk", "ngga", "nggak", "gaming", "laptop", "program",
    "dan", "kami", "kita", "jadi", "karena", "sangat", "kurang", "belum",
    "enggak", "dong", "deh", "ya", "nih", "the", "of", "pas", "sih", "bagus",
    "komentar", "ulasan",
}
PRIORITY_COMPLAINT_KEYWORDS = {
    "panas", "overheat", "kipas", "berisik", "baterai", "batere", "batre",
    "boros", "layar", "bleeding", "wifi", "driver", "motherboard", "mobo",
    "matot", "engsel", "lag", "stutter", "mahal", "berat", "charger", "suhu",
    "keyboard", "speaker",
}
COMPLAINT_INDICATORS = {
    "panas", "overheat", "kipas", "berisik", "boros", "bleeding", "rusak",
    "mati", "matot", "error", "lag", "stutter", "mahal", "drop", "crash",
    "masalah", "susah", "sulit", "patah", "hang", "noise", "berhenti", "habis",
    "flicker", "kedip", "bermasalah", "putus", "disconnect", "lambat", "lemot",
    "short", "charging", "charge", "tahan",
}
GENERAL_QUESTION_RE = re.compile(
    r"\?|\b(?:apakah|bagaimana|gimana|pilih|mana|mohon pencerahan|"
    r"rekomendasi|menurut|ada yang|cara)\b",
    re.IGNORECASE,
)


def contains_series_keyword(text: str, keyword: str) -> bool:
    """Cocokkan kata/frasal seri utuh, bukan potongan kata."""
    normalized_text = re.sub(r"\s+", " ", str(text or "").casefold())
    normalized_keyword = re.sub(r"\s+", " ", str(keyword or "").casefold()).strip()
    if not normalized_keyword:
        return False
    pattern = r"\b" + re.escape(normalized_keyword) + r"\b"
    return re.search(pattern, normalized_text) is not None


def series_families_in_text(text: str) -> Set[str]:
    return {
        family for keyword, family in SERIES_FAMILY_BY_KEYWORD.items()
        if contains_series_keyword(text, keyword)
    }


def extract_series_keywords(nama: str, merek: str) -> List[str]:
    """Petakan nama produk hanya ke kata kunci seri spesifik yang didukung."""
    normalized_name = re.sub(r"\s+", " ", str(nama or "").casefold())

    specific_groups = [
        (("loq",), ["loq"]),
        (("legion",), ["legion"]),
        (("rog", "strix", "zephyrus"), ["rog", "strix", "zephyrus"]),
        (("tuf",), ["tuf"]),
        (("nitro",), ["nitro"]),
        (("predator", "helios"), ["predator", "helios"]),
        (("aspire",), ["aspire"]),
        (("victus",), ["victus"]),
        (("omen",), ["omen"]),
        (("pongo",), ["pongo"]),
    ]
    for triggers, keywords in specific_groups:
        if any(contains_series_keyword(normalized_name, trigger) for trigger in triggers):
            return keywords

    msi_series = ("katana", "cyborg", "thin", "bravo", "gf63")
    matched_msi_series = [
        keyword for keyword in msi_series
        if contains_series_keyword(normalized_name, keyword)
    ]
    return matched_msi_series


def build_complaint_summary(review_rows: List[sqlite3.Row], laptop_info: Dict[str, Any],
                            matched_series: Optional[str],
                            is_global_fallback: bool,
                            series_keywords: List[str],
                            direct_review_ids: Set[int],
                            brand_stopwords: Set[str],
                            all_series_stopwords: Set[str]) -> Dict[str, Any]:
    """Bangun ringkasan isu dari hasil sentimen yang sudah tersedia."""
    reviews = {}
    aspect_reviews = defaultdict(set)
    aspect_sentiment_reviews = defaultdict(set)

    for row in review_rows:
        review_id = row["review_id"]
        reviews.setdefault(review_id, {
            "teks_asli": row["teks_asli"] or "",
            "teks_bersih": row["teks_bersih"] or "",
            "sumber": row["sumber"] or "Sumber tidak diketahui",
        })
        aspect = row["aspek"] or "umum"
        sentiment = str(row["label_sentimen"] or "").strip().lower()
        if sentiment not in {"positif", "netral", "negatif"}:
            continue
        aspect_sentiment_reviews[(aspect, sentiment)].add(review_id)
        if sentiment == "negatif":
            aspect_reviews[aspect].add(review_id)

    sentiment_by_aspect = defaultdict(lambda: {"positif": 0, "netral": 0, "negatif": 0})
    for (aspect, sentiment), review_ids in aspect_sentiment_reviews.items():
        sentiment_by_aspect[aspect][sentiment] = len(review_ids)

    total_negative_aspect_reviews = sum(len(ids) for ids in aspect_reviews.values())
    top_issues = []
    for aspect, review_ids in sorted(
        aspect_reviews.items(), key=lambda item: (-len(item[1]), item[0].lower())
    )[:3]:
        top_issues.append({
            "aspek": aspect,
            "jumlah": len(review_ids),
            "persentase": round(len(review_ids) / total_negative_aspect_reviews * 100, 2)
            if total_negative_aspect_reviews else 0,
        })

    excluded_names = set(re.findall(r"[a-z0-9]+", str(laptop_info.get("merek") or "").lower()))
    excluded_names.update(re.findall(r"[a-z0-9]+", str(laptop_info.get("nama") or "").lower()))
    if matched_series:
        excluded_names.update(re.findall(r"[a-z0-9]+", matched_series.lower()))
    excluded_names.update(BRAND_STOPWORDS)
    excluded_names.update(brand_stopwords)
    excluded_names.update(SERIES_KEYWORD_STOPWORDS)
    excluded_names.update(all_series_stopwords)
    excluded_names.update(COMPLAINT_STOPWORDS)

    negative_reviews = {
        review_id: review for review_id, review in reviews.items()
        if any(review_id in ids for ids in aspect_reviews.values())
    }
    keyword_counts = Counter()
    for review in negative_reviews.values():
        words = re.findall(r"[a-zA-ZÀ-ÿ0-9]+", review["teks_bersih"].lower())
        keyword_counts.update(
            word for word in words if len(word) > 2 and word not in excluded_names
        )
    complaint_keywords = [
        word for word, _ in sorted(
            keyword_counts.items(),
            key=lambda item: (
                item[0] not in PRIORITY_COMPLAINT_KEYWORDS,
                -item[1],
                item[0],
            ),
        )[:5]
    ]

    examples = []
    seen_quotes = set()
    target_families = {
        SERIES_FAMILY_BY_KEYWORD[keyword]
        for keyword in series_keywords
        if keyword in SERIES_FAMILY_BY_KEYWORD
    }
    informative_reviews = []
    for review_id, review in negative_reviews.items():
        quote = " ".join(review["teks_asli"].split())
        quote_series_keywords = [
            keyword for keyword in series_keywords
            if contains_series_keyword(quote, keyword)
        ]
        is_direct_review = review_id in direct_review_ids
        if not is_direct_review and not quote_series_keywords:
            continue

        mentioned_families = series_families_in_text(quote)
        other_families = mentioned_families - target_families
        if len(other_families) > 1:
            continue
        if GENERAL_QUESTION_RE.search(quote) and not any(
            contains_series_keyword(quote, indicator)
            for indicator in COMPLAINT_INDICATORS
        ):
            continue
        informative_reviews.append((
            not bool(quote_series_keywords),
            len(other_families),
            -len(quote),
            review_id,
            review,
            quote,
        ))

    informative_reviews.sort(key=lambda item: item[:4])
    if not is_global_fallback:
        for _, _, _, _, review, quote in informative_reviews:
            normalized_quote = quote.casefold()
            if len(quote) <= 25 or normalized_quote in seen_quotes:
                continue
            seen_quotes.add(normalized_quote)
            examples.append({"teks_asli": quote, "sumber": review["sumber"]})
            if len(examples) == 3:
                break

    total_reviews = len(reviews)
    review_scope = (
        "ulasan pasar global" if is_global_fallback
        else f"ulasan seri {matched_series or laptop_info.get('nama')}"
    )
    if top_issues:
        issue_descriptions = [
            f"{'keluhan umum' if issue['aspek'].lower() == 'umum' else issue['aspek']} "
            f"({round(issue['persentase'])}%)"
            for issue in top_issues[:2]
        ]
        issue_text = " dan ".join(issue_descriptions)
        keyword_text = ", ".join(complaint_keywords)
        summary = (
            f"Dari {total_reviews} {review_scope}, "
            f"keluhan terbanyak berfokus pada aspek {issue_text}"
            f"{', dengan sorotan utama terkait ' + keyword_text if keyword_text else ''}."
        )
    else:
        summary = (
            f"Dari {total_reviews} {review_scope}, "
            "belum ditemukan pola keluhan negatif yang dominan."
        )

    return {
        "total_ulasan": total_reviews,
        "sentiment_by_aspect": [
            {"aspek": aspect, **counts}
            for aspect, counts in sorted(
                sentiment_by_aspect.items(),
                key=lambda item: -sum(item[1].values())
            )
        ],
        "rangkuman_isu": summary,
        "top_isu": top_issues,
        "kata_kunci_keluhan": complaint_keywords,
        "contoh_keluhan": examples,
    }


@main_bp.route("/api/sentiment/overview", methods=["GET"])
@main_bp.route("/api/sentiment/all", methods=["GET"])
def get_sentiment_overview():
    """
    Mengambil ringkasan agregasi sentimen keseluruhan ulasan pasar dari tabel sentiment_results.
    """
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT s.aspek, s.label_sentimen, COUNT(*) as count, AVG(s.skor) as avg_score
                FROM sentiment_results s
                JOIN reviews r ON s.review_id = r.id
                GROUP BY s.aspek, s.label_sentimen
            """)
            stats_rows = cursor.fetchall()

        result = aggregate_sentiment_rows(stats_rows)
        return jsonify({
            "success": True,
            "is_global_fallback": False,
            **result
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Gagal mengambil ringkasan sentimen: {str(e)}"
        }), 500


@main_bp.route("/api/sentiment/<int:produk_id>", methods=["GET"])
def get_sentiment_product(produk_id: int):
    """
    Mengambil sentimen untuk produk laptop dan ulasan yang menyebut seri laptopnya.
    Jika produk_id tidak ditemukan di database -> 404.
    Jika tidak ada ulasan yang tertaut atau menyebut kata kunci seri, gunakan fallback
    data sentimen keseluruhan pasar dengan flag "is_global_fallback": true.
    """
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()

            # Verifikasi keberadaan produk laptop
            cursor.execute("SELECT id, nama, merek FROM laptops WHERE id = ?", (produk_id,))
            laptop_row = cursor.fetchone()
            if not laptop_row:
                return jsonify({
                    "success": False,
                    "error": f"Produk laptop dengan ID {produk_id} tidak ditemukan."
                }), 404

            laptop_info = {
                "id": laptop_row["id"],
                "nama": laptop_row["nama"].strip(),
                "merek": laptop_row["merek"]
            }

            series_keywords = extract_series_keywords(laptop_info["nama"], laptop_info["merek"])
            cursor.execute("""
                SELECT r.id AS review_id, r.produk_id, r.teks_asli, r.teks_bersih, r.sumber,
                       s.aspek, s.label_sentimen, s.skor
                FROM sentiment_results s
                JOIN reviews r ON s.review_id = r.id
            """)
            candidate_rows = cursor.fetchall()

            direct_review_ids = {
                row["review_id"] for row in candidate_rows
                if row["produk_id"] == produk_id
            }
            series_matches_by_review = {}
            for row in candidate_rows:
                review_id = row["review_id"]
                if review_id not in series_matches_by_review:
                    series_matches_by_review[review_id] = {
                        keyword for keyword in series_keywords
                        if contains_series_keyword(row["teks_asli"], keyword)
                        or contains_series_keyword(row["teks_bersih"], keyword)
                    }

            series_review_ids = {
                review_id for review_id, matches in series_matches_by_review.items()
                if matches
            }
            specific_review_ids = direct_review_ids | series_review_ids
            is_global_fallback = not specific_review_ids
            review_rows = (
                candidate_rows if is_global_fallback
                else [
                    row for row in candidate_rows
                    if row["review_id"] in specific_review_ids
                ]
            )
            matched_series = next(
                (
                    keyword for keyword in series_keywords
                    if any(keyword in matches for matches in series_matches_by_review.values())
                ),
                series_keywords[0] if specific_review_ids and series_keywords else None,
            )

            cursor.execute("SELECT nama, merek FROM laptops")
            catalog_laptops = cursor.fetchall()
            brand_stopwords = set(BRAND_STOPWORDS)
            all_series_stopwords = set(SERIES_KEYWORD_STOPWORDS)
            for catalog_laptop in catalog_laptops:
                brand_stopwords.update(
                    re.findall(r"[a-z0-9]+", str(catalog_laptop["merek"] or "").casefold())
                )
                all_series_stopwords.update(
                    re.findall(r"[a-z]+", str(catalog_laptop["nama"] or "").casefold())
                )
                all_series_stopwords.update(extract_series_keywords(
                    catalog_laptop["nama"], catalog_laptop["merek"]
                ))

            cursor.execute("""
                SELECT label, jumlah_ulasan
                FROM complaint_clusters
                ORDER BY cluster_no ASC
            """)
            issue_rows = cursor.fetchall()

        stats_by_aspect_sentiment = defaultdict(lambda: {"count": 0, "score_sum": 0.0})
        for row in review_rows:
            key = (row["aspek"], str(row["label_sentimen"] or "").lower())
            stats_by_aspect_sentiment[key]["count"] += 1
            stats_by_aspect_sentiment[key]["score_sum"] += row["skor"] or 0.0
        stats_rows = [
            {
                "aspek": aspect,
                "label_sentimen": sentiment,
                "count": values["count"],
                "avg_score": values["score_sum"] / values["count"],
            }
            for (aspect, sentiment), values in stats_by_aspect_sentiment.items()
        ]
        result = aggregate_sentiment_rows(stats_rows)
        complaints = build_complaint_summary(
            review_rows,
            laptop_info,
            matched_series,
            is_global_fallback,
            series_keywords,
            direct_review_ids,
            brand_stopwords,
            all_series_stopwords,
        )
        result["total_ulasan"] = complaints["total_ulasan"]
        issue_label_map = {
            "Isu Mati Total & Mobo": "Laptop mati total",
            "Daya & Pengisian Baterai": "Baterai cepat habis atau sulit diisi",
            "Kerusakan Fisik & Build Quality": "Bodi atau komponen mudah rusak",
            "Suhu Panas & Kipas (Thermals)": "Laptop cepat panas atau kipas berisik",
        }
        issue_tags = [
            {
                "label": issue_label_map.get(row["label"], "Isu lain pada laptop"),
                "jumlah_ulasan": row["jumlah_ulasan"],
            }
            for row in issue_rows
        ]

        return jsonify({
            "success": True,
            "produk_id": produk_id,
            "laptop": laptop_info,
            "is_global_fallback": is_global_fallback,
            "issue_tags_are_global": True,
            "issue_tags": issue_tags,
            "matched_series": matched_series,
            **complaints,
            **result
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Gagal mengambil sentimen produk: {str(e)}"
        }), 500


# =============================================================================
# 8. GET /api/clusters: Visualisasi Klaster Keluhan Pengguna
# =============================================================================

@main_bp.route("/api/clusters", methods=["GET"])
def get_complaint_clusters():
    """Mengambil semua baris dari tabel complaint_clusters untuk visualisasi grafik keluhan pengguna."""
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT cluster_no, label, kata_kunci, jumlah_ulasan
                FROM complaint_clusters
                ORDER BY cluster_no ASC
            """)
            rows = cursor.fetchall()

        clusters_data = []
        for r in rows:
            clusters_data.append({
                "cluster_no": r["cluster_no"],
                "label": r["label"],
                "kata_kunci": [k.strip() for k in str(r["kata_kunci"]).split(",") if k.strip()],
                "kata_kunci_str": r["kata_kunci"],
                "jumlah_ulasan": r["jumlah_ulasan"]
            })

        return jsonify({
            "success": True,
            "total_klaster": len(clusters_data),
            "data": clusters_data
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Gagal mengambil data klaster keluhan: {str(e)}"
        }), 500


# =============================================================================
# 9. GET /api/compare: Perbandingan Antar Laptop
# =============================================================================

@main_bp.route("/api/compare", methods=["GET"])
def compare_laptops():
    """
    Endpoint perbandingan laptop berdasarkan daftar ID.
    Contoh: /api/compare?ids=1,2 atau /api/compare?ids=1,2,3
    """
    ids_param = request.args.get("ids")
    if not ids_param:
        return jsonify({
            "success": False,
            "error": "Parameter query 'ids' wajib diisi (minimal 2 ID dipisahkan koma). Contoh: /api/compare?ids=1,2"
        }), 400

    try:
        id_list = [int(i.strip()) for i in ids_param.split(",") if i.strip()]
    except ValueError:
        return jsonify({
            "success": False,
            "error": "Format parameter 'ids' tidak valid. Gunakan angka yang dipisahkan koma."
        }), 400

    if len(id_list) < 2:
        return jsonify({
            "success": False,
            "error": "Harap sertakan minimal 2 ID laptop untuk dibandingkan."
        }), 400

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            placeholders = ",".join(["?"] * len(id_list))
            cursor.execute(f"""
                SELECT id, nama, merek, cpu, gpu, ram_gb, ssd_gb, layar_inci,
                       refresh_rate, harga_listing, harga_prediksi, skor_value, tier_performa
                FROM laptops
                WHERE id IN ({placeholders})
            """, id_list)
            rows = cursor.fetchall()

        if len(rows) < 2:
            return jsonify({
                "success": False,
                "error": f"Hanya ditemukan {len(rows)} laptop dari ID yang diberikan. Minimal diperlukan 2 laptop."
            }), 404

        laptops_data = []
        for r in rows:
            laptops_data.append({
                "id": r["id"],
                "nama": r["nama"].strip(),
                "merek": r["merek"],
                "cpu": r["cpu"],
                "gpu": r["gpu"],
                "ram_gb": r["ram_gb"],
                "ssd_gb": r["ssd_gb"],
                "layar_inci": r["layar_inci"],
                "refresh_rate": r["refresh_rate"],
                "harga_listing": r["harga_listing"],
                "harga_listing_formatted": format_rupiah(r["harga_listing"]),
                "harga_prediksi": r["harga_prediksi"],
                "harga_prediksi_formatted": format_rupiah(r["harga_prediksi"]) if r["harga_prediksi"] else None,
                "skor_value": round(r["skor_value"], 4) if r["skor_value"] is not None else 0.0,
                "tier_performa": r["tier_performa"] or 0.0,
            })

        cheapest = min(laptops_data, key=lambda x: x["harga_listing"])
        highest_perf = max(laptops_data, key=lambda x: x["tier_performa"])
        best_value = max(laptops_data, key=lambda x: x["skor_value"])

        return jsonify({
            "success": True,
            "count": len(laptops_data),
            "data": laptops_data,
            "analysis": {
                "cheapest": {
                    "id": cheapest["id"],
                    "nama": cheapest["nama"],
                    "harga": cheapest["harga_listing_formatted"]
                },
                "highest_performance": {
                    "id": highest_perf["id"],
                    "nama": highest_perf["nama"],
                    "tier_performa": highest_perf["tier_performa"]
                },
                "best_value": {
                    "id": best_value["id"],
                    "nama": best_value["nama"],
                    "skor_value": best_value["skor_value"]
                }
            }
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Gagal membandingkan laptop: {str(e)}"
        }), 500


# =============================================================================
# 10. POST /api/chat: Penghubung ke Chatbot Engine
# =============================================================================

@main_bp.route("/api/chat", methods=["POST"])
def chat():
    """Menerima JSON {'message': '...'}, meneruskannya ke chatbot_engine.process_message(), dan mengembalikan hasil."""
    try:
        data = request.get_json(silent=True) or request.form.to_dict()
        if not data:
            return jsonify({
                "success": False,
                "error": "Body request harus berupa JSON berisi field 'message'."
            }), 400

        user_message = data.get("message") or data.get("pesan")
        if not user_message or not str(user_message).strip():
            return jsonify({
                "success": False,
                "error": "Field 'message' tidak boleh kosong."
            }), 400

        engine = get_chatbot_engine()
        result = engine.process_message(str(user_message).strip())

        return jsonify({
            "success": True,
            "intent": result["intent"],
            "response": result["response"],
            "entities": result["entities"],
            "answered": result["answered"]
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Terjadi kesalahan pada mesin chatbot: {str(e)}"
        }), 500


# =============================================================================
# 11. GET /admin/unanswered & POST /admin/unanswered/<id>/resolve
# =============================================================================

@main_bp.route("/admin/unanswered", methods=["GET"])
def get_unanswered_queries():
    """
    Mengambil daftar dari tabel unanswered_queries diurutkan dari yang terbaru (id DESC).
    Merender template admin_unanswered.html secara default, atau mengembalikan JSON jika
    diminta melalui header Accept: application/json atau parameter format=json.
    """
    status_filter = request.args.get("status")
    limit = request.args.get("limit", default=100, type=int)

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            if status_filter:
                cursor.execute("""
                    SELECT id, waktu, pertanyaan, intent_terdekat, status_tinjauan
                    FROM unanswered_queries
                    WHERE status_tinjauan = ?
                    ORDER BY id DESC
                    LIMIT ?
                """, (status_filter, limit))
            else:
                cursor.execute("""
                    SELECT id, waktu, pertanyaan, intent_terdekat, status_tinjauan
                    FROM unanswered_queries
                    ORDER BY id DESC
                    LIMIT ?
                """, (limit,))

            rows = cursor.fetchall()

        queries_data = []
        for r in rows:
            queries_data.append({
                "id": r["id"],
                "waktu": r["waktu"],
                "pertanyaan": r["pertanyaan"],
                "intent_terdekat": r["intent_terdekat"],
                "status_tinjauan": r["status_tinjauan"]
            })

        # Cek jika klien menginginkan format JSON
        accept_header = request.headers.get("Accept", "")
        if (
            request.args.get("format") == "json"
            or "application/json" in accept_header
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        ):
            return jsonify({
                "success": True,
                "total": len(queries_data),
                "status_filter": status_filter or "all",
                "data": queries_data
            }), 200

        # Default: Render template admin_unanswered.html
        return render_template(
            "admin_unanswered.html",
            queries=queries_data,
            total=len(queries_data),
            status_filter=status_filter or "all"
        )

    except Exception as e:
        if (
            request.args.get("format") == "json"
            or "application/json" in request.headers.get("Accept", "")
        ):
            return jsonify({
                "success": False,
                "error": f"Gagal mengambil log unanswered queries: {str(e)}"
            }), 500
        return f"Terjadi kesalahan saat memuat halaman admin: {str(e)}", 500


@main_bp.route("/admin/unanswered/<int:query_id>/resolve", methods=["POST"])
def resolve_unanswered_query(query_id: int):
    """
    Mengubah status_tinjauan query_id di tabel unanswered_queries menjadi 'reviewed'.
    """
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, status_tinjauan FROM unanswered_queries WHERE id = ?", (query_id,))
            row = cursor.fetchone()
            if not row:
                return jsonify({
                    "success": False,
                    "error": f"Query dengan ID #{query_id} tidak ditemukan."
                }), 404

            cursor.execute("""
                UPDATE unanswered_queries
                SET status_tinjauan = 'reviewed'
                WHERE id = ?
            """, (query_id,))
            conn.commit()

        return jsonify({
            "success": True,
            "message": f"Query #{query_id} berhasil ditandai sebagai reviewed.",
            "query_id": query_id,
            "status_tinjauan": "reviewed"
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Gagal memperbarui status query: {str(e)}"
        }), 500
