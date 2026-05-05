import psutil
import platform
import socket
import os
import webbrowser
import threading
import time
import tkinter as tk
import customtkinter as ctk
from datetime import timedelta

# --- БЕЗОПАСНЫЙ ИМПОРТ ---
try:
    import GPUtil
    GPU_SUPPORT = True
except:
    GPU_SUPPORT = False

# --- ГЛОБАЛЬНЫЙ КЭШ ДАННЫХ ---
sys_data = {
    "cpu_p": 0, "ram_p": 0, "gpu_p": 0,
    "net_down": "0", "net_up": "0",
    "uptime": "00:00:00", "disk_info": "",
    "top_ps_text": "Sinfo: Анализ...",
    "all_ps_list": [],
    "os_info": "",
    "static_ready": False
}

STATIC_INFO = {"cpu": "N/A", "mb": "N/A", "bios": "N/A", "gpu": "N/A"}

def background_worker():
    """Фоновый поток: сбор данных без нагрузки на интерфейс"""
    global sys_data, STATIC_INFO
    
    if not sys_data["static_ready"]:
        if platform.system() == "Windows":
            try:
                # 1. Процессор через реестр
                import winreg
                key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
                STATIC_INFO["cpu"], _ = winreg.QueryValueEx(key, "ProcessorNameString")
                winreg.CloseKey(key)
                
                # 2. Материнка и BIOS через WMI
                import wmi
                w = wmi.WMI()
                board = w.Win32_BaseBoard()[0]
                bios = w.Win32_BIOS()[0]
                STATIC_INFO["mb"] = f"Manufacturer: {board.Manufacturer}\nModel: {board.Product}"
                STATIC_INFO["bios"] = f"Ver: {bios.SMBIOSBIOSVersion}\nDate: {bios.ReleaseDate[:8] if bios.ReleaseDate else 'N/A'}"
            except: 
                STATIC_INFO["cpu"] = platform.processor()
                STATIC_INFO["mb"] = "Board info N/A"
            
        sys_data["os_info"] = f"OS: {platform.system()} {platform.release()}\nUser: {os.getlogin()}\nHost: {socket.gethostname()}"
        sys_data["static_ready"] = True

    last_recv = psutil.net_io_counters().bytes_recv
    last_sent = psutil.net_io_counters().bytes_sent

    while True:
        try:
            # Сетевые показатели
            curr_net = psutil.net_io_counters()
            sys_data["net_down"] = f"{(curr_net.bytes_recv - last_recv)/1024:.1f}"
            sys_data["net_up"] = f"{(curr_net.bytes_sent - last_sent)/1024:.1f}"
            last_recv, last_sent = curr_net.bytes_recv, curr_net.bytes_sent

            # Системные ресурсы
            sys_data["cpu_p"] = psutil.cpu_percent()
            sys_data["ram_p"] = psutil.virtual_memory().percent
            
            if GPU_SUPPORT:
                try:
                    gpus = GPUtil.getGPUs()
                    if gpus:
                        sys_data["gpu_p"] = gpus[0].load * 100
                        STATIC_INFO["gpu"] = gpus[0].name
                except: pass

            # Процессы (защищенный сбор)
            procs = []
            for p in psutil.process_iter(['name', 'pid', 'cpu_percent', 'memory_info']):
                try:
                    pi = p.info
                    if pi['name'] and pi['pid'] is not None and pi['memory_info']:
                        procs.append(pi)
                except: continue
            
            procs.sort(key=lambda x: x['memory_info'].rss, reverse=True)
            sys_data["top_ps_text"] = "\n".join([f"{p['name'][:12]:<12} | {p['memory_info'].rss//1024**2}MB" for p in procs[:3]])
            sys_data["all_ps_list"] = procs[:15]

            # Uptime & Disk
            sys_data["uptime"] = str(timedelta(seconds=int(time.time() - psutil.boot_time())))
            d = psutil.disk_usage('/')
            sys_data["disk_info"] = f"{d.used//1024**3}GB / {d.total//1024**3}GB ({d.percent}%)"
        except: pass
        time.sleep(1)

# --- UI КОМПОНЕНТЫ ---
COLOR_BG = "#050A14"
COLOR_SIDEBAR = "#08101E"
COLOR_CARD = "#0F192E"
COLOR_ACCENT = "#00D2FF"
COLOR_TEXT = "#E1E1E1"

