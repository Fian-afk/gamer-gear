/**
 * GamerGear - Frontend Interactive Logic (app/static/js/main.js)
 * Mengelola state interaktif, fetch API, render visual Chart.js,
 * wishlist LocalStorage, modal perbandingan, dan widget chatbot AI.
 */

// =============================================================================
// 1. Inisialisasi State & Helper
// =============================================================================

const GamerGearState = {
    wishlist: [],
    catalogLaptops: [],
    options: {
        games: [],
        cpu_tiers: [],
        gpu_tiers: [],
        merek: []
    },
    charts: {
        scatterChart: null,
        sentimentChart: null,
        clusterChart: null,
        modalAspectChart: null
    }
};

/**
 * Format angka ke format mata uang Rupiah Indonesia (Rp 15.000.000)
 */
function formatRupiah(amount) {
    if (amount === null || amount === undefined || isNaN(amount)) return "Rp 0";
    return "Rp " + Math.round(amount).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

/**
 * Tampilkan notifikasi toast singkat
 */
function showToast(message, type = "info") {
    const toastContainer = document.getElementById("toast-container");
    if (!toastContainer) return;

    const toast = document.createElement("div");
    const bgColors = {
        success: "border-emerald-500/80 bg-emerald-950/90 text-emerald-200",
        error: "border-rose-500/80 bg-rose-950/90 text-rose-200",
        warning: "border-amber-500/80 bg-amber-950/90 text-amber-200",
        info: "border-cyan-500/80 bg-cyan-950/90 text-cyan-200"
    };

    const icons = {
        success: '<i class="fa-solid fa-circle-check text-emerald-400"></i>',
        error: '<i class="fa-solid fa-triangle-exclamation text-rose-400"></i>',
        warning: '<i class="fa-solid fa-circle-exclamation text-amber-400"></i>',
        info: '<i class="fa-solid fa-circle-info text-cyan-400"></i>'
    };

    toast.className = `flex items-center gap-3 px-4 py-3 rounded-xl border shadow-xl backdrop-blur-md transition-all duration-300 transform translate-y-4 opacity-0 ${bgColors[type] || bgColors.info}`;
    toast.innerHTML = `
        <span class="text-base">${icons[type] || icons.info}</span>
        <span class="text-xs sm:text-sm font-medium">${message}</span>
    `;

    toastContainer.appendChild(toast);
    requestAnimationFrame(() => {
        toast.classList.remove("translate-y-4", "opacity-0");
    });

    setTimeout(() => {
        toast.classList.add("translate-y-4", "opacity-0");
        setTimeout(() => toast.remove(), 300);
    }, 3500);
}

// =============================================================================
// 2. Wishlist Management (LocalStorage)
// =============================================================================

function loadWishlist() {
    try {
        const stored = localStorage.getItem("gamergear_wishlist");
        GamerGearState.wishlist = stored ? JSON.parse(stored) : [];
        if (!Array.isArray(GamerGearState.wishlist)) GamerGearState.wishlist = [];
    } catch (e) {
        GamerGearState.wishlist = [];
    }
    updateWishlistBadges();
}

function saveWishlist() {
    try {
        localStorage.setItem("gamergear_wishlist", JSON.stringify(GamerGearState.wishlist));
    } catch (e) {
        console.error("Gagal menyimpan ke LocalStorage:", e);
    }
    updateWishlistBadges();
}

function toggleWishlist(laptopId, laptopName) {
    const id = parseInt(laptopId);
    const index = GamerGearState.wishlist.indexOf(id);

    if (index > -1) {
        GamerGearState.wishlist.splice(index, 1);
        showToast(`${laptopName || "Laptop"} dihapus dari Wishlist.`, "info");
    } else {
        GamerGearState.wishlist.push(id);
        showToast(`🎉 ${laptopName || "Laptop"} ditambahkan ke Wishlist!`, "success");
    }
    saveWishlist();
    refreshWishlistButtons();
}

function removeFromWishlist(laptopId) {
    const id = parseInt(laptopId);
    GamerGearState.wishlist = GamerGearState.wishlist.filter(item => item !== id);
    saveWishlist();
    refreshWishlistButtons();
    // Render ulang modal wishlist jika sedang terbuka
    renderWishlistModal();
}

function clearWishlist() {
    GamerGearState.wishlist = [];
    saveWishlist();
    refreshWishlistButtons();
    renderWishlistModal();
    showToast("Seluruh daftar Wishlist telah dikosongkan.", "info");
}

function updateWishlistBadges() {
    const count = GamerGearState.wishlist.length;
    const badges = document.querySelectorAll(".wishlist-count-badge");
    badges.forEach(b => {
        b.textContent = count;
        if (count > 0) {
            b.classList.remove("hidden");
        } else {
            b.classList.add("hidden");
        }
    });
}

function refreshWishlistButtons() {
    document.querySelectorAll("[data-wishlist-id]").forEach(btn => {
        const id = parseInt(btn.getAttribute("data-wishlist-id"));
        const isBookmarked = GamerGearState.wishlist.includes(id);
        const icon = btn.querySelector("i");
        if (isBookmarked) {
            btn.classList.add("text-rose-400", "bg-rose-500/10", "border-rose-500/30");
            btn.classList.remove("text-slate-400", "hover:text-cyan-400");
            if (icon) {
                icon.classList.remove("fa-regular");
                icon.classList.add("fa-solid");
            }
        } else {
            btn.classList.remove("text-rose-400", "bg-rose-500/10", "border-rose-500/30");
            btn.classList.add("text-slate-400", "hover:text-cyan-400");
            if (icon) {
                icon.classList.remove("fa-solid");
                icon.classList.add("fa-regular");
            }
        }
    });
}

// =============================================================================
// 3. Opsi Filter & Dropdown Datalist (GET /api/options)
// =============================================================================

async function loadFilterOptions() {
    try {
        const response = await fetch("/api/options");
        const data = await response.json();
        if (data.success) {
            GamerGearState.options = data;

            // Inisialisasi Searchable R-Dropdown Combobox untuk Game, CPU, dan GPU
            const gameInput = document.getElementById("check-game-name");
            if (gameInput && data.games) {
                initSearchableDropdown(gameInput, data.games);
            }

            const cpuInput = document.getElementById("check-cpu-name");
            if (cpuInput && data.cpu_tiers) {
                initSearchableDropdown(cpuInput, data.cpu_tiers);
            }

            const gpuInput = document.getElementById("check-gpu-name");
            if (gpuInput && data.gpu_tiers) {
                initSearchableDropdown(gpuInput, data.gpu_tiers);
            }

            // Isi Dropdown Filter Merek di Katalog
            const merekSelect = document.getElementById("filter-merek");
            if (merekSelect) {
                const currentVal = merekSelect.value;
                merekSelect.innerHTML = `<option value="">Semua Merek</option>` +
                    data.merek.map(m => `<option value="${m}" ${currentVal === m ? "selected" : ""}>${m}</option>`).join("");
                initCustomDropdown(merekSelect);
            }
        }
    } catch (err) {
        console.error("Gagal memuat opsi filter:", err);
    }
}

// =============================================================================
// 4. Cek Kompatibilitas Game (POST /api/check-game)
// =============================================================================

async function handleGameCheck(e) {
    if (e) e.preventDefault();

    const gameInput = document.getElementById("check-game-name");
    const cpuInput = document.getElementById("check-cpu-name");
    const gpuInput = document.getElementById("check-gpu-name");
    const ramInput = document.getElementById("check-ram-gb");
    const btnSubmit = document.getElementById("btn-check-game");
    const resultContainer = document.getElementById("game-check-result");

    const game = gameInput ? gameInput.value.trim() : "";
    const cpu = cpuInput ? cpuInput.value.trim() : "";
    const gpu = gpuInput ? gpuInput.value.trim() : "";
    const ram_gb = ramInput ? parseInt(ramInput.value) || 8 : 8;

    if (!game) {
        showToast("Harap pilih atau masukkan nama game yang ingin dicek.", "warning");
        if (gameInput) gameInput.focus();
        return;
    }

    if (btnSubmit) {
        btnSubmit.disabled = true;
        btnSubmit.innerHTML = `<i class="fa-solid fa-spinner fa-spin mr-2"></i> Menganalisis...`;
    }

    try {
        const response = await fetch("/api/check-game", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ game, cpu, gpu, ram_gb })
        });

        const data = await response.json();

        if (response.ok && data.success) {
            renderGameCheckResult(data);
            if (resultContainer) {
                resultContainer.classList.remove("hidden");
                resultContainer.scrollIntoView({ behavior: "smooth", block: "start" });
            }
            showToast(`Selesai menganalisis game: ${data.game.nama_game}`, "success");
        } else {
            showToast(data.error || "Gagal memeriksa kompatibilitas game.", "error");
        }
    } catch (err) {
        console.error("Error check game:", err);
        showToast("Terjadi kesalahan jaringan saat mengecek game.", "error");
    } finally {
        if (btnSubmit) {
            btnSubmit.disabled = false;
            btnSubmit.innerHTML = `<i class="fa-solid fa-gamepad mr-2"></i> Cek Kompatibilitas`;
        }
    }
}

