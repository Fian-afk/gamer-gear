# GamerGear — AI Gaming Laptop Analytics & Compatibility Portal

**GamerGear** is a Flask-based web dashboard designed to help gamers and buyers evaluate gaming laptop performance, check game hardware compatibility, estimate fair market prices, and analyze real user review sentiment. Built with machine learning, natural language processing (NLP), and rule-based entity extraction, the platform combines hardware benchmarking with market insights in a single-page interface.

---

## Key Features

* **Game Compatibility & Smart Upgrade Checker (`POST /api/check-game`):** Cross-references user-provided CPU, GPU, and RAM specifications against a database of **392+ PC games** (combining Steam hardware benchmarks and popular non-Steam titles). Displays per-component pass/fail status, estimated graphical performance, and automatically recommends compatible gaming laptops from the catalog if the user's current hardware falls short.
* **Curated Gaming Laptop Catalog & Comparison (`GET /api/recommend` & `GET /api/compare`):** Browse and filter over 340 gaming laptops by budget (IDR), brand, minimum RAM, and value score. Users can bookmark laptops into a persistent **LocalStorage Wishlist** to compare specifications and prices side-by-side.
* **Fair Price Estimation Simulator (`POST /api/predict`):** Uses a trained **Random Forest Regressor** model to predict fair market prices (in IDR) based on RAM, SSD storage, screen size, refresh rate, and performance tier, classifying store listings as *Worth It*, *Fair*, or *Overpriced*.
* **Review Sentiment & Automated Issue Summarization (`GET /api/sentiment/<id>` & `GET /api/clusters`):** Aggregates YouTube community reviews using TF-IDF, sentiment classification, and K-Means complaint clustering. Dynamically matches reviews to specific laptop series (e.g., LOQ, Legion, TUF, ROG, Nitro, Victus) using word-boundary regex to generate automated issue summaries, top complaint aspects, keyword tags, and real user quotes.
* **Spec Advisor Rule-Based Chatbot (`POST /api/chat`):** Conversational assistant powered by Regex and **RapidFuzz** fuzzy matching that extracts hardware entities (`RAM`, `GPU`, `CPU`, `game`, `budget`) to handle five core intents: game compatibility checks, budget recommendations, hardware comparisons, CPU-GPU bottleneck analysis, and general help.
* **Unanswered Query Admin Log (`GET /admin/unanswered`):** Logs unrecognized chatbot queries into SQLite (`unanswered_queries`) so administrators can review and improve intent coverage over time.

---

## Tech Stack

* **Backend:** Python 3, Flask, SQLite3
* **Machine Learning & NLP:** Scikit-Learn (`RandomForestRegressor`, `KMeans`, `TfidfVectorizer`), Joblib, Pandas, NumPy
* **Chatbot & Text Matching:** Regular Expressions (`re`), `RapidFuzz`
* **Frontend:** HTML5, Tailwind CSS (CDN), Chart.js (CDN), Vanilla JavaScript, Browser `LocalStorage`

---

## Installation & Local Setup

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/Rian-afk/gamer-gear.git](https://github.com/Rian-afk/gamer-gear.git)
   cd gamer-gear
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python -m venv venv
   # Windows
   venv\Scripts\activate
   # macOS/Linux
   source venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Verify database and model artifacts:**
   Ensure `data/gamergear.db`, `data/game_requirements.json`, and the trained `.pkl` files inside `models/` are present.

5. **Run the Flask development server:**
   ```bash
   python run.py
   ```

6. **Open in browser:**
   Navigate to `http://127.0.0.1:5000` to access the dashboard, or `http://127.0.0.1:5000/admin/unanswered` for the chatbot query log.

---

## Model Scope & Limitations

* **Price Estimation Domain:** The Random Forest price prediction model was trained exclusively on a curated dataset of gaming laptops using five numerical features (`ram_gb`, `ssd_gb`, `layar_inci`, `refresh_rate`, `tier_performa`). Because tree-based regressors do not extrapolate beyond their training range and do not account for brand premiums, estimates for non-gaming/ultrabook hardware or minor refresh-rate changes should be treated as baseline references rather than exact retail appraisals.
* **Review Aggregation:** Laptop-specific issue summaries rely on series-level keyword matching against scraped YouTube community reviews. Models without matching community reviews automatically fall back to global market sentiment statistics.