import json
import os
import re
import threading
import time
import uuid

import customtkinter as ctk
import pandas as pd
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By

DEFAULT_CONFIG = {
    "filament_gram_price": 0.35,
    "hourly_print_rate": 30.0,
    "fixed_cost": 20.0,
    "profit_margin": 1.5,
    "default_count": 10,
    "headless": False,
}

COLOR_BG = "#0D0D0D"
COLOR_CARD = "#1A1A1A"
COLOR_ACCENT = "#00E5FF"
COLOR_TEXT_DIM = "#888888"
COLOR_TERMINAL_BG = "#000000"
COLOR_TERMINAL_TXT = "#00FF41"


def load_config(path: str = "config.json") -> dict:
    cfg = DEFAULT_CONFIG.copy()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
    return cfg


def is_reliable(weight: float, hours: float) -> bool:
    """Gramaj ve süre makul aralıkta mı?"""
    return 5 < weight <= 2000 and 0.1 < hours <= 48


def calculate_price(weight: float, hours: float, cfg: dict) -> int:
    material_cost = weight * float(cfg["filament_gram_price"])
    print_cost = hours * float(cfg["hourly_print_rate"])
    total_cost = material_cost + print_cost + float(cfg["fixed_cost"])
    sale_price = total_cost * float(cfg["profit_margin"])
    return int(round(sale_price / 5) * 5)


def create_trendyol_row(product_data: dict, cfg: dict) -> dict:
    price = calculate_price(product_data["weight"], product_data["hours"], cfg)
    barcode = f"3D-{uuid.uuid4().hex[:12].upper()}"
    return {
        "Barkod": barcode,
        "Model Kodu": barcode,
        "Marka": "Diğer",
        "Kategori": "Ev Dekorasyon > Biblo",
        "Ürün Adı": f"3D Dekoratif {product_data['title'][:60]}",
        "Ürün Açıklaması": f"PLA malzeme ile üretim tahmini.<br>Kaynak: {product_data['url']}",
        "Piyasa Satış Fiyatı (KDV Dahil)": price + 60,
        "Trendyol Satış Fiyatı (KDV Dahil)": price,
        "Stok Adedi": 10,
        "Stok Kodu": f"STK-{barcode}",
        "KDV Oranı": 20,
        "Desi": 1,
        "Görsel 1": product_data["image"],
        "Sevkiyat Süresi": 3,
    }


def start_driver(headless: bool = False) -> webdriver.Chrome:
    options = Options()
    if headless:
        options.add_argument("--headless=new")
    return webdriver.Chrome(options=options)


def parse_weight_and_hours(text: str) -> tuple[int, float]:
    """Sayfa metninden gramaj ve baskı süresini tahmin eder. Bulunamazsa 0 döner."""
    text = text.lower()
    weights = [float(w) for w in re.findall(r"\b(\d+(?:\.\d+)?)\s*(?:g|gr)\b", text)]
    weights = [w for w in weights if 10 < w < 2000]
    weight = int(max(weights)) if weights else 0

    hours = 0.0
    full_time = re.search(r"\b(\d+)\s*(?:h|sa|hours?)\s*(\d+)\s*(?:mins?|m|dk)\b", text)
    if full_time:
        hours = int(full_time.group(1)) + int(full_time.group(2)) / 60
    else:
        hour_only = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:h|sa|hours?)\b", text)
        if hour_only:
            hours = float(hour_only.group(1))
    return weight, hours


class StatCard(ctk.CTkFrame):
    def __init__(self, parent, title: str, icon: str = "📊"):
        super().__init__(parent, fg_color=COLOR_CARD, corner_radius=10, border_width=1, border_color="#333333")
        self.title_lbl = ctk.CTkLabel(self, text=f"{icon} {title}", font=("Roboto Medium", 12), text_color=COLOR_TEXT_DIM)
        self.title_lbl.pack(pady=(10, 0))
        self.value_lbl = ctk.CTkLabel(self, text="---", font=("Roboto", 24, "bold"), text_color=COLOR_ACCENT)
        self.value_lbl.pack(pady=(0, 10))

    def set_value(self, value: str):
        self.value_lbl.configure(text=value)