function renderGameCheckResult(data) {
    const statusCard = document.getElementById("check-status-card");
    const statusTitle = document.getElementById("check-status-title");
    const statusBadge = document.getElementById("check-status-badge");
    const performanceText = document.getElementById("check-performance-text");
    const gameNameBadge = document.getElementById("check-game-name-badge");
    const gameMetaText = document.getElementById("check-game-meta");

    const cpuResult = document.getElementById("check-cpu-status");
    const gpuResult = document.getElementById("check-gpu-status");
    const ramResult = document.getElementById("check-ram-status");
    const upgradeSection = document.getElementById("check-upgrade-section");
    const upgradeGrid = document.getElementById("check-upgrade-grid");

    const status = data.status; // 'Rekomendasi', 'Minimum', 'Tidak Kompatibel'

    // Atur badge & warna kartu status
    if (gameNameBadge) gameNameBadge.textContent = data.game.nama_game;
    if (gameMetaText) {
        gameMetaText.textContent = `${data.game.kategori} · Ukuran ±${data.game.storage_gb} GB`;
    }
    if (performanceText) performanceText.textContent = data.estimasi_performa;

    let badgeClass = "bg-rose-500/20 text-rose-300 border-rose-500/30";
    let borderCardClass = "border-rose-500/40 shadow-rose-950/30";
    let iconHTML = '<i class="fa-solid fa-circle-xmark text-rose-400 mr-2"></i> Tidak Kompatibel';

    if (status === "Rekomendasi") {
        badgeClass = "bg-emerald-500/20 text-emerald-300 border-emerald-500/30";
        borderCardClass = "border-emerald-500/40 shadow-emerald-950/30";
        iconHTML = '<i class="fa-solid fa-circle-check text-emerald-400 mr-2"></i> Rekomendasi (Lancar Jaya)';
    } else if (status === "Minimum") {
        badgeClass = "bg-amber-500/20 text-amber-300 border-amber-500/30";
        borderCardClass = "border-amber-500/40 shadow-amber-950/30";
        iconHTML = '<i class="fa-solid fa-triangle-exclamation text-amber-400 mr-2"></i> Minimum (Bisa Jalan)';
    }

    if (statusBadge) {
        statusBadge.className = `px-3 py-1 rounded-full text-xs font-bold border inline-flex items-center ${badgeClass}`;
        statusBadge.innerHTML = iconHTML;
    }

    if (statusCard) {
        statusCard.className = `p-6 sm:p-8 rounded-2xl border bg-slate-900/90 shadow-2xl backdrop-blur-md relative overflow-hidden transition-all duration-300 ${borderCardClass}`;
    }

    // Helper badge komponen
    const getComponentBadge = (compStatus, userVal, minVal, recVal, unit = "Tier") => {
        let color = "text-rose-400 border-rose-500/30 bg-rose-500/10";
        let icon = '<i class="fa-solid fa-xmark mr-1"></i>';
        if (compStatus === "Rekomendasi") {
            color = "text-emerald-400 border-emerald-500/30 bg-emerald-500/10";
            icon = '<i class="fa-solid fa-check mr-1"></i>';
        } else if (compStatus === "Minimum") {
            color = "text-amber-400 border-amber-500/30 bg-amber-500/10";
            icon = '<i class="fa-solid fa-exclamation mr-1"></i>';
        }
        return `
            <div class="flex items-center justify-between p-3.5 rounded-xl bg-slate-950/60 border border-slate-800">
                <span class="text-xs font-semibold uppercase tracking-wider text-slate-400">${unit} Kamu: <strong class="text-white">${userVal}</strong></span>
                <span class="px-2.5 py-1 rounded-lg text-xs font-bold border ${color}">
                    ${icon} ${compStatus}
                </span>
            </div>
            <div class="text-[11px] text-slate-400 flex justify-between px-1">
                <span>Min: ${unit} ${minVal}</span>
                <span>Rec: ${unit} ${recVal}</span>
            </div>
        `;
    };

    const comp = data.komponen;
    if (cpuResult) {
        cpuResult.innerHTML = getComponentBadge(comp.cpu.status, comp.cpu.user_tier, comp.cpu.min_tier, comp.cpu.rec_tier, "Tier");
    }
    if (gpuResult) {
        gpuResult.innerHTML = getComponentBadge(comp.gpu.status, comp.gpu.user_tier, comp.gpu.min_tier, comp.gpu.rec_tier, "Tier");
    }
    if (ramResult) {
        ramResult.innerHTML = getComponentBadge(comp.ram.status, `${comp.ram.user_ram_gb} GB`, `${comp.ram.min_ram_gb} GB`, `${comp.ram.rec_ram_gb} GB`, "RAM");
    }

    // Rekomendasi Laptop Upgrade (Jika Tidak Kompatibel atau Minimum)
    if (upgradeSection && upgradeGrid) {
        const laptops = data.rekomendasi_laptop || [];
        if (laptops.length > 0 && status !== "Rekomendasi") {
            upgradeSection.classList.remove("hidden");
            upgradeGrid.innerHTML = laptops.map(lap => `
                <div class="group relative flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg backdrop-blur hover:border-cyan-500/40 hover:shadow-cyan-950/20 transition-all duration-300">
                    <div>
                        <div class="flex items-start justify-between gap-2 mb-2">
                            <span class="text-[10px] font-bold tracking-widest uppercase text-cyan-400 px-2 py-0.5 rounded bg-cyan-950/60 border border-cyan-800/60">
                                ${lap.merek}
                            </span>
                            <span class="text-[11px] font-semibold px-2 py-0.5 rounded-full border ${lap.is_rec ? 'text-emerald-300 bg-emerald-950/60 border-emerald-800/60' : 'text-amber-300 bg-amber-950/60 border-amber-800/60'}">
                                ${lap.performa_game}
                            </span>
                        </div>
                        <h4 class="font-bold text-white text-base leading-snug line-clamp-2 group-hover:text-cyan-300 transition-colors">
                            ${lap.nama}
                        </h4>
                        <div class="mt-3 text-lg font-black text-cyan-400 font-mono">
                            ${lap.harga_listing_formatted}
                        </div>
                        <div class="grid grid-cols-2 gap-2 mt-4 text-xs text-slate-300 bg-slate-950/60 p-3 rounded-xl border border-slate-800/80">
                            <div class="flex items-center gap-1.5 truncate">
                                <i class="fa-solid fa-microchip text-slate-500 text-[10px]"></i>
                                <span class="truncate" title="${lap.cpu}">${lap.cpu}</span>
                            </div>
                            <div class="flex items-center gap-1.5 truncate">
                                <i class="fa-solid fa-tv text-slate-500 text-[10px]"></i>
                                <span class="truncate" title="${lap.gpu}">${lap.gpu}</span>
                            </div>
                            <div class="flex items-center gap-1.5">
                                <i class="fa-solid fa-memory text-slate-500 text-[10px]"></i>
                                <span>${lap.ram_gb} GB RAM</span>
                            </div>
                            <div class="flex items-center gap-1.5">
                                <i class="fa-solid fa-hard-drive text-slate-500 text-[10px]"></i>
                                <span>${lap.ssd_gb} GB SSD</span>
                            </div>
                        </div>
                    </div>
                    <div class="flex items-center gap-2 mt-5 pt-3 border-t border-slate-800">
                        <button onclick="openProductDetail(${lap.id})" class="flex-1 py-2 px-3 text-xs font-semibold rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 hover:text-white transition flex items-center justify-center gap-1.5">
                            <i class="fa-solid fa-circle-info"></i> Detail
                        </button>
                        <button onclick="toggleWishlist(${lap.id}, '${lap.nama.replace(/'/g, "\\'")}')" data-wishlist-id="${lap.id}" class="p-2 px-3 rounded-xl border border-slate-800 bg-slate-950/80 text-slate-400 hover:text-rose-400 transition" title="Simpan ke Wishlist">
                            <i class="${GamerGearState.wishlist.includes(lap.id) ? 'fa-solid text-rose-400' : 'fa-regular'} fa-bookmark"></i>
                        </button>
                    </div>
                </div>
            `).join("");
        } else {
            upgradeSection.classList.add("hidden");
            upgradeGrid.innerHTML = "";
        }
    }
}

// =============================================================================
// 5. Katalog Laptop & Filter Interaktif (GET /api/recommend)
// =============================================================================

async function loadCatalog(resetPage = true) {
    const catalogGrid = document.getElementById("catalog-grid");
    const catalogLoading = document.getElementById("catalog-loading");
    const catalogEmpty = document.getElementById("catalog-empty");
    const catalogCount = document.getElementById("catalog-count");

    const budgetVal = document.getElementById("filter-budget") ? document.getElementById("filter-budget").value.trim() : "";
    const merekVal = document.getElementById("filter-merek") ? document.getElementById("filter-merek").value : "";
    const minRamVal = document.getElementById("filter-ram") ? document.getElementById("filter-ram").value : "";
    const searchVal = document.getElementById("filter-search") ? document.getElementById("filter-search").value.trim() : "";
    const sortVal = document.getElementById("filter-sort") ? document.getElementById("filter-sort").value : "skor_tertinggi";

    const params = new URLSearchParams();
    if (budgetVal) params.append("budget", budgetVal);
    if (merekVal) params.append("merek", merekVal);
    if (minRamVal) params.append("min_ram", minRamVal);
    if (searchVal) params.append("search", searchVal);
    if (sortVal) params.append("sort", sortVal);
    params.append("limit", "24");

    if (catalogLoading) catalogLoading.classList.remove("hidden");
    if (catalogGrid) catalogGrid.classList.add("opacity-40");

    try {
        const response = await fetch(`/api/recommend?${params.toString()}`);
        const data = await response.json();

        if (response.ok && data.success) {
            GamerGearState.catalogLaptops = data.data || [];
            if (catalogCount) catalogCount.textContent = `(${data.total || 0})`;

            if (data.is_alternative) {
                showToast(data.message, "info");
            }

            renderCatalogCards(GamerGearState.catalogLaptops);

            // Perbarui juga data Scatter Chart jika belum dimuat
            updateScatterChartData(GamerGearState.catalogLaptops);
        } else {
            showToast(data.error || "Gagal memuat katalog laptop.", "error");
            if (catalogGrid) catalogGrid.innerHTML = "";
            if (catalogEmpty) catalogEmpty.classList.remove("hidden");
        }
    } catch (err) {
        console.error("Error load catalog:", err);
        showToast("Terjadi kesalahan jaringan saat memuat katalog.", "error");
    } finally {
        if (catalogLoading) catalogLoading.classList.add("hidden");
        if (catalogGrid) catalogGrid.classList.remove("opacity-40");
    }
}