class CircularProgress(ctk.CTkCanvas):
    def __init__(self, master, size=115, title="LOAD", **kwargs):
        super().__init__(master, width=size, height=size, bg=COLOR_CARD, highlightthickness=0, **kwargs)
        self.size, self.title = size, title
        self.curr_v, self.target_v = 0.0, 0.0
        self.create_widgets()
        self.animate()

    def create_widgets(self):
        p = 10
        self.create_oval(p, p, self.size-p, self.size-p, outline="#1B2A4A", width=8)
        self.label_p = self.create_text(self.size/2, self.size/2 - 8, text="0%", fill=COLOR_TEXT, font=("Segoe UI", 16, "bold"))
        self.label_t = self.create_text(self.size/2, self.size/2 + 18, text=self.title, fill="#5A7092", font=("Segoe UI", 8, "bold"))

    def animate(self):
        # Коэффициент 0.2 для максимальной плавности
        step = (self.target_v - self.curr_v) * 0.2
        if abs(step) > 0.01:
            self.curr_v += step
            self.draw(self.curr_v)
        self.after(30, self.animate)

    def draw(self, v):
        self.delete("progress")
        v = min(max(v, 0.1), 100)
        color = COLOR_ACCENT if v < 85 else "#FF3E3E"
        p, extent = 10, -(v * 3.599)
        self.create_arc(p, p, self.size-p, self.size-p, outline=color, width=8, style="arc", start=90, extent=extent, tags="progress")
        self.itemconfig(self.label_p, text=f"{int(v)}%")

class SinfoApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Sinfo")
        self.geometry("1100x680")
        self.configure(fg_color=COLOR_BG)

        self.process_widgets = {}
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Сайдбар
        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0, fg_color=COLOR_SIDEBAR)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        ctk.CTkLabel(self.sidebar, text="Sinfo", font=("Consolas", 42, "bold"), text_color=COLOR_ACCENT).pack(pady=40)
        
        self.btn_dash = ctk.CTkButton(self.sidebar, text="📊 Дашборд", fg_color=COLOR_CARD, command=self.show_dashboard)
        self.btn_dash.pack(pady=10, padx=20, fill="x")
        self.btn_proc = ctk.CTkButton(self.sidebar, text="📋 Процессы", fg_color="transparent", command=self.show_processes)
        self.btn_proc.pack(pady=10, padx=20, fill="x")

        self.author_lbl = ctk.CTkLabel(self.sidebar, text="GitHub: Jingarik", font=("Segoe UI", 11), text_color="#5A7092")
        self.author_lbl.pack(side="bottom", pady=20)

        # Контейнеры
        self.dash_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.proc_frame = ctk.CTkFrame(self, fg_color="transparent")
        
        self.setup_dashboard()
        self.setup_process_view()
        self.show_dashboard()
        self.update_ui()

    def setup_dashboard(self):
        # Ряд 1: Индикаторы
        r1 = ctk.CTkFrame(self.dash_frame, fg_color=COLOR_CARD, corner_radius=20)
        r1.pack(fill="x", pady=(0, 15))
        self.cpu_g = CircularProgress(r1, title="CPU LOAD"); self.cpu_g.pack(side="left", padx=30, pady=25)
        self.ram_g = CircularProgress(r1, title="RAM USED"); self.ram_g.pack(side="left", padx=30, pady=25)
        self.gpu_g = CircularProgress(r1, title="GPU LOAD"); self.gpu_g.pack(side="left", padx=30, pady=25)
        self.net_lbl = ctk.CTkLabel(r1, text="Net: --", font=("Consolas", 12), text_color=COLOR_ACCENT)
        self.net_lbl.pack(side="right", padx=40)

        # Ряд 2: Три панели
        r2 = ctk.CTkFrame(self.dash_frame, fg_color="transparent")
        r2.pack(fill="x", pady=10)
        r2.grid_columnconfigure((0,1,2), weight=1)

        self.mb_lbl = self.create_card(r2, 0, "🔌 Board Info", "...")
        self.bios_lbl = self.create_card(r2, 1, "💾 BIOS Detail", "...")
        self.top_lbl = self.create_card(r2, 2, "🔥 Top Apps", "...", color="#FF8E2B")

        # Ряд 3: Hardware Details
        self.hw_card = ctk.CTkFrame(self.dash_frame, fg_color=COLOR_CARD, corner_radius=20)
        self.hw_card.pack(fill="x", pady=15)
        ctk.CTkLabel(self.hw_card, text="⚙️ Hardware Summary", font=("Segoe UI", 16, "bold"), text_color=COLOR_ACCENT).pack(padx=20, pady=15, anchor="w")
        self.hw_lbl = ctk.CTkLabel(self.hw_card, text="", justify="left", font=("Consolas", 12))
        self.hw_lbl.pack(padx=25, pady=(0, 25), anchor="w")

    def create_card(self, master, col, title, text, color=COLOR_ACCENT):
        c = ctk.CTkFrame(master, fg_color=COLOR_CARD, corner_radius=20)
        c.grid(row=0, column=col, sticky="nsew", padx=5)
        ctk.CTkLabel(c, text=title, font=("Segoe UI", 14, "bold"), text_color=color).pack(padx=20, pady=15, anchor="w")
        l = ctk.CTkLabel(c, text=text, justify="left", font=("Segoe UI", 11))
        l.pack(padx=20, pady=(0, 20), anchor="w")
        return l

    def setup_process_view(self):
        header = ctk.CTkFrame(self.proc_frame, fg_color=COLOR_SIDEBAR, height=40)
        header.pack(fill="x", padx=10, pady=10)
        ctk.CTkLabel(header, text="  Process Name", width=300, anchor="w", font=("Segoe UI", 13, "bold")).pack(side="left")
        ctk.CTkLabel(header, text="CPU %", width=100, font=("Segoe UI", 13, "bold")).pack(side="left")
        ctk.CTkLabel(header, text="RAM (MB)", width=120, font=("Segoe UI", 13, "bold")).pack(side="left")
        ctk.CTkLabel(header, text="Action", width=100, font=("Segoe UI", 13, "bold")).pack(side="left")
        self.proc_scroll = ctk.CTkScrollableFrame(self.proc_frame, fg_color=COLOR_CARD, corner_radius=15)
        self.proc_scroll.pack(fill="both", expand=True, padx=10, pady=5)

    def show_dashboard(self):
        self.proc_frame.grid_forget(); self.dash_frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
        self.btn_dash.configure(fg_color=COLOR_CARD); self.btn_proc.configure(fg_color="transparent")

    def show_processes(self):
        self.dash_frame.grid_forget(); self.proc_frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
        self.btn_proc.configure(fg_color=COLOR_CARD); self.btn_dash.configure(fg_color="transparent")

    def update_ui(self):
        try:
            # Датчики
            self.cpu_g.target_v = sys_data["cpu_p"]
            self.ram_g.target_v = sys_data["ram_p"]
            self.gpu_g.target_v = sys_data["gpu_p"]
            
            # Статика и сеть
            self.net_lbl.configure(text=f"⬇ {sys_data['net_down']} KB/s\n⬆ {sys_data['net_up']} KB/s")
            self.mb_lbl.configure(text=STATIC_INFO["mb"])
            self.bios_lbl.configure(text=STATIC_INFO["bios"])
            self.top_lbl.configure(text=sys_data["top_ps_text"] if sys_data["top_ps_text"] else "Sinfo: Ждите...")

            # Подвал
            self.hw_lbl.configure(text=f"CPU: {STATIC_INFO['cpu']}\nGPU: {STATIC_INFO['gpu']}\nDisk: {sys_data['disk_info']}\nUp:  {sys_data['uptime']}")

            # Таблица процессов
            if self.proc_frame.winfo_viewable() and sys_data["all_ps_list"]:
                cur_ps = sys_data["all_ps_list"]
                cur_pids = [p['pid'] for p in cur_ps]
                
                for pid in list(self.process_widgets.keys()):
                    if pid not in cur_pids:
                        self.process_widgets[pid]['f'].destroy(); del self.process_widgets[pid]
                
                for p in cur_ps:
                    pid = p['pid']
                    cv, rv = f"{p['cpu_percent']}%", f"{p['memory_info'].rss//1024**2} MB"
                    if pid in self.process_widgets:
                        self.process_widgets[pid]['c'].configure(text=cv)
                        self.process_widgets[pid]['r'].configure(text=rv)
                    else:
                        row = ctk.CTkFrame(self.proc_scroll, fg_color="transparent")
                        row.pack(fill="x", pady=2)
                        ctk.CTkLabel(row, text=f"  {p['name'][:25]}", width=300, anchor="w", font=("Consolas", 12)).pack(side="left")
                        c_l = ctk.CTkLabel(row, text=cv, width=100, text_color=COLOR_ACCENT); c_l.pack(side="left")
                        r_l = ctk.CTkLabel(row, text=rv, width=120); r_l.pack(side="left")
                        ctk.CTkButton(row, text="Kill", width=70, height=24, fg_color="#331111", hover_color="#FF3E3E", 
                                      command=lambda p=pid: [psutil.Process(p).terminate()]).pack(side="left", padx=10)
                        self.process_widgets[pid] = {'f': row, 'c': c_l, 'r': r_l}
        except: pass
        self.after(600, self.update_ui)

if __name__ == "__main__":
    # pip install psutil customtkinter wmi GPUtil setuptools
    threading.Thread(target=background_worker, daemon=True).start()
    app = SinfoApp()
    app.mainloop()