class MakerBotApp(ctk.CTk):
    def __init__(self, cfg: dict):
        super().__init__()
        self.cfg = cfg
        ctk.set_appearance_mode("Dark")
        self.title("MAKERBOT // ULTRA v3.0")
        self.geometry("800x650")
        self.configure(fg_color=COLOR_BG)
        self.resizable(False, False)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="ew")
        self.logo_label = ctk.CTkLabel(self.header_frame, text="MAKERBOT // SYSTEMS", font=("Orbitron", 24, "bold"), text_color=COLOR_ACCENT)
        self.logo_label.pack(side="left")
        self.status_label = ctk.CTkLabel(self.header_frame, text="● SYSTEM READY", font=("Consolas", 12), text_color="#00FF41")
        self.status_label.pack(side="right")

        self.control_frame = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=15, border_width=1, border_color="#333333")
        self.control_frame.grid(row=1, column=0, padx=20, pady=10, sticky="ew")

        self.search_entry = ctk.CTkEntry(self.control_frame, width=300, height=40, placeholder_text="ÜRÜN ADI", fg_color="#000000", border_color="#444444", text_color="white")
        self.search_entry.pack(side="left", padx=20, pady=20)

        self.count_entry = ctk.CTkEntry(self.control_frame, width=100, height=40, placeholder_text="ADET", fg_color="#000000", border_color="#444444", text_color="white")
        self.count_entry.insert(0, str(self.cfg["default_count"]))
        self.count_entry.pack(side="left", padx=(0, 20), pady=20)

        self.start_btn = ctk.CTkButton(self.control_frame, text="BAŞLAT", height=40, width=150, fg_color=COLOR_ACCENT, text_color="black", hover_color="#00B2CC", command=self.start_thread)
        self.start_btn.pack(side="right", padx=20, pady=20)

        self.dash_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.dash_frame.grid(row=2, column=0, padx=20, pady=10, sticky="ew")
        self.dash_frame.grid_columnconfigure((0, 1, 2), weight=1)

        self.card_weight = StatCard(self.dash_frame, "GRAMAJ", "⚖️")
        self.card_weight.grid(row=0, column=0, padx=(0, 10), sticky="ew")
        self.card_time = StatCard(self.dash_frame, "SÜRE", "⏱️")
        self.card_time.grid(row=0, column=1, padx=5, sticky="ew")
        self.card_price = StatCard(self.dash_frame, "FİYAT", "💰")
        self.card_price.grid(row=0, column=2, padx=(10, 0), sticky="ew")

        self.log_frame = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=15)
        self.log_frame.grid(row=3, column=0, padx=20, pady=(10, 20), sticky="nsew")
        self.terminal_label = ctk.CTkLabel(self.log_frame, text=">_ SYSTEM TERMINAL", font=("Consolas", 12, "bold"), text_color="#555555")
        self.terminal_label.pack(anchor="w", padx=15, pady=(10, 5))

        self.log_box = ctk.CTkTextbox(self.log_frame, fg_color=COLOR_TERMINAL_BG, text_color=COLOR_TERMINAL_TXT, font=("Consolas", 12), corner_radius=10)
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.progress_bar = ctk.CTkProgressBar(self, height=4, progress_color=COLOR_ACCENT, fg_color="#333333")
        self.progress_bar.grid(row=4, column=0, sticky="ew")
        self.progress_bar.set(0)

    def _append_log(self, message: str):
        self.log_box.insert("end", f"> {message}\n")
        self.log_box.see("end")

    def log(self, message: str):
        self.after(0, self._append_log, message)

    def _apply_stats(self, weight: int, hours: float, price: int):
        self.card_weight.set_value(f"{weight} g")
        self.card_time.set_value(f"{hours:.1f} sa")
        self.card_price.set_value(f"{price} ₺")

    def update_stats(self, weight: int, hours: float, price: int):
        self.after(0, self._apply_stats, weight, hours, price)

    def _set_progress(self, value: float):
        self.progress_bar.set(value)

    def _set_running_state(self, running: bool):
        if running:
            self.start_btn.configure(state="disabled", text="ÇALIŞIYOR...", fg_color="#FF3D00")
            self.status_label.configure(text="● RUNNING", text_color="#FF3D00")
            self.log_box.delete("1.0", "end")
            self.progress_bar.set(0)
        else:
            self.start_btn.configure(state="normal", text="BAŞLAT", fg_color=COLOR_ACCENT)
            self.status_label.configure(text="● SYSTEM READY", text_color="#00FF41")

    def start_thread(self):
        keyword = self.search_entry.get().strip()
        raw_count = self.count_entry.get().strip()
        if not keyword:
            self._append_log("⚠️ HATA: Ürün adı girilmedi.")
            return
        try:
            target_count = int(raw_count)
            if target_count <= 0:
                raise ValueError
        except ValueError:
            self._append_log("⚠️ HATA: Adet pozitif bir tam sayı olmalı.")
            return

        self._set_running_state(True)
        threading.Thread(target=self.run_bot, args=(keyword, target_count), daemon=True).start()

    def run_bot(self, keyword: str, target_count: int):
        self.log(f"Bot Başlatılıyor: '{keyword}' aranıyor...")
        search_term = keyword.replace(" ", "%20")
        url = f"https://makerworld.com/en/search/models?keyword={search_term}&licenses=BY,BY-SA&hasPrintProfile=true"

        driver = None
        try:
            driver = start_driver(headless=bool(self.cfg["headless"]))
            self.log("Hedefe Bağlanılıyor: MakerWorld...")
            driver.get(url)
            time.sleep(3)

            links = {}  # sırayı koruyan, tekrarsız liste
            attempts = 0
            while len(links) < target_count and attempts < 6:
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(2)
                elements = driver.find_elements(By.CSS_SELECTOR, "a[href*='/models/']")
                for el in elements:
                    try:
                        href = el.get_attribute("href")
                        if href and "profileId" not in href and "#" not in href:
                            links[href.split("?")[0]] = None
                    except Exception:
                        continue
                attempts += 1
                self.log(f"Bulunan Bağlantı: {len(links)}/{target_count}")

            product_links = list(links)[:target_count]
            self.log(f"Tarama Başlıyor ({len(product_links)} Ürün)...")

            total = max(len(product_links), 1)
            excel_rows = []
            check_rows = []

            for i, p_url in enumerate(product_links, 1):
                self.log(f"Veri Çekiliyor... [{i}/{len(product_links)}]")
                try:
                    driver.get(p_url)
                    time.sleep(2)
                    driver.execute_script("window.scrollTo(0, document.body.scrollHeight/2);")
                    time.sleep(1)

                    weight, hours = parse_weight_and_hours(driver.page_source)
                    try:
                        title = driver.find_element(By.TAG_NAME, "h1").text
                    except Exception:
                        title = "İsimsiz"
                    try:
                        image = driver.find_element(By.CSS_SELECTOR, ".swiper-slide-active img").get_attribute("src")
                    except Exception:
                        image = ""

                    if is_reliable(weight, hours):
                        data = {"url": p_url, "title": title, "image": image, "weight": weight, "hours": hours}
                        row = create_trendyol_row(data, self.cfg)
                        excel_rows.append(row)
                        self.update_stats(weight, hours, row["Trendyol Satış Fiyatı (KDV Dahil)"])
                        self.log(f"BAŞARILI: {title[:30]}...")
                    else:
                        check_rows.append({"Ürün Adı": title, "Kaynak": p_url, "Gramaj": weight, "Süre (sa)": round(hours, 2)})
                        self.update_stats(weight, hours, 0)
                        self.log(f"KONTROL ET: {title[:30]} (veri eksik veya şüpheli)")
                except Exception as exc:
                    self.log(f"HATA: {exc}")

                self.after(0, self._set_progress, i / total)

            if excel_rows or check_rows:
                os.makedirs("outputs", exist_ok=True)
                safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", keyword).strip("_") or "urunler"
                filename = os.path.join("outputs", f"trendyol_{safe_name}.xlsx")
                with pd.ExcelWriter(filename) as writer:
                    pd.DataFrame(excel_rows).to_excel(writer, sheet_name="Urunler", index=False)
                    pd.DataFrame(check_rows).to_excel(writer, sheet_name="Kontrol Gerekli", index=False)
                self.log("[GÖREV TAMAMLANDI]")
                self.log(f"Hazır: {len(excel_rows)} | Kontrol gerekli: {len(check_rows)}")
                self.log(f"Dosya: {filename}")
            else:
                self.log("HATA: Hiç veri bulunamadı.")
        except Exception as exc:
            self.log(f"KRİTİK SİSTEM HATASI: {exc}")
        finally:
            if driver:
                driver.quit()
            self.after(0, self._set_running_state, False)


if __name__ == "__main__":
    config = load_config()
    app = MakerBotApp(config)
    app.mainloop()