function renderCatalogCards(laptops) {
    const catalogGrid = document.getElementById("catalog-grid");
    const catalogEmpty = document.getElementById("catalog-empty");

    if (!catalogGrid) return;

    if (!laptops || laptops.length === 0) {
        catalogGrid.innerHTML = "";
        if (catalogEmpty) catalogEmpty.classList.remove("hidden");
        return;
    }

    if (catalogEmpty) catalogEmpty.classList.add("hidden");

    catalogGrid.innerHTML = laptops.map(lap => {
        const isBookmarked = GamerGearState.wishlist.includes(lap.id);

        // Value Deal Badge
        let valueBadge = `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-800 text-slate-300 border border-slate-700">Fair Price</span>`;
        if (lap.skor_value !== null && lap.skor_value !== undefined) {
            if (lap.skor_value > 0.08) {
                valueBadge = `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-950/80 text-emerald-400 border border-emerald-700/60 flex items-center gap-1"><i class="fa-solid fa-fire text-[9px]"></i> Great Value</span>`;
            } else if (lap.skor_value > 0.0) {
                valueBadge = `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-cyan-950/80 text-cyan-300 border border-cyan-700/60">Good Deal</span>`;
            } else if (lap.skor_value < -0.1) {
                valueBadge = `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-950/80 text-rose-300 border border-rose-700/60">Overpriced</span>`;
            }
        }

        return `
            <div class="group relative flex flex-col justify-between rounded-2xl border border-slate-800/80 bg-slate-900/60 p-5 shadow-xl backdrop-blur-md hover:border-cyan-500/40 hover:bg-slate-900/90 hover:shadow-cyan-950/30 transition-all duration-300">
                <div>
                    <!-- Header Kartu -->
                    <div class="flex items-center justify-between gap-2 mb-2">
                        <span class="text-[10px] font-black tracking-widest uppercase text-cyan-400 px-2 py-0.5 rounded bg-cyan-950/80 border border-cyan-800/60">
                            ${lap.merek || 'GAMING'}
                        </span>
                        <div class="flex items-center gap-1">
                            ${valueBadge}
                            <button onclick="toggleWishlist(${lap.id}, '${lap.nama.replace(/'/g, "\\'")}')" data-wishlist-id="${lap.id}" class="p-1.5 px-2 rounded-lg border border-slate-800/80 hover:border-slate-700 text-slate-400 hover:text-rose-400 transition ml-1" title="Wishlist">
                                <i class="${isBookmarked ? 'fa-solid text-rose-400' : 'fa-regular'} fa-bookmark text-xs"></i>
                            </button>
                        </div>
                    </div>

                    <!-- Judul Laptop -->
                    <h3 class="font-bold text-white text-base leading-snug line-clamp-2 group-hover:text-cyan-300 transition-colors mt-2" title="${lap.nama}">
                        ${lap.nama}
                    </h3>

                    <!-- Harga -->
                    <div class="mt-3 flex items-baseline gap-2">
                        <span class="text-xl font-black text-white font-mono tracking-tight">${lap.harga_listing_formatted}</span>
                        ${lap.harga_prediksi ? `<span class="text-xs text-slate-400 line-through font-mono">${lap.harga_prediksi_formatted}</span>` : ''}
                    </div>

                    <!-- Spesifikasi Grid -->
                    <div class="grid grid-cols-2 gap-2 mt-4 text-xs text-slate-300 bg-slate-950/80 p-3 rounded-xl border border-slate-800/60">
                        <div class="flex items-center gap-1.5 truncate">
                            <i class="fa-solid fa-microchip text-cyan-400 text-[10px]"></i>
                            <span class="truncate" title="${lap.cpu}">${lap.cpu}</span>
                        </div>
                        <div class="flex items-center gap-1.5 truncate">
                            <i class="fa-solid fa-tv text-purple-400 text-[10px]"></i>
                            <span class="truncate" title="${lap.gpu}">${lap.gpu}</span>
                        </div>
                        <div class="flex items-center gap-1.5">
                            <i class="fa-solid fa-memory text-emerald-400 text-[10px]"></i>
                            <span>${lap.ram_gb} GB RAM</span>
                        </div>
                        <div class="flex items-center gap-1.5">
                            <i class="fa-solid fa-hard-drive text-amber-400 text-[10px]"></i>
                            <span>${lap.ssd_gb} GB SSD</span>
                        </div>
                        <div class="col-span-2 flex items-center gap-1.5 text-slate-400 border-t border-slate-800/60 pt-1.5 mt-0.5">
                            <i class="fa-solid fa-desktop text-indigo-400 text-[10px]"></i>
                            <span>${lap.layar_inci ? lap.layar_inci + '"' : '15.6"'} · ${lap.refresh_rate || 144}Hz Refresh</span>
                        </div>
                    </div>
                </div>

                <!-- Footer Tombol -->
                <div class="mt-5 pt-3 border-t border-slate-800/60 flex items-center gap-2">
                    <button onclick="openProductDetail(${lap.id})" class="w-full py-2.5 px-4 text-xs font-semibold rounded-xl bg-gradient-to-r from-cyan-600 to-indigo-600 hover:from-cyan-500 hover:to-indigo-500 text-white shadow-md hover:shadow-cyan-500/20 transition flex items-center justify-center gap-2">
                        <i class="fa-solid fa-magnifying-glass-chart"></i> Detail & Isu Ulasan
                    </button>
                </div>
            </div>
        `;
    }).join("");

    refreshWishlistButtons();
}

// =============================================================================
// 6. Simulator Estimasi Harga Wajar (POST /api/predict)
// =============================================================================

