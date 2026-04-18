import threading
from datetime import datetime

import ccxt
import pandas as pd
import tkinter as tk
from tkinter import Toplevel, messagebox, ttk

import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


class YaobiScanner(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("妖币扫描器 - 桌面版")
        self.geometry("1750x820")
        self.configure(bg="#0f0f0f")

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
        style.map(
            "Treeview",
            background=[("selected", "#00ff9d")],
            foreground=[("selected", "#000000")],
        )

        tk.Label(
            self,
            text="策略驱动的妖币扫描器",
            font=("Microsoft YaHei", 18, "bold"),
            fg="#00ff9d",
            bg="#0f0f0f",
        ).pack(pady=8)
        tk.Label(
            self,
            text="实时扫描 Binance USDT 永续合约 · OI + 资金费率 + 多信号标签",
            font=("Microsoft YaHei", 10),
            fg="#888888",
            bg="#0f0f0f",
        ).pack()

        columns = (
            "币种",
            "价格",
            "24h涨幅",
            "成交量(USDT)",
            "OI(M)",
            "Funding(%)",
            "Score",
            "信号",
            "方向",
        )
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=24)
        widths = [110, 110, 110, 130, 100, 100, 80, 280, 140]
        for col, width in zip(columns, widths):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=width, anchor="center")
        self.tree.pack(padx=20, pady=10, fill="both", expand=True)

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
            text="每60秒自动刷新",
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

        self.exchange = ccxt.binance({"options": {"defaultType": "future"}, "enableRateLimit": True})
        self.running = True
        self.scan_in_progress = False

        self.after(800, self.start_scan)

    @staticmethod
    def _parse_percent(percent_value: str) -> float:
        try:
            return float(percent_value.replace("%", "").replace("+", "").strip())
        except Exception:
            return 0.0

    def get_bias_stars(self, row):
        """加强版做多/做空权重（修复负号解析）"""
        signal = row.get("信号", "")
        change = self._parse_percent(row.get("24h涨幅", "0%"))
        funding = self._parse_percent(row.get("Funding(%)", "0%"))

        bullish = 0.0
        bearish = 0.0

        # 多头信号
        if "多头燃料" in signal:
            bullish += 2
        if "OI燃料" in signal and change > 0:
            bullish += 1
        if "成交承接" in signal and change > 0:
            bullish += 1
        if "价格异动" in signal and change > 8:
            bullish += 1.5

        # 空头信号
        if "空头燃料" in signal:
            bearish += 2.5
        if funding < -0.05:
            bearish += 2.0
        if "OI燃料" in signal and change < -5:
            bearish += 1.5
        if "成交承接" in signal and change < -5:
            bearish += 1
        if "价格异动" in signal and change < -8:
            bearish += 2
        if "宽幅震荡" in signal and change < -3:
            bearish += 1

        net = bullish - bearish
        stars = max(1, min(5, int(abs(net)) + 1))

        if net >= 1:
            return f"{'🟢' * stars} 做多"
        if net <= -1:
            return f"{'🔴' * stars} 做空"
        return "⚪ 中性"

    def fetch_data(self):
        try:
            tickers = self.exchange.fetch_tickers()
            data = []
            high_score_coins = []

            for symbol, ticker in tickers.items():
                if not symbol.endswith(":USDT"):
                    continue

                try:
                    base = symbol.split("/")[0]
                    change = ticker.get("percentage") or 0
                    vol = ticker.get("quoteVolume") or 0
                    price = ticker.get("last")
                    high = ticker.get("high", 0)
                    low = ticker.get("low", 0)
                    range_pct = (high - low) / price * 100 if price and price > 0 else 0

                    score = 0
                    if abs(change) > 12:
                        score += 35
                    elif abs(change) > 8:
                        score += 25
                    elif abs(change) > 5:
                        score += 15

                    if vol > 150_000_000:
                        score += 25
                    elif vol > 50_000_000:
                        score += 18
                    elif vol > 20_000_000:
                        score += 10

                    if range_pct > 18:
                        score += 20
                    elif range_pct > 12:
                        score += 12

                    score = min(score, 80)

                    row = {
                        "symbol": symbol,
                        "币种": base,
                        "价格": f"${price:.6f}" if price else "N/A",
                        "24h涨幅": f"{change:+.2f}%",
                        "成交量(USDT)": f"{vol / 1_000_000:.1f}M",
                        "Score": score,
                        "range_pct": range_pct,
                        "vol": vol,
                    }
                    data.append(row)
                    if score >= 70:
                        high_score_coins.append(row)
                except Exception:
                    continue

            if not data:
                return pd.DataFrame(
                    [
                        {
                            "币种": "无数据",
                            "价格": "N/A",
                            "24h涨幅": "0.00%",
                            "成交量(USDT)": "0.0M",
                            "OI(M)": "N/A",
                            "Funding(%)": "N/A",
                            "Score": 0,
                            "信号": "未获取到可用行情",
                            "方向": "⚪ 中性",
                        }
                    ]
                ), []

            df_temp = pd.DataFrame(data).sort_values(by="Score", ascending=False).head(60)
            final_data = []

            for _, row in df_temp.iterrows():
                symbol = row["symbol"]
                try:
                    oi_data = self.exchange.fetch_open_interest(symbol)
                    oi_m = oi_data.get("openInterestAmount", 0) / 1_000_000 if oi_data else 0

                    funding_info = self.exchange.fetch_funding_rate(symbol)
                    funding = funding_info.get("fundingRate", 0) * 100 if funding_info else 0

                    extra_score = 0
                    tags = []
                    if oi_m > 50:
                        extra_score += 15
                        tags.append("OI燃料")
                    elif oi_m > 20:
                        extra_score += 8
                        tags.append("OI增加")

                    if funding > 0.08:
                        extra_score += 12
                        tags.append("多头燃料")
                    elif funding < -0.08:
                        extra_score += 10
                        tags.append("空头燃料")
                    elif abs(funding) > 0.05:
                        tags.append("资金费率偏斜")

                    if row["range_pct"] > 15:
                        tags.append("宽幅震荡")
                    if row["vol"] > 100_000_000:
                        tags.append("成交承接")
                    if abs(self._parse_percent(row["24h涨幅"])) > 15:
                        tags.append("价格异动")

                    final_score = min(row["Score"] + extra_score, 100)

                    row_dict = {
                        "币种": row["币种"],
                        "价格": row["价格"],
                        "24h涨幅": row["24h涨幅"],
                        "成交量(USDT)": row["成交量(USDT)"],
                        "OI(M)": f"{oi_m:.1f}M" if oi_m > 0 else "N/A",
                        "Funding(%)": f"{funding:.3f}%" if funding != 0 else "N/A",
                        "Score": final_score,
                        "信号": " + ".join(tags[:4]) if tags else "正常",
                    }
                    row_dict["方向"] = self.get_bias_stars(row_dict)
                    final_data.append(row_dict)

                    if final_score >= 90:
                        high_score_coins.append(row_dict)
                except Exception:
                    row_dict = {
                        "币种": row["币种"],
                        "价格": row["价格"],
                        "24h涨幅": row["24h涨幅"],
                        "成交量(USDT)": row["成交量(USDT)"],
                        "OI(M)": "N/A",
                        "Funding(%)": "N/A",
                        "Score": row["Score"],
                        "信号": "价格异动",
                    }
                    row_dict["方向"] = self.get_bias_stars(row_dict)
                    final_data.append(row_dict)

            df = pd.DataFrame(final_data).sort_values(by="Score", ascending=False).head(30)
            return df, high_score_coins

        except Exception as e:
            error_df = pd.DataFrame(
                [
                    {
                        "币种": "错误",
                        "价格": "请检查网络",
                        "24h涨幅": "",
                        "成交量(USDT)": "",
                        "OI(M)": "",
                        "Funding(%)": "",
                        "Score": 0,
                        "信号": str(e)[:30],
                        "方向": "⚪ 中性",
                    }
                ]
            )
            return error_df, []

    def update_table(self, df):
        for item in self.tree.get_children():
            self.tree.delete(item)

        for _, row in df.iterrows():
            direction = str(row["方向"])
            if "做多" in direction:
                direction_tag = "bull"
            elif "做空" in direction:
                direction_tag = "bear"
            else:
                direction_tag = "neutral"

            score_tag = "high" if row["Score"] >= 85 else "normal"

            self.tree.insert(
                "",
                "end",
                values=(
                    row["币种"],
                    row["价格"],
                    row["24h涨幅"],
                    row["成交量(USDT)"],
                    row["OI(M)"],
                    row["Funding(%)"],
                    row["Score"],
                    row["信号"],
                    row["方向"],
                ),
                tags=(score_tag, direction_tag),
            )

        self.tree.tag_configure("high", background="#003300")
        self.tree.tag_configure("normal", background="#1a1a1a")
        self.tree.tag_configure("bull", foreground="#00ff9d")
        self.tree.tag_configure("bear", foreground="#ff4444")
        self.tree.tag_configure("neutral", foreground="#dddddd")

    def show_high_score_alert(self, coins):
        msg = "🚨 【高分妖币警报】Score ≥ 90！\n\n"
        for coin in coins[:6]:
            msg += (
                f"{coin.get('币种', '')}  Score {coin.get('Score', '')}  "
                f"{coin.get('24h涨幅', '')}  {coin.get('信号', '')}\n"
            )
        self._play_alert_sound()
        self._show_popup("妖币扫描器 - 高分警报", msg + "\n立即查看K线！")

    def _play_alert_sound(self):
        if hasattr(self, "sound_var") and not self.sound_var.get():
            return
        try:
            import winsound  # type: ignore

            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            self.bell()

    def _show_popup(self, title: str, content: str):
        # 使用自定义弹窗替代 messagebox，避免 Windows 警告框自带系统提示音
        win = Toplevel(self)
        win.title(title)
        win.configure(bg="#0f0f0f")
        win.geometry("560x320")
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
            height=10,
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

    def show_chart(self, event):
        selection = self.tree.selection()
        if not selection:
            return

        item = self.tree.item(selection[0])
        base = item["values"][0]
        symbol = f"{base}/USDT:USDT"
        self.status.config(text=f"📈 正在获取 {base} 真实蜡烛图...")

        def fetch_chart():
            try:
                ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe="1h", limit=120)
                df = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
                df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
                self.after(0, lambda: self._render_chart_window(base, df))
            except Exception as e:
                self.after(0, lambda: messagebox.showerror("K线获取失败", str(e)[:200]))

        threading.Thread(target=fetch_chart, daemon=True).start()

    def _render_chart_window(self, base, df):
        chart_win = Toplevel(self)
        chart_win.title(f"{base} 1小时真实蜡烛图")
        chart_win.geometry("1180x720")
        chart_win.configure(bg="#0f0f0f")

        fig = Figure(figsize=(13, 8), dpi=140, facecolor="#0f0f0f")
        ax = fig.add_subplot(111)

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

        ax.set_title(
            f"{base} 1H 真实蜡烛图 (最近120小时)",
            color="#00ff9d",
            fontsize=20,
            fontweight="bold",
            pad=20,
        )
        ax.set_facecolor("#1a1a1a")
        ax.tick_params(colors="white", labelsize=11)
        ax.grid(True, color="#333333", linestyle="--", alpha=0.6)

        ax.set_xticks(range(0, len(df), 12))
        ax.set_xticklabels(df["timestamp"].dt.strftime("%m-%d %H:%M")[::12], rotation=45, ha="right")

        canvas = FigureCanvasTkAgg(fig, chart_win)
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=10)
        canvas.draw()
        self.status.config(text=f"✅ {base} K线已加载")

    def start_scan(self):
        if not self.running or self.scan_in_progress:
            return

        self.scan_in_progress = True
        self.status.config(text=f"🔍 正在扫描 Binance 数据... {datetime.now().strftime('%H:%M:%S')}")

        def scan_thread():
            df, high_score_coins = self.fetch_data()

            def update_ui():
                self.update_table(df)
                self.status.config(text=f"✅ 扫描完成 · {len(df)} 个高分机会 · {datetime.now().strftime('%H:%M:%S')}")
                if high_score_coins:
                    self.show_high_score_alert(high_score_coins)
                self.scan_in_progress = False
                if self.running and self.auto_var.get():
                    self.after(60000, self.start_scan)

            self.after(0, update_ui)

        threading.Thread(target=scan_thread, daemon=True).start()

    def stop_auto(self):
        self.auto_var.set(False)
        self.status.config(text="⏹ 自动刷新已停止（可手动点击“立即扫描”）")


if __name__ == "__main__":
    app = YaobiScanner()
    app.mainloop()
