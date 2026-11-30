"""
Inisialisasi paket aplikasi Flask GamerGear.
Menyediakan factory function create_app untuk inisialisasi aplikasi secara modular.
"""

import os
from flask import Flask


def create_app(test_config=None):
    """
    Factory function untuk membuat dan mengonfigurasi instance aplikasi Flask GamerGear.
    """
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static"
    )

    # Konfigurasi default aplikasi berbasis path absolut
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "gamergear-secret-key-2026"),
        DATABASE=os.path.join(base_dir, "data", "gamergear.db"),
        GAME_REQUIREMENTS_PATH=os.path.join(base_dir, "data", "game_requirements.json"),
        MODEL_PATH=os.path.join(base_dir, "models", "laptop_price_model.pkl"),
    )

    if test_config:
        app.config.update(test_config)

    # Daftarkan blueprint utama
    from app.routes import (
        initialize_game_check_cache,
        initialize_prediction_resources,
        main_bp,
    )
    initialize_prediction_resources()
    initialize_game_check_cache()
    app.register_blueprint(main_bp)

    return app