async function handlePredictPrice(e) {
    if (e) e.preventDefault();

    const ramInput = document.getElementById("pred-ram");
    const ssdInput = document.getElementById("pred-ssd");
    const screenInput = document.getElementById("pred-screen");
    const refreshInput = document.getElementById("pred-refresh");
    const tierInput = document.getElementById("pred-tier");
    const cpuInput = document.getElementById("pred-cpu");
    const gpuInput = document.getElementById("pred-gpu");
    const priceInput = document.getElementById("pred-price");
    const btnSubmit = document.getElementById("btn-predict");
    const resultBox = document.getElementById("predict-result-box");

    const ram_gb = parseInt(ramInput.value) || 16;
    const ssd_gb = parseInt(ssdInput.value) || 512;
    const layar_inci = parseFloat(screenInput.value) || 15.6;
    const refresh_rate = parseInt(refreshInput.value) || 144;
    const tier_performa = tierInput && tierInput.value ? parseFloat(tierInput.value) : undefined;
    const cpu = cpuInput ? cpuInput.value.trim() : "";
    const gpu = gpuInput ? gpuInput.value.trim() : "";
    const harga_listing = priceInput ? priceInput.value.trim() : "";

    if (btnSubmit) {
        btnSubmit.disabled = true;
        btnSubmit.innerHTML = `<i class="fa-solid fa-spinner fa-spin mr-2"></i> Mengestimasi Harga...`;
    }

    try {
        const payload = {
            ram_gb,
            ssd_gb,
            layar_inci,
            refresh_rate,
            harga_listing: harga_listing || undefined
        };
        if (tier_performa !== undefined && !isNaN(tier_performa)) {
            payload.tier_performa = tier_performa;
        } else {
            payload.cpu = cpu;
            payload.gpu = gpu;
        }

        const response = await fetch("/api/predict", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        const data = await response.json();

        if (response.ok && data.success) {
            renderPredictResult(data);
            if (resultBox) {
                resultBox.classList.remove("hidden");
                resultBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
            }
            showToast("Estimasi harga wajar berhasil dihitung!", "success");
        } else {
            showToast(data.error || "Gagal mengestimasi harga laptop.", "error");
        }
    } catch (err) {
        console.error("Error predict price:", err);
        showToast("Terjadi kesalahan jaringan saat menghitung prediksi harga.", "error");
    } finally {
        if (btnSubmit) {
            btnSubmit.disabled = false;
            btnSubmit.innerHTML = `<i class="fa-solid fa-calculator mr-2"></i> Hitung Estimasi Harga Wajar`;
        }
    }
}

function renderPredictResult(data) {
    const predPriceEl = document.getElementById("res-pred-price");
    const listingPriceEl = document.getElementById("res-listing-price");
    const diffPriceEl = document.getElementById("res-diff-price");
    const statusBadgeEl = document.getElementById("res-status-badge");
    const statusDescEl = document.getElementById("res-status-desc");

    if (predPriceEl) predPriceEl.textContent = data.harga_prediksi_formatted;

    if (data.harga_listing) {
        if (listingPriceEl) listingPriceEl.textContent = data.harga_listing_formatted;

        const selisih = data.selisih_harga;
        if (diffPriceEl) {
            if (selisih > 0) {
                diffPriceEl.innerHTML = `<span class="text-emerald-400 font-bold">+${data.selisih_harga_formatted}</span> <span class="text-xs text-slate-400">(Lebih murah dari harga wajar)</span>`;
            } else if (selisih < 0) {
                diffPriceEl.innerHTML = `<span class="text-rose-400 font-bold">-${data.selisih_harga_formatted}</span> <span class="text-xs text-slate-400">(Lebih mahal dari harga wajar)</span>`;
            } else {
                diffPriceEl.textContent = "Sama persis dengan harga estimasi wajar";
            }
        }

        // Status Kelayakan
        const status = data.status_kelayakan; // 'Worth It', 'Harga Wajar', 'Overpriced'
        let badgeStyle = "bg-cyan-950 text-cyan-300 border-cyan-800";
        let desc = "Harga penawaran berada di kisaran wajar berdasarkan spesifikasi teknis.";

        if (status === "Worth It") {
            badgeStyle = "bg-emerald-950/80 text-emerald-300 border-emerald-600/80 shadow-lg shadow-emerald-950/30";
            desc = "Laptop ini sangat layak dibeli! Harganya jauh lebih terjangkau dibanding estimasi nilai spesifikasi aslinya.";
        } else if (status === "Overpriced") {
            badgeStyle = "bg-rose-950/80 text-rose-300 border-rose-600/80 shadow-lg shadow-rose-950/30";
            desc = "Harganya dinilai kemahalan untuk spesifikasi yang ditawarkan. Pertimbangkan tawar harga atau cari model alternatif.";
        }

        if (statusBadgeEl) {
            statusBadgeEl.className = `inline-flex items-center gap-2 px-4 py-1.5 rounded-full text-xs font-bold border uppercase tracking-wider ${badgeStyle}`;
            statusBadgeEl.innerHTML = `<i class="fa-solid fa-tag"></i> ${status}`;
        }
        if (statusDescEl) statusDescEl.textContent = desc;

        document.getElementById("res-comparison-group")?.classList.remove("hidden");
    } else {
        document.getElementById("res-comparison-group")?.classList.add("hidden");
    }
}

// =============================================================================
// 7. Panel Analitik Pasar & Visualisasi Chart.js
// =============================================================================

async function initMarketAnalytics() {
    // 1. Inisialisasi Scatter Chart (Harga vs Tier Performa)
    initScatterChart();

    // 2. Muat Analisis Sentimen Pasar Global (GET /api/sentiment/overview)
    loadSentimentOverviewChart();

    // 3. Muat Klaster Keluhan Pengguna (GET /api/clusters)
    loadClusterChart();
}

function initScatterChart() {
    const ctx = document.getElementById("chart-scatter-price-perf");
    if (!ctx) return;

    if (GamerGearState.charts.scatterChart) {
        GamerGearState.charts.scatterChart.destroy();
    }

    GamerGearState.charts.scatterChart = new Chart(ctx, {
        type: "scatter",
        data: {
            datasets: [{
                label: "Laptop Gaming",
                data: [],
                backgroundColor: "rgba(6, 182, 212, 0.7)",
                borderColor: "#06b6d4",
                pointRadius: 5,
                pointHoverRadius: 8,
                pointHoverBackgroundColor: "#6366f1"
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: "rgba(15, 23, 42, 0.95)",
                    titleColor: "#06b6d4",
                    bodyColor: "#f8fafc",
                    borderColor: "#334155",
                    borderWidth: 1,
                    padding: 12,
                    callbacks: {
                        label: function (context) {
                            const raw = context.raw;
                            return [
                                `Model: ${raw.name || 'Laptop'}`,
                                `Performa: Tier ${raw.x}`,
                                `Harga: ${formatRupiah(raw.y)}`
                            ];
                        }
                    }
                }
            },
            scales: {
                x: {
                    title: { display: true, text: "Skor Tier Performa (CPU + GPU)", color: "#94a3b8" },
                    grid: { color: "rgba(51, 65, 85, 0.4)" },
                    ticks: { color: "#94a3b8" }
                },
                y: {
                    title: { display: true, text: "Harga Listing (Rp)", color: "#94a3b8" },
                    grid: { color: "rgba(51, 65, 85, 0.4)" },
                    ticks: {
                        color: "#94a3b8",
                        callback: function (val) {
                            return (val / 1000000).toFixed(0) + " Jt";
                        }
                    }
                }
            }
        }
    });
}

function updateScatterChartData(laptops) {
    if (!GamerGearState.charts.scatterChart || !laptops || laptops.length === 0) return;

    const points = laptops.map(lap => ({
        x: lap.tier_performa || 2.5,
        y: lap.harga_listing,
        name: lap.nama
    }));

    GamerGearState.charts.scatterChart.data.datasets[0].data = points;
    GamerGearState.charts.scatterChart.update();
}

async function loadSentimentOverviewChart() {
    const ctx = document.getElementById("chart-sentiment-overview");
    if (!ctx) return;

    try {
        const response = await fetch("/api/sentiment/overview");
        const data = await response.json();

        if (response.ok && data.success) {
            const aspekData = data.aspek || [];
            const labels = aspekData.map(a => a.nama_aspek.toUpperCase());
            const positifData = aspekData.map(a => a.positif);
            const netralData = aspekData.map(a => a.netral);
            const negatifData = aspekData.map(a => a.negatif);

            if (GamerGearState.charts.sentimentChart) {
                GamerGearState.charts.sentimentChart.destroy();
            }

            GamerGearState.charts.sentimentChart = new Chart(ctx, {
                type: "bar",
                data: {
                    labels: labels.length > 0 ? labels : ["UMUM"],
                    datasets: [
                        {
                            label: "Positif",
                            data: positifData.length > 0 ? positifData : [data.ringkasan_sentimen.positif],
                            backgroundColor: "rgba(16, 185, 129, 0.8)",
                            borderRadius: 6
                        },
                        {
                            label: "Netral",
                            data: netralData.length > 0 ? netralData : [data.ringkasan_sentimen.netral],
                            backgroundColor: "rgba(148, 163, 184, 0.6)",
                            borderRadius: 6
                        },
                        {
                            label: "Negatif",
                            data: negatifData.length > 0 ? negatifData : [data.ringkasan_sentimen.negatif],
                            backgroundColor: "rgba(244, 63, 94, 0.8)",
                            borderRadius: 6
                        }
                    ]
                },
                options: {
                    indexAxis: "y",
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            labels: { color: "#cbd5e1", font: { size: 12 } }
                        },
                        tooltip: {
                            backgroundColor: "rgba(15, 23, 42, 0.95)",
                            borderColor: "#334155",
                            borderWidth: 1
                        }
                    },
                    scales: {
                        x: {
                            stacked: true,
                            grid: { color: "rgba(51, 65, 85, 0.4)" },
                            ticks: { color: "#94a3b8" }
                        },
                        y: {
                            stacked: true,
                            grid: { display: false },
                            ticks: { color: "#e2e8f0", font: { weight: "bold" } }
                        }
                    }
                }
            });
        }
    } catch (err) {
        console.error("Gagal memuat chart sentimen:", err);
    }
}

async function loadClusterChart() {
    const ctx = document.getElementById("chart-clusters");
    if (!ctx) return;

    try {
        const response = await fetch("/api/clusters");
        const data = await response.json();

        if (response.ok && data.success) {
            const clusters = data.data || [];
            const labels = clusters.map(c => c.label);
            const counts = clusters.map(c => c.jumlah_ulasan);

            if (GamerGearState.charts.clusterChart) {
                GamerGearState.charts.clusterChart.destroy();
            }

            GamerGearState.charts.clusterChart = new Chart(ctx, {
                type: "bar",
                data: {
                    labels: labels,
                    datasets: [{
                        label: "Jumlah Ulasan / Keluhan",
                        data: counts,
                        backgroundColor: [
                            "rgba(99, 102, 241, 0.8)",
                            "rgba(6, 182, 212, 0.8)",
                            "rgba(245, 158, 11, 0.8)",
                            "rgba(236, 72, 153, 0.8)"
                        ],
                        borderWidth: 1,
                        borderColor: "rgba(255, 255, 255, 0.1)",
                        borderRadius: 8
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            backgroundColor: "rgba(15, 23, 42, 0.95)",
                            borderColor: "#334155",
                            borderWidth: 1,
                            callbacks: {
                                afterLabel: function (context) {
                                    const cluster = clusters[context.dataIndex];
                                    return cluster && cluster.kata_kunci ? `Kata Kunci: ${cluster.kata_kunci.slice(0, 4).join(", ")}` : '';
                                }
                            }
                        }
                    },
                    scales: {
                        x: {
                            grid: { display: false },
                            ticks: { color: "#cbd5e1", font: { size: 11 } }
                        },
                        y: {
                            grid: { color: "rgba(51, 65, 85, 0.4)" },
                            ticks: { color: "#94a3b8" }
                        }
                    }
                }
            });
        }
    } catch (err) {
        console.error("Gagal memuat chart klaster:", err);
    }
}

// =============================================================================
// 8. Modal Detail Produk & Isu Ulasan (GET /api/sentiment/<id>)
// =============================================================================

