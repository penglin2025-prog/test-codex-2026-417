import csv
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import ccxt
import pandas as pd
import tkinter as tk
from tkinter import Toplevel, messagebox, ttk

import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


class YaobiSpotScanner(tk.Tk):
    """币圈现货扫描器（多周期确认版，教育用途）。"""

    def __init__(self):
        super().__init__()
        self.title("妖币现货扫描器 - 桌面版（多周期确认）")
        self.geometry("1650x900")
        self.minsize(1280, 760)
        self.configure(bg="#0f0f0f")
        try:
            self.state("zoomed")  # Windows 下默认最大化，防止列被裁切
        except Exception:
            pass

        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei"]
        plt.rcParams["axes.unicode_minus"] = False

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background="#1a1a1a",
            foreground="#ffffff",
            fieldbackground="#1a1a1a",
            font=("Consolas", 10),
        )
        style.configure(
            "Treeview.Heading",
            background="#222222",
            foreground="#00ff9d",
            font=("Microsoft YaHei", 10, "bold"),
        )
        style.map("Treeview", background=[("selected", "#00ff9d")], foreground=[("selected", "#000000")])

        tk.Label(
            self,
            text="策略驱动的现货可买标的扫描器（多周期确认）",
            font=("Microsoft YaHei", 18, "bold"),
            fg="#00ff9d",
            bg="#0f0f0f",
        ).pack(pady=8)

        tk.Label(
            self,
            text="周线方向 + 日线方向 + 4H结构 + 1H触发（W底/头肩底/三角形）",
            font=("Microsoft YaHei", 10),
            fg="#888888",
            bg="#0f0f0f",
        ).pack()

        columns = (
            "币种",
            "价格",
            "24h涨幅",
            "24h成交额(USDT)",
            "周线",
            "日线",
            "MA20偏离(%)",
            "RSI(14)",
            "Score",
            "买入评级",
            "4H结构",
            "1H触发",
            "买入理由",
        )
        table_frame = tk.Frame(self, bg="#0f0f0f")
        table_frame.pack(padx=15, pady=10, fill="both", expand=True)

        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=27)
        widths = [85, 105, 85, 120, 70, 70, 90, 75, 58, 110, 110, 115, 380]
        for col, width in zip(columns, widths):
            self.tree.heading(col, text=col)
            stretch = True if col in ("买入理由",) else False
            self.tree.column(col, width=width, anchor="center", stretch=stretch)

        y_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        x_scroll.pack(side="bottom", fill="x")
        y_scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", self.show_chart)

        self.status = tk.Label(self, text="准备就绪", fg="#00ff9d", bg="#0f0f0f", anchor="w")
        self.status.pack(side="bottom", fill="x", padx=20, pady=5)

        btn_frame = tk.Frame(self, bg="#0f0f0f")
        btn_frame.pack(pady=8)

        tk.Button(
            btn_frame,
            text="🔄 立即扫描",
            font=("Microsoft YaHei", 11, "bold"),
            bg="#00ff9d",
            fg="#000000",
            width=15,
            height=2,
            command=self.start_scan,
        ).pack(side="left", padx=10)

        tk.Button(
            btn_frame,
            text="⏹ 停止自动刷新",
            font=("Microsoft YaHei", 11),
            bg="#ff4444",
            fg="#ffffff",
            width=15,
            height=2,
            command=self.stop_auto,
        ).pack(side="left", padx=10)

        self.auto_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            btn_frame,
            text="每90秒自动刷新",
            variable=self.auto_var,
            bg="#0f0f0f",
            fg="#ffffff",
            selectcolor="#222222",
            font=("Microsoft YaHei", 10),
        ).pack(side="left", padx=20)
        self.sound_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            btn_frame,
            text="🔔 声音提醒",
            variable=self.sound_var,
            bg="#0f0f0f",
            fg="#ffffff",
            selectcolor="#222222",
            font=("Microsoft YaHei", 10),
        ).pack(side="left", padx=8)

        self.exchange = ccxt.binance({"options": {"defaultType": "spot"}, "enableRateLimit": True})
        self.running = True
        self.scan_in_progress = False

        self.config_data = self._load_config()
        self.spot_cfg = self.config_data.get("spot", {})
        self.logs_dir = Path(self.config_data.get("paths", {}).get("logs_dir", "logs"))
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.last_effective_breakout_symbols: set = set()

        self.after(800, self.start_scan)

    def _load_config(self) -> Dict:
        config_path = Path("config.json")
        if not config_path.exists():
            return {}
        try:
            with config_path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    @staticmethod
    def _safe_float(value, default=0.0):
        try:
            return float(value)
        except Exception:
            return default

    @staticmethod
    def _calc_rsi(close_series: pd.Series, period: int = 14) -> float:
        if len(close_series) < period + 1:
            return 50.0
        delta = close_series.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.rolling(period).mean()
        avg_loss = loss.rolling(period).mean()
        rs = avg_gain / avg_loss.replace(0, pd.NA)
        rsi = 100 - (100 / (1 + rs))
        value = rsi.iloc[-1]
        return 50.0 if pd.isna(value) else float(value)

    @staticmethod
    def _find_pivots(df: pd.DataFrame, left: int = 3, right: int = 3) -> Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]:
        highs: List[Tuple[int, float]] = []
        lows: List[Tuple[int, float]] = []
        if len(df) < left + right + 5:
            return highs, lows

        for i in range(left, len(df) - right):
            h = float(df["high"].iloc[i])
            l = float(df["low"].iloc[i])
            if h >= df["high"].iloc[i - left : i + right + 1].max():
                highs.append((i, h))
            if l <= df["low"].iloc[i - left : i + right + 1].min():
                lows.append((i, l))
        return highs, lows

    @staticmethod
    def _trend_by_ma(df: pd.DataFrame, fast: int, slow: int) -> str:
        if len(df) < slow + 5:
            return "数据不足"
        close = df["close"].astype(float)
        ma_fast = close.rolling(fast).mean().iloc[-1]
        ma_slow = close.rolling(slow).mean().iloc[-1]
        if pd.isna(ma_fast) or pd.isna(ma_slow):
            return "数据不足"
        if ma_fast > ma_slow * 1.01:
            return "多头"
        if ma_fast < ma_slow * 0.99:
            return "空头"
        return "震荡"

    def _detect_w_bottom(self, df: pd.DataFrame, symbol: str) -> Optional[Dict]:
        pattern_cfg = self.spot_cfg.get("pattern", {})
        highs, lows = self._find_pivots(df, left=3, right=3)
        if len(highs) < 1 or len(lows) < 2:
            return None
        highs = [p for p in highs if p[0] >= len(df) - 90]
        lows = [p for p in lows if p[0] >= len(df) - 90]
        if len(highs) < 1 or len(lows) < 2:
            return None

        best = None
        for i in range(len(lows) - 1):
            l1_idx, l1 = lows[i]
            l2_idx, l2 = lows[i + 1]
            if l2_idx - l1_idx < 6:
                continue

            between_highs = [h for h in highs if l1_idx < h[0] < l2_idx]
            if not between_highs:
                continue
            _, neckline = max(between_highs, key=lambda x: x[1])

            bottom_gap_ratio = abs(l2 - l1) / max(l1, 1e-9)
            break_then_recover = l2 < l1 and float(df["close"].iloc[-1]) > l1
            if bottom_gap_ratio > float(pattern_cfg.get("w_bottom_gap_limit", 0.08)) and not break_then_recover:
                continue

            close_now = float(df["close"].iloc[-1])
            close_prev = float(df["close"].iloc[-2])
            vol_now = float(df["volume"].iloc[-1])
            vol_ma20 = float(df["volume"].rolling(20).mean().iloc[-1] or 0)

            breakout_pct = float(pattern_cfg.get("breakout_close_pct", 0.005))
            prev_tol = float(pattern_cfg.get("breakout_prev_tolerance", 0.01))
            vol_mul = float(pattern_cfg.get("volume_confirm_multiplier", 1.2))
            breakout_ok = close_now > neckline * (1 + breakout_pct) and close_prev <= neckline * (1 + prev_tol)
            vol_ok = vol_now > vol_ma20 * vol_mul if vol_ma20 > 0 else False
            retest_ok = len(df) >= 4 and close_now > neckline and df["low"].iloc[-3:].min() <= neckline * 1.01

            score = 0
            reasons = []
            if bottom_gap_ratio <= 0.05:
                score += 10
                reasons.append("双底接近")
            elif break_then_recover:
                score += 7
                reasons.append("破底翻")
            if breakout_ok:
                score += 14
                reasons.append("颈线突破")
            elif close_now > neckline * 0.995:
                score += 6
                reasons.append("临近颈线")
            if vol_ok:
                score += 8
                reasons.append("放量确认")
            if retest_ok:
                score += 6
                reasons.append("回踩确认")

            state = "未破"
            if close_now > neckline:
                state = "已破颈线"
            if breakout_ok and vol_ok:
                state = "有效突破"
            if retest_ok and close_now > neckline:
                state = "突破+回踩"

            cand = {
                "symbol": symbol,
                "pattern": "W底",
                "pattern_score": min(score, 40),
                "breakout_state": state,
                "target": neckline + (neckline - min(l1, l2)),
                "reason": " + ".join(reasons[:4]) if reasons else "结构中",
            }
            if best is None or cand["pattern_score"] > best["pattern_score"]:
                best = cand
        return best

    def _detect_inverse_head_shoulders(self, df: pd.DataFrame, symbol: str) -> Optional[Dict]:
        pattern_cfg = self.spot_cfg.get("pattern", {})
        highs, lows = self._find_pivots(df, left=3, right=3)
        if len(highs) < 2 or len(lows) < 3:
            return None
        highs = [p for p in highs if p[0] >= len(df) - 110]
        lows = [p for p in lows if p[0] >= len(df) - 110]
        if len(highs) < 2 or len(lows) < 3:
            return None

        best = None
        for i in range(len(lows) - 2):
            l_idx, left = lows[i]
            h_idx, head = lows[i + 1]
            r_idx, right = lows[i + 2]
            if not (l_idx < h_idx < r_idx):
                continue
            if head >= left or head >= right:
                continue
            if abs(right - left) / max(left, 1e-9) > float(pattern_cfg.get("hs_shoulder_diff_limit", 0.09)):
                continue

            left_peaks = [h for h in highs if l_idx < h[0] < h_idx]
            right_peaks = [h for h in highs if h_idx < h[0] < r_idx]
            if not left_peaks or not right_peaks:
                continue
            neckline = max(max(left_peaks, key=lambda x: x[1])[1], max(right_peaks, key=lambda x: x[1])[1])

            close_now = float(df["close"].iloc[-1])
            close_prev = float(df["close"].iloc[-2])
            vol_now = float(df["volume"].iloc[-1])
            vol_ma20 = float(df["volume"].rolling(20).mean().iloc[-1] or 0)
            breakout_pct = float(pattern_cfg.get("breakout_close_pct", 0.005))
            prev_tol = float(pattern_cfg.get("breakout_prev_tolerance", 0.01))
            vol_mul = float(pattern_cfg.get("volume_confirm_multiplier", 1.2))
            breakout_ok = close_now > neckline * (1 + breakout_pct) and close_prev <= neckline * (1 + prev_tol)
            vol_ok = vol_now > vol_ma20 * vol_mul if vol_ma20 > 0 else False

            score = 0
            reasons = ["头肩底结构"]
            score += 8
            if breakout_ok:
                score += 14
                reasons.append("颈线突破")
            elif close_now > neckline * 0.995:
                score += 6
                reasons.append("临近颈线")
            if vol_ok:
                score += 8
                reasons.append("放量确认")

            state = "未破"
            if close_now > neckline:
                state = "已破颈线"
            if breakout_ok and vol_ok:
                state = "有效突破"

            cand = {
                "symbol": symbol,
                "pattern": "头肩底",
                "pattern_score": min(score, 40),
                "breakout_state": state,
                "target": neckline + (neckline - head),
                "reason": " + ".join(reasons[:4]),
            }
            if best is None or cand["pattern_score"] > best["pattern_score"]:
                best = cand
        return best

    def _detect_triangle_breakout(self, df: pd.DataFrame, symbol: str) -> Optional[Dict]:
        pattern_cfg = self.spot_cfg.get("pattern", {})
        highs, lows = self._find_pivots(df, left=2, right=2)
        if len(highs) < 3 or len(lows) < 3:
            return None

        highs = highs[-5:]
        lows = lows[-5:]
        if len(highs) < 3 or len(lows) < 3:
            return None

        high_vals = [x[1] for x in highs[-3:]]
        low_vals = [x[1] for x in lows[-3:]]
        high_idxs = [x[0] for x in highs[-3:]]
        low_idxs = [x[0] for x in lows[-3:]]
        start_idx = min(high_idxs[0], low_idxs[0])
        end_idx = max(high_idxs[-1], low_idxs[-1])
        span = max(end_idx - start_idx, 1)

        if not (high_vals[0] > high_vals[1] > high_vals[2] and low_vals[0] < low_vals[1] < low_vals[2]):
            return None

        progress = (len(df) - 1 - start_idx) / span
        if progress < float(pattern_cfg.get("triangle_progress_min", 0.45)) or progress > float(pattern_cfg.get("triangle_progress_max", 1.3)):
            return None

        top_line = high_vals[-1]
        close_now = float(df["close"].iloc[-1])
        close_prev = float(df["close"].iloc[-2])
        vol_now = float(df["volume"].iloc[-1])
        vol_ma20 = float(df["volume"].rolling(20).mean().iloc[-1] or 0)
        breakout_pct = float(pattern_cfg.get("breakout_close_pct", 0.005))
        prev_tol = float(pattern_cfg.get("breakout_prev_tolerance", 0.01))
        vol_mul = float(pattern_cfg.get("volume_confirm_multiplier", 1.2))
        breakout_ok = close_now > top_line * (1 + breakout_pct) and close_prev <= top_line * (1 + prev_tol)
        vol_ok = vol_now > vol_ma20 * vol_mul if vol_ma20 > 0 else False

        score = 0
        reasons = ["三角收敛"]
        if 0.66 <= progress <= 0.9:
            score += 12
            reasons.append("突破时机优")
        elif 0.55 <= progress <= 1.0:
            score += 7
            reasons.append("突破时机一般")
        if breakout_ok:
            score += 14
            reasons.append("上轨突破")
        elif close_now > top_line * 0.995:
            score += 6
            reasons.append("贴近上轨")
        if vol_ok:
            score += 8
            reasons.append("放量确认")

        state = "未破"
        if close_now > top_line:
            state = "已破上轨"
        if breakout_ok and vol_ok:
            state = "有效突破"

        return {
            "symbol": symbol,
            "pattern": "收敛三角",
            "pattern_score": min(score, 34),
            "breakout_state": state,
            "target": close_now + max(high_vals[0] - low_vals[0], 0),
            "reason": " + ".join(reasons[:4]),
        }

    def _grade_buy(self, score: int) -> str:
        threshold_cfg = self.spot_cfg.get("thresholds", {})
        strong_buy = int(threshold_cfg.get("strong_buy", 85))
        buy = int(threshold_cfg.get("buy", 70))
        watch = int(threshold_cfg.get("watch", 55))
        if score >= strong_buy:
            return "✅ 可买（强）"
        if score >= buy:
            return "🟢 可买（中）"
        if score >= watch:
            return "🟡 观察"
        return "⚪ 观望"

    def fetch_data(self):
        tickers = self.exchange.fetch_tickers()
        candidates = []

        for symbol, ticker in tickers.items():
            if "/USDT" not in symbol or ":" in symbol:
                continue

            try:
                quote_vol = self._safe_float(ticker.get("quoteVolume"), 0)
                min_quote_volume = float(self.spot_cfg.get("min_quote_volume", 8_000_000))
                if quote_vol < min_quote_volume:
                    continue

                last = self._safe_float(ticker.get("last"), 0)
                if last <= 0:
                    continue

                change_24h = self._safe_float(ticker.get("percentage"), 0)
                high = self._safe_float(ticker.get("high"), 0)
                low = self._safe_float(ticker.get("low"), 0)
                intraday_range = ((high - low) / last * 100) if high > 0 and low > 0 else 0

                ohlcv_1h = self.exchange.fetch_ohlcv(symbol, timeframe="1h", limit=120)
                ohlcv_4h = self.exchange.fetch_ohlcv(symbol, timeframe="4h", limit=160)
                ohlcv_1d = self.exchange.fetch_ohlcv(symbol, timeframe="1d", limit=160)
                ohlcv_1w = self.exchange.fetch_ohlcv(symbol, timeframe="1w", limit=120)
                if len(ohlcv_1h) < 30 or len(ohlcv_4h) < 60 or len(ohlcv_1d) < 60 or len(ohlcv_1w) < 30:
                    continue

                df_1h = pd.DataFrame(ohlcv_1h, columns=["ts", "open", "high", "low", "close", "volume"])
                df_4h = pd.DataFrame(ohlcv_4h, columns=["ts", "open", "high", "low", "close", "volume"])
                df_1d = pd.DataFrame(ohlcv_1d, columns=["ts", "open", "high", "low", "close", "volume"])
                df_1w = pd.DataFrame(ohlcv_1w, columns=["ts", "open", "high", "low", "close", "volume"])

                for dfx in (df_1h, df_4h, df_1d, df_1w):
                    dfx["close"] = dfx["close"].astype(float)
                    dfx["high"] = dfx["high"].astype(float)
                    dfx["low"] = dfx["low"].astype(float)
                    dfx["volume"] = dfx["volume"].astype(float)

                ma20 = df_1h["close"].rolling(20).mean().iloc[-1]
                ma60 = df_1h["close"].rolling(60).mean().iloc[-1]
                rsi14 = self._calc_rsi(df_1h["close"], 14)
                hh20 = df_1h["high"].rolling(20).max().iloc[-1]
                ma_dev_pct = ((last - ma20) / ma20 * 100) if ma20 and ma20 > 0 else 0
                breakout_pct = ((last - hh20) / hh20 * 100) if hh20 and hh20 > 0 else 0

                score = 0
                reasons = []

                if ma20 > ma60:
                    score += 22
                    reasons.append("趋势多头")

                if quote_vol > float(self.spot_cfg.get("liquidity_high", 250_000_000)):
                    score += 20
                    reasons.append("流动性强")
                elif quote_vol > float(self.spot_cfg.get("liquidity_mid", 80_000_000)):
                    score += 14
                    reasons.append("流动性中高")
                else:
                    score += 8

                momentum_low = float(self.spot_cfg.get("momentum_low", 2))
                momentum_high = float(self.spot_cfg.get("momentum_high", 9))
                momentum_extreme = float(self.spot_cfg.get("momentum_extreme", 15))
                if momentum_low <= change_24h <= momentum_high:
                    score += 18
                    reasons.append("动量健康")
                elif momentum_high < change_24h <= momentum_extreme:
                    score += 10
                    reasons.append("动量偏强")
                elif change_24h > momentum_extreme:
                    score -= 8
                    reasons.append("短线过热")
                elif change_24h < -3:
                    score -= 12

                if breakout_pct >= float(self.spot_cfg.get("near_breakout_pct", -0.3)):
                    score += 16
                    reasons.append("接近短期突破")

                if float(self.spot_cfg.get("rsi_low", 45)) <= rsi14 <= float(self.spot_cfg.get("rsi_high", 68)):
                    score += 14
                    reasons.append("RSI健康")
                elif rsi14 > float(self.spot_cfg.get("rsi_overheat", 75)):
                    score -= 10
                    reasons.append("RSI过热")

                if intraday_range > 14:
                    score -= 6
                    reasons.append("波动偏大")

                week_trend = self._trend_by_ma(df_1w, 10, 30)
                day_trend = self._trend_by_ma(df_1d, 20, 60)
                if week_trend == "多头" and day_trend == "多头":
                    score += 16
                    reasons.append("周日线同向多头")
                elif week_trend == "空头" and day_trend == "空头":
                    score -= 10
                    reasons.append("周日线同向空头")
                elif week_trend != day_trend:
                    score -= 4
                    reasons.append("大周期分歧")

                pattern_4h_candidates = [
                    self._detect_w_bottom(df_4h, symbol),
                    self._detect_inverse_head_shoulders(df_4h, symbol),
                    self._detect_triangle_breakout(df_4h, symbol),
                ]
                pattern_4h_candidates = [x for x in pattern_4h_candidates if x is not None]
                pattern_4h = max(pattern_4h_candidates, key=lambda x: x["pattern_score"]) if pattern_4h_candidates else None

                pattern_1h_candidates = [
                    self._detect_w_bottom(df_1h, symbol),
                    self._detect_inverse_head_shoulders(df_1h, symbol),
                    self._detect_triangle_breakout(df_1h, symbol),
                ]
                pattern_1h_candidates = [x for x in pattern_1h_candidates if x is not None]
                pattern_1h = max(pattern_1h_candidates, key=lambda x: x["pattern_score"]) if pattern_1h_candidates else None

                pattern_name_4h = "无"
                trigger_1h = "—"

                if pattern_4h:
                    pattern_name_4h = pattern_4h["pattern"]
                    score += int(pattern_4h["pattern_score"] * 0.7)
                    reasons.append(f"4H:{pattern_4h['reason']}")

                if pattern_1h:
                    trigger_1h = f"{pattern_1h['pattern']} {pattern_1h['breakout_state']}"
                    score += int(pattern_1h["pattern_score"])
                    reasons.append(f"1H:{pattern_1h['reason']}")
                    if last >= pattern_1h["target"] * float(self.spot_cfg.get("target_proximity_ratio", 0.98)):
                        score -= 5
                        reasons.append("接近形态目标位")

                if (
                    week_trend == "多头"
                    and day_trend == "多头"
                    and pattern_4h
                    and pattern_4h["breakout_state"] in ("有效突破", "突破+回踩", "已破颈线", "已破上轨")
                    and pattern_1h
                    and pattern_1h["breakout_state"] in ("有效突破", "突破+回踩")
                ):
                    score += 20
                    reasons.append("多周期共振✅")

                score = max(0, min(int(score), 100))
                candidates.append(
                    {
                        "symbol": symbol,
                        "币种": symbol.split("/")[0],
                        "价格": f"${last:.6f}",
                        "24h涨幅": f"{change_24h:+.2f}%",
                        "24h成交额(USDT)": f"{quote_vol / 1_000_000:.1f}M",
                        "周线": week_trend,
                        "日线": day_trend,
                        "MA20偏离(%)": f"{ma_dev_pct:+.2f}%",
                        "RSI(14)": f"{rsi14:.1f}",
                        "Score": score,
                        "买入评级": self._grade_buy(score),
                        "4H结构": pattern_name_4h,
                        "1H触发": trigger_1h,
                        "买入理由": (" + ".join(reasons[:4])[:88]) if reasons else "无明显优势",
                    }
                )
            except Exception:
                continue

        if not candidates:
            return pd.DataFrame(
                [
                    {
                        "symbol": "",
                        "币种": "无数据",
                        "价格": "N/A",
                        "24h涨幅": "0.00%",
                        "24h成交额(USDT)": "0.0M",
                        "周线": "-",
                        "日线": "-",
                        "MA20偏离(%)": "0.00%",
                        "RSI(14)": "50.0",
                        "Score": 0,
                        "买入评级": "⚪ 观望",
                        "4H结构": "无",
                        "1H触发": "—",
                        "买入理由": "请检查网络/API",
                    }
                ]
            )

        return pd.DataFrame(candidates).sort_values(by="Score", ascending=False).head(35)

    def _export_effective_breakout_log(self, df: pd.DataFrame):
        if df.empty:
            return
        file_path = self.logs_dir / f"effective_breakouts_{datetime.now().strftime('%Y%m%d')}.csv"
        write_header = not file_path.exists()
        with file_path.open("a", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(
                    [
                        "time",
                        "symbol",
                        "score",
                        "rating",
                        "week_trend",
                        "day_trend",
                        "pattern_4h",
                        "trigger_1h",
                        "price",
                        "change_24h",
                        "reason",
                    ]
                )
            for _, row in df.iterrows():
                writer.writerow(
                    [
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        row.get("币种", ""),
                        row.get("Score", ""),
                        row.get("买入评级", ""),
                        row.get("周线", ""),
                        row.get("日线", ""),
                        row.get("4H结构", ""),
                        row.get("1H触发", ""),
                        row.get("价格", ""),
                        row.get("24h涨幅", ""),
                        row.get("买入理由", ""),
                    ]
                )

    def _play_alert_sound(self):
        if hasattr(self, "sound_var") and not self.sound_var.get():
            return
        try:
            import winsound  # type: ignore

            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            self.bell()

    def _show_popup(self, title: str, content: str):
        # 使用自定义弹窗替代 messagebox，避免 Windows 信息框自带系统提示音
        win = Toplevel(self)
        win.title(title)
        win.configure(bg="#0f0f0f")
        win.geometry("620x340")
        win.transient(self)
        win.grab_set()

        tk.Label(
            win,
            text=title,
            font=("Microsoft YaHei", 13, "bold"),
            fg="#00ff9d",
            bg="#0f0f0f",
        ).pack(pady=(18, 10))

        text_box = tk.Text(
            win,
            bg="#1a1a1a",
            fg="#ffffff",
            insertbackground="#ffffff",
            wrap="word",
            relief="flat",
            height=11,
            font=("Consolas", 10),
        )
        text_box.pack(fill="both", expand=True, padx=18, pady=6)
        text_box.insert("1.0", content)
        text_box.configure(state="disabled")

        tk.Button(
            win,
            text="确定",
            command=win.destroy,
            bg="#00ff9d",
            fg="#000000",
            font=("Microsoft YaHei", 10, "bold"),
            width=10,
        ).pack(pady=(6, 14))

    def _handle_effective_breakout_alert(self, df: pd.DataFrame):
        effective = (
            df[df["1H触发"].astype(str).str.contains("有效突破|突破\\+回踩", regex=True)]
            if "1H触发" in df
            else pd.DataFrame()
        )
        if effective.empty:
            self.last_effective_breakout_symbols = set()
            return

        symbols = set(effective["币种"].tolist())
        new_symbols = symbols - self.last_effective_breakout_symbols
        if not new_symbols:
            return

        self.last_effective_breakout_symbols = symbols
        newly_effective = effective[effective["币种"].isin(new_symbols)]
        self._export_effective_breakout_log(newly_effective)
        self._play_alert_sound()

        preview = newly_effective.head(6)
        lines = [
            f"{r['币种']} | 周:{r['周线']} 日:{r['日线']} | 4H:{r['4H结构']} | 1H:{r['1H触发']} | Score {r['Score']}"
            for _, r in preview.iterrows()
        ]
        self._show_popup("有效突破提醒", "检测到新的有效突破：\n\n" + "\n".join(lines))

    def update_table(self, df: pd.DataFrame):
        for item in self.tree.get_children():
            self.tree.delete(item)

        for _, row in df.iterrows():
            rating = str(row["买入评级"])
            if "可买（强）" in rating:
                tag = "strong_buy"
            elif "可买（中）" in rating:
                tag = "buy"
            elif "观察" in rating:
                tag = "watch"
            else:
                tag = "neutral"

            self.tree.insert(
                "",
                "end",
                values=(
                    row["币种"],
                    row["价格"],
                    row["24h涨幅"],
                    row["24h成交额(USDT)"],
                    row["周线"],
                    row["日线"],
                    row["MA20偏离(%)"],
                    row["RSI(14)"],
                    row["Score"],
                    row["买入评级"],
                    row["4H结构"],
                    row["1H触发"],
                    row["买入理由"],
                ),
                tags=(tag,),
            )

        self.tree.tag_configure("strong_buy", background="#003300", foreground="#00ff9d")
        self.tree.tag_configure("buy", background="#002211", foreground="#7dffb3")
        self.tree.tag_configure("watch", background="#2a2200", foreground="#ffd86a")
        self.tree.tag_configure("neutral", background="#1a1a1a", foreground="#dddddd")

    def show_chart(self, event):
        selection = self.tree.selection()
        if not selection:
            return

        item = self.tree.item(selection[0])
        base = item["values"][0]
        symbol = f"{base}/USDT"
        self._render_chart_window(base, symbol)

    def _render_chart_window(self, base: str, symbol: str):
        chart_win = Toplevel(self)
        chart_win.title(f"{base} 多周期现货蜡烛图")
        chart_win.geometry("1180x720")
        chart_win.configure(bg="#0f0f0f")
        toolbar = tk.Frame(chart_win, bg="#0f0f0f")
        toolbar.pack(fill="x", padx=8, pady=6)

        tf_info = tk.Label(toolbar, text="当前周期: 1小时", fg="#00ff9d", bg="#0f0f0f", font=("Microsoft YaHei", 10, "bold"))
        tf_info.pack(side="right", padx=8)

        fig = Figure(figsize=(13, 8), dpi=140, facecolor="#0f0f0f")
        ax = fig.add_subplot(111)
        canvas = FigureCanvasTkAgg(fig, chart_win)
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=10)

        tf_map = [
            ("日线", "1d", 120),
            ("4小时", "4h", 150),
            ("1小时", "1h", 120),
            ("15分钟", "15m", 160),
        ]

        def draw_df(df: pd.DataFrame, tf_label: str):
            ax.clear()
            width = 0.6
            for i, row in df.iterrows():
                color = "#00ff9d" if row["close"] >= row["open"] else "#ff4444"
                ax.add_patch(
                    plt.Rectangle(
                        (i - width / 2, min(row["open"], row["close"])),
                        width,
                        abs(row["close"] - row["open"]),
                        facecolor=color,
                        edgecolor=color,
                    )
                )
                ax.vlines(i, row["low"], row["high"], color=color, linewidth=1.2)

            ax.set_title(f"{base} {tf_label} 现货蜡烛图", color="#00ff9d", fontsize=20, fontweight="bold", pad=20)
            ax.set_facecolor("#1a1a1a")
            ax.tick_params(colors="white", labelsize=11)
            ax.grid(True, color="#333333", linestyle="--", alpha=0.6)

            step = max(1, len(df) // 10)
            ax.set_xticks(range(0, len(df), step))
            ax.set_xticklabels(df["timestamp"].dt.strftime("%m-%d %H:%M")[::step], rotation=45, ha="right")
            canvas.draw()
            tf_info.config(text=f"当前周期: {tf_label}")

        def load_timeframe(tf_code: str, tf_label: str, limit: int):
            self.status.config(text=f"📈 正在获取 {base} {tf_label} K线...")

            def worker():
                try:
                    ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe=tf_code, limit=limit)
                    df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
                    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
                    self.after(0, lambda: draw_df(df, tf_label))
                    self.after(0, lambda: self.status.config(text=f"✅ {base} {tf_label} K线已加载"))
                except Exception as e:
                    self.after(0, lambda: messagebox.showerror("K线获取失败", str(e)[:200]))

            threading.Thread(target=worker, daemon=True).start()

        for tf_label, tf_code, tf_limit in tf_map:
            tk.Button(
                toolbar,
                text=tf_label,
                bg="#222222",
                fg="#00ff9d",
                activebackground="#00ff9d",
                activeforeground="#000000",
                relief="flat",
                width=8,
                command=lambda c=tf_code, l=tf_label, lm=tf_limit: load_timeframe(c, l, lm),
            ).pack(side="left", padx=4)

        load_timeframe("1h", "1小时", 120)

    def start_scan(self):
        if not self.running or self.scan_in_progress:
            return

        self.scan_in_progress = True
        self.status.config(text=f"🔍 正在扫描 Binance 现货... {datetime.now().strftime('%H:%M:%S')}")

        def scan_thread():
            try:
                df = self.fetch_data()
                error = None
            except Exception as e:
                df = pd.DataFrame()
                error = str(e)

            def update_ui():
                if error:
                    self.status.config(text=f"❌ 扫描失败: {error[:60]}")
                else:
                    self.update_table(df)
                    buy_count = len(df[df["Score"] >= 70]) if "Score" in df else 0
                    self.status.config(text=f"✅ 扫描完成 · 可买标的 {buy_count} 个 · {datetime.now().strftime('%H:%M:%S')}")
                    if buy_count >= 8:
                        self._show_popup(
                            "现货机会提醒",
                            f"当前检测到 {buy_count} 个可买（Score≥70）现货标的，建议结合风险控制复核。",
                        )
                    self._handle_effective_breakout_alert(df)

                self.scan_in_progress = False
                if self.running and self.auto_var.get():
                    self.after(90000, self.start_scan)

            self.after(0, update_ui)

        threading.Thread(target=scan_thread, daemon=True).start()

    def stop_auto(self):
        self.auto_var.set(False)
        self.status.config(text="⏹ 自动刷新已停止（可手动点击“立即扫描”）")


if __name__ == "__main__":
    app = YaobiSpotScanner()
    app.mainloop()