async function openProductDetail(productId) {
    const modal = document.getElementById("product-detail-modal");
    if (!modal) return;

    modal.classList.remove("hidden");
    document.body.classList.add("overflow-hidden");

    // Reset isi modal ke skeleton / loading
    const titleEl = document.getElementById("modal-laptop-title");
    const brandEl = document.getElementById("modal-laptop-brand");
    const priceEl = document.getElementById("modal-laptop-price");
    const predPriceEl = document.getElementById("modal-laptop-pred-price");
    const specsEl = document.getElementById("modal-laptop-specs");
    const issuesFallbackNoteEl = document.getElementById("modal-issues-fallback-note");
    const issueTagsEl = document.getElementById("modal-issue-tags");
    const globalIssuesEl = document.getElementById("modal-global-issues");
    const sourceEl = document.getElementById("modal-sentiment-source");
    const summaryEl = document.getElementById("modal-complaint-summary");
    const topIssuesEl = document.getElementById("modal-top-issues");
    const keywordsEl = document.getElementById("modal-complaint-keywords");
    const examplesEl = document.getElementById("modal-complaint-examples");

    if (titleEl) titleEl.textContent = "Memuat data spesifikasi...";
    if (brandEl) brandEl.textContent = "GAMERGEAR";
    if (issuesFallbackNoteEl) issuesFallbackNoteEl.classList.add("hidden");
    if (issueTagsEl) issueTagsEl.innerHTML = "";
    if (globalIssuesEl) globalIssuesEl.classList.add("hidden");
    if (sourceEl) {
        sourceEl.classList.add("hidden");
        sourceEl.textContent = "";
    }
    if (summaryEl) summaryEl.textContent = "";
    if (topIssuesEl) topIssuesEl.innerHTML = "";
    if (keywordsEl) keywordsEl.innerHTML = "";
    if (examplesEl) examplesEl.innerHTML = "";
    if (GamerGearState.charts.modalAspectChart) {
        GamerGearState.charts.modalAspectChart.destroy();
        GamerGearState.charts.modalAspectChart = null;
    }

    // Cari laptop di cache katalog atau fetch
    let laptop = GamerGearState.catalogLaptops.find(l => l.id === productId);

    try {
        // Ambil data sentimen produk
        const response = await fetch(`/api/sentiment/${productId}`);
        const sentData = await response.json();

        if (response.ok && sentData.success) {
            if (sentData.laptop) {
                laptop = laptop || sentData.laptop;
            }

            if (titleEl) titleEl.textContent = laptop ? laptop.nama : `Laptop Gaming #${productId}`;
            if (brandEl) brandEl.textContent = laptop ? laptop.merek : 'GAMERGEAR';

            if (priceEl && laptop) priceEl.textContent = laptop.harga_listing_formatted || formatRupiah(laptop.harga_listing);
            if (predPriceEl && laptop && laptop.harga_prediksi) {
                predPriceEl.textContent = laptop.harga_prediksi_formatted || formatRupiah(laptop.harga_prediksi);
            }

            // Tampilkan rincian spesifikasi
            if (specsEl && laptop) {
                specsEl.innerHTML = `
                    <div class="flex items-center gap-2 p-3 bg-slate-950/80 rounded-xl border border-slate-800">
                        <i class="fa-solid fa-microchip text-cyan-400"></i>
                        <div><div class="text-[10px] text-slate-400 uppercase">Prosesor</div><div class="text-xs font-semibold text-white">${laptop.cpu || '-'}</div></div>
                    </div>
                    <div class="flex items-center gap-2 p-3 bg-slate-950/80 rounded-xl border border-slate-800">
                        <i class="fa-solid fa-tv text-purple-400"></i>
                        <div><div class="text-[10px] text-slate-400 uppercase">Kartu Grafis</div><div class="text-xs font-semibold text-white">${laptop.gpu || '-'}</div></div>
                    </div>
                    <div class="flex items-center gap-2 p-3 bg-slate-950/80 rounded-xl border border-slate-800">
                        <i class="fa-solid fa-memory text-emerald-400"></i>
                        <div><div class="text-[10px] text-slate-400 uppercase">RAM</div><div class="text-xs font-semibold text-white">${laptop.ram_gb || '-'} GB</div></div>
                    </div>
                    <div class="flex items-center gap-2 p-3 bg-slate-950/80 rounded-xl border border-slate-800">
                        <i class="fa-solid fa-hard-drive text-amber-400"></i>
                        <div><div class="text-[10px] text-slate-400 uppercase">Penyimpanan SSD</div><div class="text-xs font-semibold text-white">${laptop.ssd_gb || '-'} GB</div></div>
                    </div>
                    <div class="flex items-center gap-2 p-3 bg-slate-950/80 rounded-xl border border-slate-800">
                        <i class="fa-solid fa-desktop text-indigo-400"></i>
                        <div><div class="text-[10px] text-slate-400 uppercase">Ukuran Layar</div><div class="text-xs font-semibold text-white">${laptop.layar_inci ? laptop.layar_inci + '"' : '15.6"'}</div></div>
                    </div>
                    <div class="flex items-center gap-2 p-3 bg-slate-950/80 rounded-xl border border-slate-800">
                        <i class="fa-solid fa-gauge-high text-pink-400"></i>
                        <div><div class="text-[10px] text-slate-400 uppercase">Refresh Rate</div><div class="text-xs font-semibold text-white">${laptop.refresh_rate ? laptop.refresh_rate + ' Hz' : '144 Hz'}</div></div>
                    </div>
                `;
            }

            renderModalSentimentSource(sentData);
            renderModalSentimentChart(sentData);
            renderComplaintSummary(sentData);
            renderModalIssueTags(sentData);
        } else {
            showToast(sentData.error || "Gagal memuat detail laptop.", "error");
        }
    } catch (err) {
        console.error("Error product detail:", err);
    }
}

function renderModalSentimentSource(sentData) {
    const sourceEl = document.getElementById("modal-sentiment-source");
    if (!sourceEl) return;

    sourceEl.classList.remove("hidden", "bg-amber-950/40", "border-amber-800/60", "text-amber-300",
        "bg-cyan-950/50", "border-cyan-700/70", "text-cyan-200");
    if (sentData.is_global_fallback) {
        sourceEl.classList.add("bg-amber-950/40", "border-amber-800/60", "text-amber-300");
        sourceEl.textContent = "Data menggunakan fallback sentimen pasar global karena belum ditemukan ulasan yang cocok dengan seri laptop ini.";
        return;
    }

    const seriesNames = {
        loq: "LOQ", tuf: "TUF", rog: "ROG", gf63: "GF63",
        "ideapad gaming": "IdeaPad Gaming"
    };
    const rawSeries = sentData.matched_series || sentData.laptop?.nama || "Laptop";
    const series = seriesNames[String(rawSeries).toLowerCase()]
        || String(rawSeries).replace(/\b\w/g, letter => letter.toUpperCase());
    sourceEl.classList.add("bg-cyan-950/50", "border-cyan-700/70", "text-cyan-200");
    sourceEl.textContent = `Analisis Spesifik Seri ${series} — Berdasarkan ${sentData.total_ulasan || 0} ulasan pengguna`;
}

function renderModalSentimentChart(sentData) {
    const canvas = document.getElementById("chart-modal-sentiment");
    if (!canvas || typeof Chart === "undefined") return;

    const aspectData = sentData.sentiment_by_aspect || [];
    const labels = aspectData.map(aspect => String(aspect.aspek || "Umum").toUpperCase());
    const datasets = [
        { label: "Positif", key: "positif", color: "rgba(16, 185, 129, 0.8)" },
        { label: "Netral", key: "netral", color: "rgba(148, 163, 184, 0.65)" },
        { label: "Negatif", key: "negatif", color: "rgba(244, 63, 94, 0.8)" }
    ];

    GamerGearState.charts.modalAspectChart = new Chart(canvas, {
        type: "bar",
        data: {
            labels: labels.length ? labels : ["BELUM ADA DATA"],
            datasets: datasets.map(dataset => ({
                label: dataset.label,
                data: aspectData.length ? aspectData.map(aspect => aspect[dataset.key] || 0) : [0],
                backgroundColor: dataset.color,
                borderRadius: 5
            }))
        },
        options: {
            indexAxis: "y",
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { labels: { color: "#cbd5e1", boxWidth: 10, font: { size: 10 } } }
            },
            scales: {
                x: {
                    stacked: true,
                    grid: { color: "rgba(51, 65, 85, 0.4)" },
                    ticks: { color: "#94a3b8", precision: 0 }
                },
                y: {
                    stacked: true,
                    grid: { display: false },
                    ticks: { color: "#e2e8f0", font: { size: 10 } }
                }
            }
        }
    });
}

function renderComplaintSummary(sentData) {
    const summaryEl = document.getElementById("modal-complaint-summary");
    const topIssuesEl = document.getElementById("modal-top-issues");
    const keywordsEl = document.getElementById("modal-complaint-keywords");
    const examplesEl = document.getElementById("modal-complaint-examples");

    if (summaryEl) summaryEl.textContent = sentData.rangkuman_isu || "Belum ada rangkuman keluhan.";
    if (topIssuesEl) {
        topIssuesEl.innerHTML = (sentData.top_isu || []).map(issue => `
            <span class="rounded-full border border-rose-800/70 bg-rose-950/50 px-2.5 py-1 text-[11px] font-semibold text-rose-200">
                ${escapeHTML(String(issue.aspek || "Isu").toLowerCase() === "umum" ? "Keluhan umum" : String(issue.aspek || "Isu"))} • ${Math.round(issue.persentase || 0)}%
            </span>
        `).join("");
    }
    if (keywordsEl) {
        keywordsEl.innerHTML = (sentData.kata_kunci_keluhan || []).map(keyword => `
            <span class="rounded-md bg-slate-800 px-2 py-1 text-[10px] text-slate-300">#${escapeHTML(String(keyword))}</span>
        `).join("");
    }
    if (examplesEl) {
        const examples = sentData.contoh_keluhan || [];
        examplesEl.innerHTML = examples.length ? `
            <h6 class="text-[11px] font-bold text-slate-400 uppercase tracking-wider mb-2">Kutipan Keluhan Pengguna</h6>
            ${examples.map(example => `
                <blockquote class="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                    <p class="text-xs italic leading-relaxed text-slate-300">“${escapeHTML(String(example.teks_asli || ""))}”</p>
                    <span class="mt-2 inline-flex rounded-full border border-slate-700 bg-slate-800 px-2 py-0.5 text-[9px] font-semibold text-cyan-300">${escapeHTML(String(example.sumber || "Sumber tidak diketahui"))}</span>
                </blockquote>
            `).join("")}
        ` : "";
    }
}

function renderModalIssueTags(sentData) {
    const tagsEl = document.getElementById("modal-issue-tags");
    const fallbackNoteEl = document.getElementById("modal-issues-fallback-note");
    const globalIssuesEl = document.getElementById("modal-global-issues");
    if (!tagsEl) return;

    if (!sentData.is_global_fallback) {
        if (globalIssuesEl) globalIssuesEl.classList.add("hidden");
        tagsEl.innerHTML = "";
        return;
    }
    if (globalIssuesEl) globalIssuesEl.classList.remove("hidden");
    if (fallbackNoteEl) fallbackNoteEl.classList.remove("hidden");
    const issues = sentData.issue_tags || [];

    if (issues.length === 0) {
        tagsEl.innerHTML = '<p class="text-xs text-slate-400">Belum ada isu spesifik yang teridentifikasi dari ulasan model ini.</p>';
        return;
    }

    tagsEl.innerHTML = issues.map(issue => `
        <span class="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-950/70 px-3 py-2 text-xs font-medium text-slate-200">
            <i class="fa-solid fa-triangle-exclamation text-amber-400"></i>
            <span>${escapeHTML(issue.label)}</span>
            <span class="text-slate-500">${issue.jumlah_ulasan} ulasan</span>
        </span>
    `).join("");
}

function closeProductDetail() {
    const modal = document.getElementById("product-detail-modal");
    if (modal) modal.classList.add("hidden");
    if (GamerGearState.charts.modalAspectChart) {
        GamerGearState.charts.modalAspectChart.destroy();
        GamerGearState.charts.modalAspectChart = null;
    }
    document.body.classList.remove("overflow-hidden");
}

// =============================================================================
// 9. Modal Wishlist & Komparasi Antar Laptop (GET /api/compare?ids=...)
// =============================================================================

async function openWishlistModal() {
    const modal = document.getElementById("wishlist-modal");
    if (!modal) return;

    modal.classList.remove("hidden");
    document.body.classList.add("overflow-hidden");
    renderWishlistModal();
}

function closeWishlistModal() {
    const modal = document.getElementById("wishlist-modal");
    if (modal) modal.classList.add("hidden");
    document.body.classList.remove("overflow-hidden");
}

async function renderWishlistModal() {
    const container = document.getElementById("wishlist-compare-container");
    const emptyState = document.getElementById("wishlist-empty-state");
    const analysisBox = document.getElementById("wishlist-analysis-box");
    if (!container) return;

    const ids = GamerGearState.wishlist;

    if (!ids || ids.length === 0) {
        container.innerHTML = "";
        if (emptyState) emptyState.classList.remove("hidden");
        if (analysisBox) analysisBox.classList.add("hidden");
        return;
    }

    if (emptyState) emptyState.classList.add("hidden");

    // Jika hanya 1 item di wishlist, ambil data langsung dari katalog
    if (ids.length === 1) {
        if (analysisBox) analysisBox.classList.add("hidden");
        let item = GamerGearState.catalogLaptops.find(l => l.id === ids[0]);
        if (!item) {
            container.innerHTML = `<div class="p-8 text-center text-slate-400"><i class="fa-solid fa-spinner fa-spin mr-2"></i> Memuat laptop...</div>`;
            try {
                const res = await fetch(`/api/sentiment/${ids[0]}`);
                const d = await res.json();
                item = d.laptop;
            } catch (e) { }
        }

        container.innerHTML = `
            <div class="col-span-full mb-4 p-4 rounded-xl bg-cyan-950/40 border border-cyan-800/60 text-cyan-200 text-xs flex items-center gap-3">
                <i class="fa-solid fa-circle-info text-base text-cyan-400"></i>
                <span>Kamu memiliki 1 laptop di Wishlist. Tambahkan minimal 1 laptop lagi dari katalog untuk melihat <strong>perbandingan berdampingan secara otomatis</strong>!</span>
            </div>
            <div class="max-w-md mx-auto p-6 rounded-2xl bg-slate-900 border border-slate-800 shadow-xl">
                <div class="flex justify-between items-start gap-2 mb-3">
                    <span class="text-xs font-bold text-cyan-400 uppercase tracking-wider">${item ? item.merek : 'GAMING'}</span>
                    <button onclick="removeFromWishlist(${ids[0]})" class="text-slate-500 hover:text-rose-400 text-xs transition"><i class="fa-solid fa-trash-can mr-1"></i> Hapus</button>
                </div>
                <h4 class="font-bold text-white text-lg">${item ? item.nama : 'Laptop #' + ids[0]}</h4>
                <div class="mt-4 flex gap-2">
                    <button onclick="closeWishlistModal(); openProductDetail(${ids[0]})" class="flex-1 py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold transition">Lihat Detail Spesifikasi</button>
                </div>
            </div>
        `;
        return;
    }

    // Jika 2 atau lebih, panggil endpoint perbandingan: GET /api/compare?ids=1,2,...
    container.innerHTML = `<div class="col-span-full p-12 text-center text-slate-400"><i class="fa-solid fa-spinner fa-spin text-2xl mb-2 text-cyan-400 block"></i> Memuat perbandingan komprehensif...</div>`;

    try {
        const response = await fetch(`/api/compare?ids=${ids.join(",")}`);
        const data = await response.json();

        if (response.ok && data.success) {
            const laptops = data.data || [];
            const analysis = data.analysis || {};

            // Render Kotak Analisis Komparasi (Cheapest, Highest Performance, Best Value)
            if (analysisBox) {
                analysisBox.classList.remove("hidden");
                analysisBox.innerHTML = `
                    <div class="grid grid-cols-1 md:grid-cols-3 gap-3 p-4 rounded-2xl bg-slate-950/90 border border-slate-800 mb-6">
                        <div class="p-3 rounded-xl bg-slate-900 border border-slate-800/80 flex items-center gap-3">
                            <span class="size-10 rounded-xl bg-emerald-950/80 border border-emerald-800 flex items-center justify-center text-emerald-400 shrink-0"><i class="fa-solid fa-wallet"></i></span>
                            <div>
                                <div class="text-[10px] text-slate-400 uppercase font-semibold">Paling Terjangkau</div>
                                <div class="text-xs font-bold text-white truncate max-w-[180px]">${analysis.cheapest ? analysis.cheapest.nama : '-'}</div>
                                <div class="text-xs font-mono text-emerald-400">${analysis.cheapest ? analysis.cheapest.harga : '-'}</div>
                            </div>
                        </div>
                        <div class="p-3 rounded-xl bg-slate-900 border border-slate-800/80 flex items-center gap-3">
                            <span class="size-10 rounded-xl bg-purple-950/80 border border-purple-800 flex items-center justify-center text-purple-400 shrink-0"><i class="fa-solid fa-bolt"></i></span>
                            <div>
                                <div class="text-[10px] text-slate-400 uppercase font-semibold">Performa Tertinggi</div>
                                <div class="text-xs font-bold text-white truncate max-w-[180px]">${analysis.highest_performance ? analysis.highest_performance.nama : '-'}</div>
                                <div class="text-xs font-mono text-purple-400">Tier ${analysis.highest_performance ? analysis.highest_performance.tier_performa : '-'}</div>
                            </div>
                        </div>
                        <div class="p-3 rounded-xl bg-slate-900 border border-slate-800/80 flex items-center gap-3">
                            <span class="size-10 rounded-xl bg-cyan-950/80 border border-cyan-800 flex items-center justify-center text-cyan-400 shrink-0"><i class="fa-solid fa-scale-balanced"></i></span>
                            <div>
                                <div class="text-[10px] text-slate-400 uppercase font-semibold">Best Value Deal</div>
                                <div class="text-xs font-bold text-white truncate max-w-[180px]">${analysis.best_value ? analysis.best_value.nama : '-'}</div>
                                <div class="text-xs font-mono text-cyan-400">Skor Value: ${analysis.best_value ? analysis.best_value.skor_value : '-'}</div>
                            </div>
                        </div>
                    </div>
                `;
            }

            // Grid Perbandingan Kolom Modern (Bukan Table HTML Kuno)
            container.className = `grid grid-cols-1 md:grid-cols-${Math.min(laptops.length, 4)} gap-4`;
            container.innerHTML = laptops.map(lap => {
                const isCheapest = analysis.cheapest && analysis.cheapest.id === lap.id;
                const isHighest = analysis.highest_performance && analysis.highest_performance.id === lap.id;
                const isBestVal = analysis.best_value && analysis.best_value.id === lap.id;

                return `
                    <div class="flex flex-col justify-between rounded-2xl border ${isBestVal ? 'border-cyan-500/80 shadow-cyan-950/30' : 'border-slate-800'} bg-slate-900/90 p-5 shadow-xl relative backdrop-blur">
                        ${isBestVal ? `<div class="absolute -top-3 right-4 px-3 py-0.5 rounded-full bg-cyan-500 text-slate-950 text-[10px] font-black uppercase tracking-wider shadow">Best Value</div>` : ''}
                        ${isCheapest && !isBestVal ? `<div class="absolute -top-3 right-4 px-3 py-0.5 rounded-full bg-emerald-500 text-slate-950 text-[10px] font-black uppercase tracking-wider shadow">Termurah</div>` : ''}
                        
                        <div>
                            <div class="flex items-center justify-between text-xs text-slate-400 mb-2">
                                <span class="font-bold text-cyan-400 uppercase tracking-widest text-[10px]">${lap.merek}</span>
                                <button onclick="removeFromWishlist(${lap.id})" class="text-slate-500 hover:text-rose-400 transition" title="Hapus dari Wishlist">
                                    <i class="fa-solid fa-trash-can"></i>
                                </button>
                            </div>
                            <h4 class="font-bold text-white text-base leading-snug line-clamp-2 mb-3" title="${lap.nama}">
                                ${lap.nama}
                            </h4>
                            <div class="text-xl font-black text-white font-mono mb-4">
                                ${lap.harga_listing_formatted}
                            </div>

                            <!-- Baris Spesifikasi Perbandingan -->
                            <div class="space-y-2 text-xs divide-y divide-slate-800/80 bg-slate-950/60 p-3.5 rounded-xl border border-slate-800">
                                <div class="pt-1.5 flex justify-between">
                                    <span class="text-slate-400">CPU</span>
                                    <span class="font-semibold text-white text-right truncate max-w-[160px]">${lap.cpu}</span>
                                </div>
                                <div class="pt-1.5 flex justify-between">
                                    <span class="text-slate-400">GPU</span>
                                    <span class="font-semibold text-white text-right truncate max-w-[160px]">${lap.gpu}</span>
                                </div>
                                <div class="pt-1.5 flex justify-between">
                                    <span class="text-slate-400">RAM / SSD</span>
                                    <span class="font-semibold text-white">${lap.ram_gb}GB / ${lap.ssd_gb}GB</span>
                                </div>
                                <div class="pt-1.5 flex justify-between">
                                    <span class="text-slate-400">Layar & Hz</span>
                                    <span class="font-semibold text-white">${lap.layar_inci ? lap.layar_inci + '"' : '15.6"'} · ${lap.refresh_rate || 144}Hz</span>
                                </div>
                                <div class="pt-1.5 flex justify-between">
                                    <span class="text-slate-400">Skor Value</span>
                                    <span class="font-semibold ${lap.skor_value > 0 ? 'text-emerald-400' : 'text-slate-300'} font-mono">${lap.skor_value || 0}</span>
                                </div>
                                <div class="pt-1.5 flex justify-between">
                                    <span class="text-slate-400">Tier Performa</span>
                                    <span class="font-semibold text-purple-400 font-mono">Tier ${lap.tier_performa || 0}</span>
                                </div>
                            </div>
                        </div>

                        <div class="mt-4 pt-3 border-t border-slate-800">
                            <button onclick="closeWishlistModal(); openProductDetail(${lap.id})" class="w-full py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-xs font-semibold transition">
                                Lihat Isu Ulasan
                            </button>
                        </div>
                    </div>
                `;
            }).join("");

        } else {
            container.innerHTML = `<div class="col-span-full p-8 text-center text-rose-400">${data.error || "Gagal memuat perbandingan."}</div>`;
        }
    } catch (err) {
        console.error("Error compare:", err);
        container.innerHTML = `<div class="col-span-full p-8 text-center text-rose-400">Terjadi kesalahan jaringan saat membandingkan laptop.</div>`;
    }
}

// =============================================================================
// 10. Floating Chatbot "Spec Advisor" (POST /api/chat)
// =============================================================================

function toggleChatWidget() {
    const chatBox = document.getElementById("chatbot-box");
    const toggleBtn = document.getElementById("chatbot-toggle-btn");
    const chatInput = document.getElementById("chat-user-input");

    if (!chatBox) return;

    if (chatBox.classList.contains("hidden")) {
        chatBox.classList.remove("hidden");
        if (chatInput) chatInput.focus();
    } else {
        chatBox.classList.add("hidden");
    }
}

function sendQuickChip(chipText) {
    const input = document.getElementById("chat-user-input");
    if (input) {
        input.value = chipText;
        handleSendMessage();
    }
}

async function handleSendMessage(e) {
    if (e) e.preventDefault();

    const input = document.getElementById("chat-user-input");
    const messagesContainer = document.getElementById("chat-messages");
    const btnSend = document.getElementById("chat-send-btn");

    if (!input || !messagesContainer) return;

    const message = input.value.trim();
    if (!message) return;

    // Tambahkan balon pesan pengguna
    appendChatMessage("user", message);
    input.value = "";

    // Tampilkan indikator mengetik
    const typingId = appendChatTyping();
    messagesContainer.scrollTop = messagesContainer.scrollHeight;

    if (btnSend) btnSend.disabled = true;

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message })
        });

        const data = await response.json();
        removeChatTyping(typingId);

        if (response.ok && data.success) {
            appendChatMessage("ai", data.response);
        } else {
            appendChatMessage("ai", data.error || "Maaf, terjadi kendala teknis saat memproses pesanmu.");
        }
    } catch (err) {
        console.error("Error chat:", err);
        removeChatTyping(typingId);
        appendChatMessage("ai", "Maaf, koneksi terputus. Pastikan server lokal berjalan.");
    } finally {
        if (btnSend) btnSend.disabled = false;
        messagesContainer.scrollTop = messagesContainer.scrollHeight;
    }
}

function appendChatMessage(sender, text) {
    const container = document.getElementById("chat-messages");
    if (!container) return;

    const bubble = document.createElement("div");

    if (sender === "user") {
        bubble.className = "flex justify-end mb-3";
        bubble.innerHTML = `
            <div class="max-w-[85%] rounded-2xl rounded-tr-sm bg-gradient-to-r from-cyan-600 to-indigo-600 p-3 text-xs sm:text-sm text-white shadow-md">
                ${escapeHTML(text)}
            </div>
        `;
    } else {
        bubble.className = "flex justify-start mb-3";
        // Parse markdown ringan sederhana (bold, list)
        const formatted = formatChatMarkdown(text);
        bubble.innerHTML = `
            <div class="flex items-start gap-2 max-w-[90%]">
                <span class="size-7 rounded-lg bg-cyan-950 border border-cyan-800 text-cyan-400 flex items-center justify-center text-xs shrink-0 mt-0.5">
                    <i class="fa-solid fa-robot"></i>
                </span>
                <div class="rounded-2xl rounded-tl-sm bg-slate-800/90 border border-slate-700/60 p-3.5 text-xs sm:text-sm text-slate-200 shadow-md space-y-1.5 leading-relaxed">
                    ${formatted}
                </div>
            </div>
        `;
    }

    container.appendChild(bubble);
    container.scrollTop = container.scrollHeight;
}

function appendChatTyping() {
    const container = document.getElementById("chat-messages");
    if (!container) return null;

    const id = "typing-" + Date.now();
    const typing = document.createElement("div");
    typing.id = id;
    typing.className = "flex justify-start mb-3";
    typing.innerHTML = `
        <div class="flex items-start gap-2">
            <span class="size-7 rounded-lg bg-cyan-950 border border-cyan-800 text-cyan-400 flex items-center justify-center text-xs shrink-0">
                <i class="fa-solid fa-robot"></i>
            </span>
            <div class="rounded-2xl bg-slate-800/80 border border-slate-700/60 px-4 py-2.5 text-xs text-slate-400 flex items-center gap-1.5">
                <span class="size-1.5 rounded-full bg-cyan-400 animate-pulse"></span>
                <span class="size-1.5 rounded-full bg-cyan-400 animate-pulse delay-150"></span>
                <span class="size-1.5 rounded-full bg-cyan-400 animate-pulse delay-300"></span>
            </div>
        </div>
    `;
    container.appendChild(typing);
    return id;
}

function removeChatTyping(id) {
    if (!id) return;
    const el = document.getElementById(id);
    if (el) el.remove();
}

function escapeHTML(str) {
    return str.replace(/[&<>'"]/g, tag => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        "'": '&#39;',
        '"': '&quot;'
    }[tag] || tag));
}

function formatChatMarkdown(text) {
    if (!text) return "";
    let html = escapeHTML(text);

    // Bold: **teks**
    html = html.replace(/\*\*(.*?)\*\*/g, '<strong class="text-white font-bold">$1</strong>');
    // Italic: *teks*
    html = html.replace(/\*(.*?)\*/g, '<em class="text-cyan-300">$1</em>');
    // Baris baru menjadi <br>
    html = html.replace(/\n/g, '<br>');
    // Bullet list: • atau -
    html = html.replace(/•\s+(.*?)(?=<br>|$)/g, '<div class="flex items-start gap-1.5 my-1"><span class="text-cyan-400 shrink-0">•</span><span>$1</span></div>');

    return html;
}

// =============================================================================
// 10.5 Custom R-Dropdown Component Engine (GamerGear Dark Slate & Cyan Theme)
// =============================================================================

function positionDropdownPanel(panel, anchor) {
    const rect = anchor.getBoundingClientRect();
    panel.style.position = "fixed";
    panel.style.left = `${rect.left}px`;
    panel.style.top = `${rect.bottom + 6}px`;
    panel.style.right = "auto";
    panel.style.width = `${rect.width}px`;
    panel.style.marginTop = "0";
    panel.dropdownAnchor = anchor;
    document.body.appendChild(panel);
}

function repositionOpenDropdowns() {
    document.querySelectorAll(".r-dropdown-panel.open").forEach(panel => {
        if (panel.dropdownAnchor && panel.dropdownAnchor.isConnected) {
            const rect = panel.dropdownAnchor.getBoundingClientRect();
            panel.style.left = `${rect.left}px`;
            panel.style.top = `${rect.bottom + 6}px`;
            panel.style.width = `${rect.width}px`;
        }
    });
}

function closeAllCustomDropdowns() {
    document.querySelectorAll(".r-dropdown-panel.open").forEach(panel => {
        panel.classList.remove("open");
        panel.classList.add("hidden");
    });
    document.querySelectorAll(".r-dropdown-icon.rotate-180").forEach(icon => {
        icon.classList.remove("rotate-180", "text-cyan-400", "text-indigo-400", "text-purple-400");
    });
    document.querySelectorAll(".r-dropdown-trigger.ring-1, .r-dropdown-trigger.ring-2").forEach(btn => {
        btn.classList.remove("border-cyan-500/60", "ring-1", "ring-2", "ring-cyan-500/20", "ring-cyan-500/30");
    });
    document.querySelectorAll(".r-dropdown-container.is-open, .r-combobox-wrapper.is-open").forEach(container => {
        container.classList.remove("is-open");
        container.style.zIndex = "";
    });
}

function initCustomDropdown(selectEl) {
    if (!selectEl) return;

    // Ambil atau buat kontainer kustom dropdown
    let container = selectEl.parentElement.querySelector(`.r-dropdown-container[data-target="${selectEl.id}"]`);
    if (!container) {
        container = document.createElement("div");
        container.className = "r-dropdown-container relative w-full";
        container.setAttribute("data-target", selectEl.id);
        selectEl.classList.add("hidden");
        selectEl.parentElement.insertBefore(container, selectEl.nextSibling);
    }

    const options = Array.from(selectEl.options);
    const selectedOption = options.find(o => o.selected) || options[0];
    const initialText = selectedOption ? selectedOption.textContent : "Pilih opsi";

    const triggerClasses = "flex min-h-[50px] w-full items-center justify-between gap-2 rounded-xl border border-slate-700/80 bg-slate-950 px-4 py-3.5 text-left text-sm font-medium text-slate-100 hover:border-cyan-400/70 focus:outline-none transition-all duration-150";

    container.innerHTML = `
        <button type="button" class="r-dropdown-trigger ${triggerClasses}">
            <span class="r-dropdown-label truncate text-slate-200">${initialText}</span>
            <i class="fa-solid fa-chevron-down r-dropdown-icon text-xs text-slate-400 transition-transform duration-200"></i>
        </button>
        <div class="r-dropdown-panel hidden absolute left-0 right-0 top-full mt-1.5 z-[999] max-h-[300px] overflow-y-auto rounded-xl p-1.5 custom-scrollbar">
            ${options.map(opt => `
                <div class="r-dropdown-item group relative flex min-h-[46px] w-full cursor-pointer select-none items-center justify-between rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors ${opt.selected ? 'bg-slate-800 text-white font-semibold' : 'text-slate-300'}" data-value="${opt.value}">
                    <span class="truncate">${opt.textContent}</span>
                    ${opt.selected ? '<i class="fa-solid fa-check text-xs text-cyan-400 shrink-0 ml-2"></i>' : ''}
                </div>
            `).join("")}
        </div>
    `;

    const triggerBtn = container.querySelector(".r-dropdown-trigger");
    const panel = container.querySelector(".r-dropdown-panel");
    const icon = container.querySelector(".r-dropdown-icon");
    const labelSpan = container.querySelector(".r-dropdown-label");

    triggerBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const isOpen = panel.classList.contains("open");
        closeAllCustomDropdowns();
        if (!isOpen) {
            container.classList.add("is-open");
            container.style.zIndex = "60";

            positionDropdownPanel(panel, triggerBtn);
            panel.classList.remove("hidden");
            panel.classList.add("open");
            icon.classList.add("rotate-180", "text-cyan-400");
            triggerBtn.classList.add("border-cyan-500/60", "ring-1", "ring-cyan-500/30");
        }
    });

    container.querySelectorAll(".r-dropdown-item").forEach(item => {
        item.addEventListener("click", (e) => {
            e.stopPropagation();
            const val = item.getAttribute("data-value");
            selectEl.value = val;
            labelSpan.textContent = item.querySelector("span").textContent;

            panel.querySelectorAll(".r-dropdown-item").forEach(i => {
                const isCur = i.getAttribute("data-value") === val;
                i.className = `r-dropdown-item group relative flex min-h-[46px] w-full cursor-pointer select-none items-center justify-between rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors ${isCur ? 'bg-slate-800 text-white font-semibold' : 'text-slate-300'}`;
                const checkIcon = i.querySelector(".fa-check");
                if (isCur && !checkIcon) {
                    const chk = document.createElement("i");
                    chk.className = "fa-solid fa-check text-xs text-cyan-400 shrink-0 ml-2";
                    i.appendChild(chk);
                } else if (!isCur && checkIcon) {
                    checkIcon.remove();
                }
            });

            closeAllCustomDropdowns();
            selectEl.dispatchEvent(new Event("change", { bubbles: true }));
        });
    });
}

function initSearchableDropdown(inputEl, items = []) {
    if (!inputEl) return;

    let container = inputEl.closest(".r-combobox-wrapper");
    if (!container) {
        container = document.createElement("div");
        container.className = "relative r-combobox-wrapper w-full";
        inputEl.parentElement.insertBefore(container, inputEl);
        container.appendChild(inputEl);
    }

    inputEl.removeAttribute("list");
    inputEl.setAttribute("autocomplete", "off");

    let chevronBtn = container.querySelector(".r-searchable-chevron");
    if (!chevronBtn) {
        chevronBtn = document.createElement("button");
        chevronBtn.type = "button";
        chevronBtn.tabIndex = -1;
        chevronBtn.className = "r-searchable-chevron absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-cyan-400 focus:outline-none transition-colors";
        chevronBtn.innerHTML = `<i class="fa-solid fa-chevron-down r-dropdown-icon text-xs transition-transform duration-200"></i>`;
        container.appendChild(chevronBtn);
    }
    const icon = chevronBtn.querySelector(".r-dropdown-icon");

    let panel = container.querySelector(".r-dropdown-panel");
    if (!panel) {
        panel = document.createElement("div");
        panel.className = "r-dropdown-panel hidden absolute left-0 right-0 top-full mt-1.5 z-[999] max-h-[300px] overflow-y-auto rounded-xl p-1.5 custom-scrollbar";
        container.appendChild(panel);
    }

    function renderItems(filterQuery = "") {
        const query = (filterQuery || "").toLowerCase().trim();
        const currentVal = (inputEl.value || "").toLowerCase().trim();

        let filtered = items;
        if (query) {
            filtered = items.filter(it => it.toLowerCase().includes(query));
        } else {
            filtered = items.slice(0, 80);
        }

        if (filtered.length === 0) {
            panel.innerHTML = `
                <div class="px-3 py-3 text-center text-xs text-slate-400">
                    <p class="font-medium text-slate-300">Tidak ada komponen yang cocok persis.</p>
                    <p class="text-[11px] text-slate-500 mt-0.5">Kamu tetap bisa memakai nama ini untuk pengecekan.</p>
                </div>
            `;
            return;
        }

        panel.innerHTML = filtered.map(item => {
            const isSelected = (currentVal && item.toLowerCase() === currentVal);
            return `
                <div class="r-dropdown-item group relative flex min-h-[46px] w-full cursor-pointer select-none items-center justify-between rounded-lg px-3 py-2.5 text-left text-sm font-medium transition-colors ${isSelected ? 'bg-slate-800 text-white font-semibold' : 'text-slate-300'}" data-value="${escapeHTML(item)}">
                    <span class="truncate">${escapeHTML(item)}</span>
                    ${isSelected ? '<i class="fa-solid fa-check text-xs text-cyan-400 shrink-0 ml-2"></i>' : ''}
                </div>
            `;
        }).join("");

        panel.querySelectorAll(".r-dropdown-item").forEach(itemEl => {
            itemEl.addEventListener("mousedown", (e) => {
                e.preventDefault();
                const val = itemEl.getAttribute("data-value");
                inputEl.value = val;
                closeAllCustomDropdowns();
                inputEl.dispatchEvent(new Event("change", { bubbles: true }));
                inputEl.dispatchEvent(new Event("input", { bubbles: true }));
            });
        });
    }

    function openPanel() {
        if (panel.classList.contains("open")) return;
        closeAllCustomDropdowns();
        renderItems(inputEl.value);

        container.classList.add("is-open");
        container.style.zIndex = "60";

        positionDropdownPanel(panel, inputEl);
        panel.classList.remove("hidden");
        panel.classList.add("open");
        if (icon) icon.classList.add("rotate-180", "text-cyan-400");
    }

    inputEl.addEventListener("focus", () => {
        openPanel();
    });

    inputEl.addEventListener("input", () => {
        if (!panel.classList.contains("open")) {
            openPanel();
        } else {
            renderItems(inputEl.value);
        }
    });

    chevronBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (panel.classList.contains("open")) {
            closeAllCustomDropdowns();
        } else {
            inputEl.focus();
            openPanel();
        }
    });
}

function initAllCustomDropdowns() {
    const selects = [
        "check-ram-gb",
        "filter-merek",
        "filter-ram",
        "filter-sort",
        "pred-ram",
        "pred-ssd",
        "pred-refresh",
        "pred-tier"
    ];
    selects.forEach(id => {
        const el = document.getElementById(id);
        if (el) initCustomDropdown(el);
    });
}

// =============================================================================
// 11. Event Listeners & Bootstrapping
// =============================================================================

document.addEventListener("DOMContentLoaded", () => {
    window.addEventListener("scroll", repositionOpenDropdowns, true);
    window.addEventListener("resize", repositionOpenDropdowns);

    const screenInput = document.getElementById("pred-screen");
    document.querySelectorAll("[data-screen-step]").forEach(button => {
        button.addEventListener("click", () => {
            if (!(screenInput instanceof HTMLInputElement)) return;

            if (button.dataset.screenStep === "up") {
                screenInput.stepUp();
            } else {
                screenInput.stepDown();
            }
            screenInput.dispatchEvent(new Event("input", { bubbles: true }));
            screenInput.dispatchEvent(new Event("change", { bubbles: true }));
            screenInput.focus();
        });
    });

    // 1. Muat Wishlist dari LocalStorage
    loadWishlist();

    // 2. Inisialisasi Custom Dropdowns bergaya r-dropdown
    initAllCustomDropdowns();

    // 3. Muat Opsi Dropdown / Datalist Game & Spek
    loadFilterOptions();

    // 4. Muat Katalog Laptop Default
    loadCatalog();

    // 5. Inisialisasi Grafik Analitik Pasar
    initMarketAnalytics();

    // 6. Daftarkan Event Listener Form Cek Game
    const gameForm = document.getElementById("form-check-game");
    if (gameForm) {
        gameForm.addEventListener("submit", handleGameCheck);
    }

    // 7. Daftarkan Event Listener Filter Katalog
    const btnApplyFilter = document.getElementById("btn-apply-filter");
    if (btnApplyFilter) {
        btnApplyFilter.addEventListener("click", () => loadCatalog(true));
    }

    const searchInput = document.getElementById("filter-search");
    if (searchInput) {
        let debounceTimer;
        searchInput.addEventListener("input", () => {
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => loadCatalog(true), 400);
        });
    }

    const sortSelect = document.getElementById("filter-sort");
    if (sortSelect) {
        sortSelect.addEventListener("change", () => loadCatalog(true));
    }

    const merekSelect = document.getElementById("filter-merek");
    if (merekSelect) {
        merekSelect.addEventListener("change", () => loadCatalog(true));
    }

    const ramSelect = document.getElementById("filter-ram");
    if (ramSelect) {
        ramSelect.addEventListener("change", () => loadCatalog(true));
    }

    // 8. Daftarkan Event Listener Form Prediksi Harga
    const predictForm = document.getElementById("form-predict-price");
    if (predictForm) {
        predictForm.addEventListener("submit", handlePredictPrice);
    }

    // 9. Daftarkan Event Listener Chatbot
    const chatForm = document.getElementById("chat-form");
    if (chatForm) {
        chatForm.addEventListener("submit", handleSendMessage);
    }

    // Klik di luar dropdown untuk menutup r-dropdown panel
    document.addEventListener("click", (e) => {
        if (!e.target.closest(".r-dropdown-container") && !e.target.closest(".r-combobox-wrapper")) {
            closeAllCustomDropdowns();
        }
    });

    // ESC untuk menutup modal apapun atau r-dropdown panel
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            closeAllCustomDropdowns();
            closeProductDetail();
            closeWishlistModal();
        }
    });
});
