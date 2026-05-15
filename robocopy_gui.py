import json
import locale
import subprocess
import threading
import tkinter as tk
import ctypes
import re
import sys
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:
    pystray = None
    Image = None
    ImageDraw = None


class RobocopyGui:
    def __init__(self, root: tk.Tk, is_autostart_launch: bool = False) -> None:
        self.root = root
        self.root.title("Robocopy Sync GUI")
        self.root.geometry("1200x760")
        self.jobs = []
        self.running_processes = {}
        self.log_file_handle = None
        self.autosave_after_id = None
        self.default_profile_path = Path(__file__).with_name("default_profile.json")
        self.profiles_dir = Path(__file__).with_name("profiles")
        self._last_saved_geometry = ""
        self.tray_icon = None
        self.tray_available = pystray is not None and Image is not None and ImageDraw is not None
        self.is_autostart_launch = is_autostart_launch
        self.start_prompt_done = False
        self._job_cmds = {}
        self._purge_deleted_dirs = {}
        self._purge_deleted_files = {}

        self.source_var = tk.StringVar()
        self.target_var = tk.StringVar()
        self.interval_var = tk.StringVar(value="60")
        self.log_to_file_var = tk.BooleanVar(value=False)
        self.log_file_var = tk.StringVar()
        self.profile_name_var = tk.StringVar()
        self.profile_select_var = tk.StringVar()
        self.startup_profile_var = tk.StringVar()
        self.start_minimized_to_tray_var = tk.BooleanVar(value=False)
        self.minimize_on_close_to_tray_var = tk.BooleanVar(value=True)

        # Klartext-Optionen (Anzeige) -> Robocopy-Schalter (intern)
        self.options = [
            (
                "Ziel exakt spiegeln (Dateien/Ordner, die in der Quelle fehlen, im Ziel löschen)",
                "/MIR",
                True,
            ),
            ("Unterordner kopieren, auch wenn leer", "/E", False),
            ("Nur neue oder geänderte Dateien kopieren", "/XO", False),
            ("Datei- und Ordnerattribute mitkopieren", "/COPY:DAT", False),
            ("Im restartfähigen Modus kopieren (robuster bei Abbrüchen)", "/Z", True),
            ("2 Sekunden zwischen Wiederholungsversuchen warten", "/W:2", True),
            ("Bei Fehlern maximal 3 Wiederholungsversuche", "/R:3", True),
            ("Ausgabe ohne Fortschrittsprozente (ruhigeres Log)", "/NP", True),
            ("Trockenlauf: nur anzeigen, nichts wirklich kopieren", "/L", False),
        ]
        self.option_vars = {}

        self._build_ui()
        self._register_autosave_triggers()
        self._load_default_profile_on_startup()
        self._apply_startup_profile_if_configured()
        self._init_tray_icon_if_available()
        self.root.bind("<Configure>", self._on_window_configure)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close_request)

        if self.start_minimized_to_tray_var.get() and self.is_autostart_launch:
            self.root.after(500, self._hide_to_tray)
        else:
            self.root.after(700, self._maybe_prompt_start_jobs)

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        # Job-Editor
        editor_frame = ttk.LabelFrame(container, text="Sync-Job hinzufügen/aktualisieren")
        editor_frame.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8))

        ttk.Label(editor_frame, text="Quelle:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(editor_frame, textvariable=self.source_var, width=75).grid(
            row=0, column=1, padx=8, pady=4, sticky="ew"
        )
        ttk.Button(editor_frame, text="Ordner wählen", command=self._choose_source).grid(
            row=0, column=2, pady=4
        )

        ttk.Label(editor_frame, text="Ziel:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(editor_frame, textvariable=self.target_var, width=75).grid(
            row=1, column=1, padx=8, pady=4, sticky="ew"
        )
        ttk.Button(editor_frame, text="Ordner wählen", command=self._choose_target).grid(
            row=1, column=2, pady=4
        )

        ttk.Button(editor_frame, text="Job hinzufügen", command=self.add_job).grid(
            row=2, column=0, pady=(8, 4), sticky="w"
        )
        ttk.Button(editor_frame, text="Auswahl laden", command=self.load_selected_job).grid(
            row=2, column=1, pady=(8, 4), sticky="w"
        )
        ttk.Button(editor_frame, text="Auswahl aktualisieren", command=self.update_selected_job).grid(
            row=2, column=1, pady=(8, 4)
        )
        ttk.Button(editor_frame, text="Auswahl entfernen", command=self.remove_selected_job).grid(
            row=2, column=2, pady=(8, 4), sticky="e"
        )
        editor_frame.columnconfigure(1, weight=1)

        # Job-Liste
        jobs_frame = ttk.LabelFrame(container, text="Mehrere Ordner-Syncs (alle werden gestartet)")
        jobs_frame.grid(row=1, column=0, columnspan=4, sticky="nsew", pady=8)
        self.jobs_tree = ttk.Treeview(
            jobs_frame,
            columns=("source", "target"),
            show="headings",
            height=8,
        )
        self.jobs_tree.heading("source", text="Quelle")
        self.jobs_tree.heading("target", text="Ziel")
        self.jobs_tree.column("source", width=520)
        self.jobs_tree.column("target", width=520)
        self.jobs_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scroll = ttk.Scrollbar(jobs_frame, command=self.jobs_tree.yview)
        tree_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.jobs_tree.configure(yscrollcommand=tree_scroll.set)

        # Ueberwachungsintervall
        interval_frame = ttk.LabelFrame(
            container, text="Automatischer Modus"
        )
        interval_frame.grid(row=2, column=0, columnspan=4, sticky="ew", pady=8)
        ttk.Label(interval_frame, text="Alle X Minuten auf Änderungen prüfen:").grid(
            row=0, column=0, padx=8, pady=8, sticky="w"
        )
        ttk.Entry(interval_frame, textvariable=self.interval_var, width=8).grid(
            row=0, column=1, padx=8, pady=8, sticky="w"
        )
        ttk.Label(
            interval_frame,
            text="(0 = nur ein einzelner Lauf, >0 = Dauerbetrieb mit Wiederholung)",
        ).grid(row=0, column=2, padx=8, pady=8, sticky="w")

        # Optionen
        options_header = ttk.Frame(container)
        options_header.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(8, 2))
        ttk.Label(
            options_header, text="Kopierregeln in Klartext (gelten für alle Jobs)"
        ).pack(side=tk.LEFT)
        ttk.Button(
            options_header,
            text="(i)",
            width=4,
            command=self.show_copy_rules_info,
        ).pack(side=tk.LEFT, padx=(8, 0))

        options_frame = ttk.LabelFrame(container, text="")
        options_frame.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        for idx, (label, switch, default) in enumerate(self.options):
            var = tk.BooleanVar(value=default)
            self.option_vars[switch] = var
            ttk.Checkbutton(options_frame, text=label, variable=var).grid(
                row=idx, column=0, sticky="w", padx=8, pady=2
            )

        # Profil + Logging
        profile_frame = ttk.LabelFrame(container, text="Profil und Logging")
        profile_frame.grid(row=5, column=0, columnspan=4, sticky="ew", pady=8)
        ttk.Label(profile_frame, text="Profilname:").grid(
            row=0, column=0, padx=(8, 4), pady=8, sticky="w"
        )
        ttk.Entry(profile_frame, textvariable=self.profile_name_var, width=24).grid(
            row=0, column=1, padx=4, pady=8, sticky="w"
        )
        ttk.Button(profile_frame, text="Profil speichern", command=self.save_profile).grid(
            row=0, column=2, padx=8, pady=8, sticky="w"
        )
        ttk.Label(profile_frame, text="Profil auswählen:").grid(
            row=0, column=3, padx=(16, 4), pady=8, sticky="w"
        )
        self.profile_dropdown = ttk.Combobox(
            profile_frame,
            textvariable=self.profile_select_var,
            state="readonly",
            width=28,
        )
        self.profile_dropdown.grid(row=0, column=4, padx=4, pady=8, sticky="w")
        self.profile_dropdown.bind("<<ComboboxSelected>>", self._on_profile_selected)
        ttk.Button(profile_frame, text="Profil laden", command=self.load_profile).grid(
            row=0, column=5, padx=8, pady=8, sticky="w"
        )
        ttk.Button(profile_frame, text="Liste aktualisieren", command=self.refresh_profile_dropdown).grid(
            row=0, column=6, padx=8, pady=8, sticky="w"
        )
        ttk.Label(profile_frame, text="Startprofil:").grid(
            row=1, column=0, padx=(8, 4), pady=8, sticky="w"
        )
        self.startup_profile_dropdown = ttk.Combobox(
            profile_frame,
            textvariable=self.startup_profile_var,
            state="readonly",
            width=28,
        )
        self.startup_profile_dropdown.grid(row=1, column=1, padx=4, pady=8, sticky="w")
        ttk.Button(
            profile_frame,
            text="Aktuelles als Startprofil",
            command=self.set_selected_as_startup_profile,
        ).grid(row=1, column=2, padx=8, pady=8, sticky="w")
        ttk.Checkbutton(
            profile_frame,
            text="Beim Programmstart minimiert in den Tray",
            variable=self.start_minimized_to_tray_var,
        ).grid(row=1, column=3, columnspan=2, padx=8, pady=8, sticky="w")
        ttk.Checkbutton(
            profile_frame,
            text="Beim Schließen in den Tray minimieren",
            variable=self.minimize_on_close_to_tray_var,
        ).grid(row=1, column=5, columnspan=2, padx=8, pady=8, sticky="w")
        ttk.Checkbutton(
            profile_frame,
            text="Log zusätzlich in Datei schreiben",
            variable=self.log_to_file_var,
        ).grid(row=2, column=0, columnspan=2, padx=8, pady=8, sticky="w")
        ttk.Entry(profile_frame, textvariable=self.log_file_var, width=70).grid(
            row=2, column=2, columnspan=4, padx=8, pady=8, sticky="ew"
        )
        ttk.Button(profile_frame, text="Datei wählen", command=self.choose_log_file).grid(
            row=2, column=6, padx=8, pady=8, sticky="w"
        )
        profile_frame.columnconfigure(1, weight=1)
        profile_frame.columnconfigure(4, weight=1)

        # Steuerung
        button_frame = ttk.Frame(container)
        button_frame.grid(row=6, column=0, columnspan=4, sticky="ew", pady=8)
        ttk.Button(button_frame, text="Alle Jobs starten", command=self.start_all).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Button(button_frame, text="Alle stoppen", command=self.stop_all).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        ttk.Button(button_frame, text="Log leeren", command=self.clear_log).pack(side=tk.LEFT)

        # Log + Statistik-Tabelle (Robocopy-Zusammenfassung lesbar als echte Spalten)
        log_outer = ttk.Frame(container)
        log_outer.grid(row=7, column=0, columnspan=4, sticky="nsew", pady=(6, 0))
        log_paned = ttk.PanedWindow(log_outer, orient=tk.VERTICAL)
        log_paned.pack(fill=tk.BOTH, expand=True)

        log_frame = ttk.LabelFrame(log_paned, text="Live-Log (Rohausgabe)")
        log_paned.add(log_frame, weight=3)
        self.log = tk.Text(log_frame, wrap=tk.WORD, height=12)
        self.log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.log.configure(font=("Consolas", 10))
        scrollbar = ttk.Scrollbar(log_frame, command=self.log.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log.configure(yscrollcommand=scrollbar.set)

        stats_frame = ttk.LabelFrame(log_paned, text="Zusammenfassung als Tabelle")
        log_paned.add(stats_frame, weight=2)
        cols = (
            "job",
            "zeile",
            "insgesamt",
            "kopiert",
            "geloescht",
            "uebersprungen",
            "keine_uebereinstimmung",
            "fehler",
            "extras",
        )
        self.stats_tree = ttk.Treeview(
            stats_frame,
            columns=cols,
            show="headings",
            height=6,
        )
        self.stats_tree.heading("job", text="Job")
        self.stats_tree.heading("zeile", text="Zeile")
        self.stats_tree.heading("insgesamt", text="Insgesamt")
        self.stats_tree.heading("kopiert", text="Kopiert")
        self.stats_tree.heading(
            "geloescht",
            text="Gelöscht (Extra bei /MIR)",
        )
        self.stats_tree.heading("uebersprungen", text="Übersprungen")
        self.stats_tree.heading(
            "keine_uebereinstimmung", text="Keine Übereinstimmung"
        )
        self.stats_tree.heading("fehler", text="FEHLER")
        self.stats_tree.heading("extras", text="Extras")
        self.stats_tree.column("job", width=44, stretch=False, anchor="center")
        self.stats_tree.column("zeile", width=90, stretch=False)
        for c in (
            "insgesamt",
            "kopiert",
            "geloescht",
            "uebersprungen",
            "keine_uebereinstimmung",
            "fehler",
            "extras",
        ):
            self.stats_tree.column(c, width=118, stretch=True, anchor="e")
        stats_scroll = ttk.Scrollbar(stats_frame, command=self.stats_tree.yview)
        stats_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.stats_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.stats_tree.configure(yscrollcommand=stats_scroll.set)

        container.columnconfigure(0, weight=1)
        container.rowconfigure(1, weight=1)
        container.rowconfigure(7, weight=1)

    def _choose_source(self) -> None:
        path = filedialog.askdirectory()
        if path:
            self.source_var.set(path)

    def _choose_target(self) -> None:
        path = filedialog.askdirectory()
        if path:
            self.target_var.set(path)

    def choose_log_file(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Logdatei wählen",
            defaultextension=".log",
            filetypes=[("Log-Datei", "*.log"), ("Textdatei", "*.txt"), ("Alle Dateien", "*.*")],
        )
        if path:
            self.log_file_var.set(path)

    def show_copy_rules_info(self) -> None:
        info_text = (
            "Kurzer Überblick zu wichtigen Kopierregeln:\n\n"
            "1) Datei- und Ordnerattribute mitkopieren (/COPY:DAT)\n"
            "- Kopiert neben dem Inhalt auch Attribute wie z. B. Schreibschutz,\n"
            "  versteckt, Archiv-Status und Zeitstempel.\n"
            "- Sinnvoll, wenn Ziel möglichst genau wie die Quelle aussehen soll.\n"
            "- Ohne diese Option kann es sein, dass Dateien zwar da sind, aber\n"
            "  Eigenschaften nicht exakt übereinstimmen.\n\n"
            "2) Ziel exakt spiegeln (/MIR)\n"
            "- Ziel wird 1:1 an die Quelle angepasst.\n"
            "- Neue/geänderte Dateien werden kopiert.\n"
            "- Dateien/Ordner, die nur im Ziel existieren, werden gelöscht.\n"
            "- Gut für echte Spiegel-Backups.\n\n"
            "3) Nur neue/geänderte Dateien kopieren (/XO)\n"
            "- Kopiert nur, wenn in der Quelle etwas neuer ist.\n"
            "- Löscht nichts im Ziel.\n"
            "- Gut für vorsichtige, additive Synchronisierung ohne Löschungen.\n\n"
            "Wichtig:\n"
            "- /MIR und /XO können zusammen widersprüchlich wirken.\n"
            "- Wenn du eine exakte Spiegelung willst, ist /MIR normalerweise die klare Wahl."
        )
        messagebox.showinfo("Hilfe zu Kopierregeln", info_text)

    def _timestamp(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _append_log(self, text: str) -> None:
        self.log.insert(tk.END, text)
        self.log.see(tk.END)
        self.root.update_idletasks()
        if self.log_to_file_var.get() and self.log_file_handle:
            self.log_file_handle.write(text)
            self.log_file_handle.flush()

    def _clear_stats_table(self) -> None:
        self.stats_tree.delete(*self.stats_tree.get_children())
        self._job_cmds.clear()
        self._purge_deleted_dirs.clear()
        self._purge_deleted_files.clear()

    def _split_robocopy_stat_cells(self, values_blob: str):
        """Teilt Robocopy-Zahlenzeilen in Spalten (meist 2+ Leerzeichen als Trenner)."""
        blob = values_blob.replace("\t", "  ")
        parts = [p.strip() for p in re.split(r"\s{2,}", blob) if p.strip()]
        return parts

    def _append_stats_row(
        self, job_id: int, row_label: str, cells, deleted_display: str = ""
    ):
        if len(cells) < 6:
            cells = list(cells) + [""] * (6 - len(cells))
        cells = cells[:6]
        self.stats_tree.insert(
            "",
            tk.END,
            values=(
                str(job_id),
                row_label,
                cells[0],
                cells[1],
                deleted_display,
                cells[2],
                cells[3],
                cells[4],
                cells[5],
            ),
        )
        self.stats_tree.yview_moveto(1.0)

    def _job_has_mir(self, job_id: int) -> bool:
        cmd = self._job_cmds.get(job_id, [])
        return any(str(part).upper() == "/MIR" for part in cmd)

    def _note_purge_deletion_line(self, job_id: int, line_lower: str) -> None:
        if not self._job_has_mir(job_id):
            return
        if "*extra dir" in line_lower or "*extra verz" in line_lower:
            self._purge_deleted_dirs[job_id] = self._purge_deleted_dirs.get(job_id, 0) + 1
        elif "*extra file" in line_lower or "*extra datei" in line_lower:
            self._purge_deleted_files[job_id] = self._purge_deleted_files.get(job_id, 0) + 1

    def _handle_robocopy_stdout_line(self, job_id: int, line: str) -> str:
        """Schreibt Rohzeile ins Log und füllt bei erkannten Zusammenfassungszeilen die Tabelle."""
        cleaned = line.replace("\x08", "").replace("\r", "")
        if cleaned.strip():
            self._append_log(f"[Job {job_id}] {cleaned}")

        line_lower = cleaned.lower()
        self._note_purge_deletion_line(job_id, line_lower)

        compact = " ".join(cleaned.split())
        if "Insgesamt" in compact and "Kopiert" in compact and "FEHLER" in compact:
            return ""

        match = re.match(r"^\s*(Verzeich\.|Dateien|Bytes|Zeiten)\s*:\s*(.*)$", cleaned)
        if not match:
            return ""

        label = match.group(1)
        values_blob = match.group(2).strip()
        cells = self._split_robocopy_stat_cells(values_blob)

        row_map = {
            "Verzeich.": "Verzeichnisse",
            "Dateien": "Dateien",
            "Bytes": "Bytes",
            "Zeiten": "Zeiten",
        }
        row_label = row_map.get(label, label)

        if len(cells) >= 6:
            deleted_display = ""
            if label == "Verzeich." and self._job_has_mir(job_id):
                deleted_display = str(self._purge_deleted_dirs.get(job_id, 0))
            elif label == "Dateien" and self._job_has_mir(job_id):
                deleted_display = str(self._purge_deleted_files.get(job_id, 0))

            self.root.after(
                0,
                lambda j=job_id, rl=row_label, c=list(cells), dd=deleted_display: self._append_stats_row(
                    j, rl, c, dd
                ),
            )
        return ""

    def _validate_paths(self, source: str, target: str) -> None:
        if not source or not target:
            raise ValueError("Bitte Quelle und Ziel auswählen.")
        if source == target:
            raise ValueError("Quelle und Ziel dürfen nicht identisch sein.")

    def _profile_payload(self):
        return {
            "editor_source": self.source_var.get().strip(),
            "editor_target": self.target_var.get().strip(),
            "interval_minutes": self.interval_var.get().strip(),
            "options": {switch: var.get() for switch, var in self.option_vars.items()},
            "jobs": self.jobs,
            "log_to_file": self.log_to_file_var.get(),
            "log_file_path": self.log_file_var.get().strip(),
            "window_geometry": self.root.geometry(),
            "selected_profile": self.profile_select_var.get().strip(),
            "startup_profile": self.startup_profile_var.get().strip(),
            "start_minimized_to_tray": self.start_minimized_to_tray_var.get(),
            "minimize_on_close_to_tray": self.minimize_on_close_to_tray_var.get(),
        }

    def _apply_profile_payload(self, payload) -> None:
        geometry = str(payload.get("window_geometry", "")).strip()
        if geometry:
            self.root.geometry(geometry)
            self._last_saved_geometry = geometry

        self.source_var.set(str(payload.get("editor_source", "")).strip())
        self.target_var.set(str(payload.get("editor_target", "")).strip())

        self.interval_var.set(str(payload.get("interval_minutes", "60")))
        options = payload.get("options", {})
        for switch, var in self.option_vars.items():
            var.set(bool(options.get(switch, var.get())))

        self.log_to_file_var.set(bool(payload.get("log_to_file", False)))
        self.log_file_var.set(str(payload.get("log_file_path", "")))
        self.profile_select_var.set(str(payload.get("selected_profile", "")).strip())
        self.startup_profile_var.set(str(payload.get("startup_profile", "")).strip())
        self.start_minimized_to_tray_var.set(bool(payload.get("start_minimized_to_tray", False)))
        self.minimize_on_close_to_tray_var.set(bool(payload.get("minimize_on_close_to_tray", True)))

        self.jobs = []
        self.jobs_tree.delete(*self.jobs_tree.get_children())
        for job in payload.get("jobs", []):
            source = str(job.get("source", "")).strip()
            target = str(job.get("target", "")).strip()
            if source and target:
                self.jobs.append({"source": source, "target": target})
                self.jobs_tree.insert("", tk.END, values=(source, target))

    def _save_profile_to_path(self, path: Path, silent: bool = False) -> bool:
        payload = self._profile_payload()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=True, indent=2)
            if not silent:
                self._append_log(f"[{self._timestamp()}] Profil gespeichert: {path}\n")
            return True
        except OSError as err:
            if not silent:
                messagebox.showerror("Fehler beim Speichern", str(err))
            return False

    def _sanitize_profile_name(self, raw_name: str) -> str:
        cleaned = "".join(ch for ch in raw_name.strip() if ch not in '\\/:*?"<>|')
        return cleaned.strip().strip(".")

    def _profile_path_by_name(self, profile_name: str) -> Path:
        return self.profiles_dir / f"{profile_name}.json"

    def _list_profile_names(self):
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        names = []
        for path in sorted(self.profiles_dir.glob("*.json"), key=lambda p: p.name.lower()):
            names.append(path.stem)
        return names

    def refresh_profile_dropdown(self) -> None:
        names = self._list_profile_names()
        self.profile_dropdown["values"] = names
        self.startup_profile_dropdown["values"] = names
        if not names:
            self.profile_select_var.set("")
            self.startup_profile_var.set("")
            return
        current = self.profile_select_var.get().strip()
        if current in names:
            self.profile_select_var.set(current)
        else:
            self.profile_select_var.set(names[0])
        startup_name = self.startup_profile_var.get().strip()
        if startup_name not in names:
            self.startup_profile_var.set(self.profile_select_var.get().strip())

    def _on_profile_selected(self, _event=None) -> None:
        selected = self.profile_select_var.get().strip()
        if selected:
            self.profile_name_var.set(selected)
        self._schedule_autosave()

    def set_selected_as_startup_profile(self) -> None:
        selected = self.profile_select_var.get().strip()
        if not selected:
            messagebox.showinfo("Hinweis", "Bitte zuerst ein Profil auswählen.")
            return
        self.startup_profile_var.set(selected)
        self._append_log(f"[{self._timestamp()}] Startprofil gesetzt: {selected}\n")
        self._schedule_autosave()

    def _load_profile_from_path(self, path: Path, silent: bool = False) -> bool:
        try:
            with open(path, "r", encoding="utf-8") as file:
                payload = json.load(file)
        except (OSError, json.JSONDecodeError) as err:
            if not silent:
                messagebox.showerror("Fehler beim Laden", str(err))
            return False

        self._apply_profile_payload(payload)
        if not silent:
            self._append_log(f"[{self._timestamp()}] Profil geladen: {path}\n")
        return True

    def _autosave_default_profile(self) -> None:
        self.autosave_after_id = None
        self._save_profile_to_path(self.default_profile_path, silent=True)

    def _schedule_autosave(self) -> None:
        if self.autosave_after_id is not None:
            self.root.after_cancel(self.autosave_after_id)
        # Kurzes Debounce, damit bei schnellen UI-Änderungen nicht dauernd geschrieben wird.
        self.autosave_after_id = self.root.after(400, self._autosave_default_profile)

    def _register_autosave_triggers(self) -> None:
        self.source_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.target_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.interval_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.log_to_file_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.log_file_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.profile_select_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.startup_profile_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.start_minimized_to_tray_var.trace_add("write", lambda *_: self._schedule_autosave())
        self.minimize_on_close_to_tray_var.trace_add("write", lambda *_: self._schedule_autosave())
        for var in self.option_vars.values():
            var.trace_add("write", lambda *_: self._schedule_autosave())

    def _load_default_profile_on_startup(self) -> None:
        self.refresh_profile_dropdown()
        if self.default_profile_path.exists():
            ok = self._load_profile_from_path(self.default_profile_path, silent=True)
            if ok:
                self.refresh_profile_dropdown()
                self._append_log(
                    f"[{self._timestamp()}] Standardprofil geladen: {self.default_profile_path}\n"
                )
        else:
            self._append_log(
                f"[{self._timestamp()}] Kein Standardprofil gefunden (wird automatisch erstellt).\n"
            )

    def _apply_startup_profile_if_configured(self) -> None:
        startup_name = self.startup_profile_var.get().strip()
        if not startup_name:
            return
        startup_path = self._profile_path_by_name(startup_name)
        if not startup_path.exists():
            self._append_log(
                f"[{self._timestamp()}] Startprofil nicht gefunden: {startup_name}\n"
            )
            return
        if self._load_profile_from_path(startup_path, silent=True):
            self.profile_select_var.set(startup_name)
            self.profile_name_var.set(startup_name)
            self._append_log(
                f"[{self._timestamp()}] Startprofil geladen: {startup_name}\n"
            )

    def _create_tray_image(self):
        # Einfaches, neutrales Tray-Icon.
        image = Image.new("RGB", (64, 64), color=(35, 35, 35))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((8, 8, 56, 56), radius=10, fill=(25, 125, 210))
        draw.text((20, 19), "S", fill=(255, 255, 255))
        return image

    def _init_tray_icon_if_available(self) -> None:
        if not self.tray_available:
            self._append_log(
                f"[{self._timestamp()}] Tray nicht verfügbar (pystray/Pillow fehlen).\n"
            )
            return

        menu = pystray.Menu(
            pystray.MenuItem(
                "Öffnen",
                lambda icon, item: self.root.after(0, self._show_from_tray),
                default=True,
            ),
            pystray.MenuItem("Sync starten", lambda icon, item: self.root.after(0, self.start_all)),
            pystray.MenuItem("Sync stoppen", lambda icon, item: self.root.after(0, self.stop_all)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Beenden", lambda icon, item: self.root.after(0, self.on_close)),
        )
        self.tray_icon = pystray.Icon(
            "robocopy-sync-gui",
            self._create_tray_image(),
            "Robocopy Sync GUI",
            menu,
        )
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _hide_to_tray(self) -> None:
        if not self.tray_available or not self.tray_icon:
            return
        self.root.withdraw()
        self._append_log(f"[{self._timestamp()}] Fenster in den Tray minimiert.\n")

    def _show_from_tray(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self._append_log(f"[{self._timestamp()}] Fenster aus dem Tray geöffnet.\n")
        self._maybe_prompt_start_jobs()

    def _maybe_prompt_start_jobs(self) -> None:
        if self.start_prompt_done:
            return
        self.start_prompt_done = True
        if not self.jobs or self.running_processes:
            return
        start_now = messagebox.askyesno(
            "Synchronisierung starten?",
            "Möchtest du die aktuell konfigurierten Jobs jetzt starten?",
        )
        if start_now:
            self.start_all()

    def _on_window_configure(self, _event=None) -> None:
        current = self.root.geometry()
        if current != self._last_saved_geometry:
            self._last_saved_geometry = current
            self._schedule_autosave()

    def add_job(self) -> None:
        source = self.source_var.get().strip()
        target = self.target_var.get().strip()
        try:
            self._validate_paths(source, target)
        except ValueError as err:
            messagebox.showerror("Ungültige Eingabe", str(err))
            return
        self.jobs.append({"source": source, "target": target})
        self.jobs_tree.insert("", tk.END, values=(source, target))
        self._append_log(
            f"[{self._timestamp()}] Synchronisierungsjob hinzugefügt: {source} -> {target}\n"
        )
        self._schedule_autosave()

    def load_selected_job(self) -> None:
        selected = self.jobs_tree.selection()
        if not selected:
            messagebox.showinfo("Hinweis", "Bitte zuerst einen Job in der Liste auswählen.")
            return
        item = self.jobs_tree.item(selected[0], "values")
        self.source_var.set(item[0])
        self.target_var.set(item[1])

    def update_selected_job(self) -> None:
        selected = self.jobs_tree.selection()
        if not selected:
            messagebox.showinfo("Hinweis", "Bitte zuerst einen Job in der Liste auswählen.")
            return
        source = self.source_var.get().strip()
        target = self.target_var.get().strip()
        try:
            self._validate_paths(source, target)
        except ValueError as err:
            messagebox.showerror("Ungültige Eingabe", str(err))
            return
        item_id = selected[0]
        index = self.jobs_tree.index(item_id)
        self.jobs[index] = {"source": source, "target": target}
        self.jobs_tree.item(item_id, values=(source, target))
        self._append_log(
            f"[{self._timestamp()}] Synchronisierungsjob aktualisiert: {source} -> {target}\n"
        )
        self._schedule_autosave()

    def remove_selected_job(self) -> None:
        selected = self.jobs_tree.selection()
        if not selected:
            messagebox.showinfo("Hinweis", "Bitte zuerst einen Job in der Liste auswählen.")
            return
        item_id = selected[0]
        index = self.jobs_tree.index(item_id)
        removed = self.jobs.pop(index)
        self.jobs_tree.delete(item_id)
        self._append_log(
            f"[{self._timestamp()}] Synchronisierungsjob entfernt: {removed['source']} -> {removed['target']}\n"
        )
        self._schedule_autosave()

    def _collect_base_switches(self):
        switches = []
        for switch, var in self.option_vars.items():
            if var.get():
                switches.append(switch)
        return switches

    def _build_command(self, source: str, target: str):
        interval_text = self.interval_var.get().strip()
        try:
            interval_num = int(interval_text)
            if interval_num < 0:
                raise ValueError
        except ValueError as exc:
            raise ValueError("Intervall muss eine ganze Zahl >= 0 sein.") from exc

        cmd = ["robocopy", source, target] + self._collect_base_switches()
        if interval_num > 0:
            cmd.append(f"/MOT:{interval_num}")
        return cmd

    def _open_log_file_if_needed(self) -> None:
        if not self.log_to_file_var.get():
            if self.log_file_handle:
                self.log_file_handle.close()
                self.log_file_handle = None
            return

        log_path = self.log_file_var.get().strip()
        if not log_path:
            raise ValueError("Bitte eine Logdatei auswählen.")

        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        if self.log_file_handle:
            self.log_file_handle.close()
        self.log_file_handle = open(log_path, "a", encoding="utf-8")
        self.log_file_handle.write(f"\n\n===== Session gestartet {self._timestamp()} =====\n")
        self.log_file_handle.flush()

    def _run_job(self, job_id: int, source: str, target: str, cmd):
        try:
            self._job_cmds[job_id] = list(cmd)
            self._purge_deleted_dirs[job_id] = 0
            self._purge_deleted_files[job_id] = 0

            # Robocopy schreibt typischerweise in die OEM-Codepage (Console-Codepage).
            # Mit GetOEMCP dekodieren wir Umlaute wie Ä/Ö/Ü zuverlässig.
            oem_encoding = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding=oem_encoding or locale.getpreferredencoding(False),
                errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.running_processes[job_id] = process
            self.root.after(
                0,
                self._append_log,
                f"[{self._timestamp()}] Job {job_id} gestartet: {source} -> {target}\n",
            )
            self.root.after(
                0,
                self._append_log,
                " ".join(f'"{part}"' if " " in part else part for part in cmd) + "\n",
            )

            assert process.stdout is not None
            for line in process.stdout:
                self.root.after(0, self._handle_robocopy_stdout_line, job_id, line)

            code = process.wait()
            self.root.after(
                0,
                self._append_log,
                f"[{self._timestamp()}] Job {job_id} beendet (Exit-Code {code})\n",
            )
        except Exception as err:
            self.root.after(0, self._append_log, f"[Job {job_id}] Fehler: {err}\n")
        finally:
            self.running_processes.pop(job_id, None)

    def start_all(self) -> None:
        if self.running_processes:
            messagebox.showinfo("Hinweis", "Es laufen bereits Jobs. Bitte erst stoppen.")
            return
        if not self.jobs:
            messagebox.showerror("Keine Jobs", "Bitte mindestens einen Sync-Job anlegen.")
            return

        try:
            self._open_log_file_if_needed()
        except ValueError as err:
            messagebox.showerror("Logging", str(err))
            return

        self._append_log("\n" + "-" * 100 + "\n")
        self._append_log(
            f"[{self._timestamp()}] Starte alle Synchronisierungsjobs ({len(self.jobs)} Stück)\n"
        )
        self._clear_stats_table()

        for idx, job in enumerate(self.jobs, start=1):
            try:
                cmd = self._build_command(job["source"], job["target"])
            except ValueError as err:
                messagebox.showerror("Ungültige Eingabe", str(err))
                return
            thread = threading.Thread(
                target=self._run_job,
                args=(idx, job["source"], job["target"], cmd),
                daemon=True,
            )
            thread.start()

    def stop_all(self) -> None:
        if not self.running_processes:
            self._append_log(f"[{self._timestamp()}] Es läuft aktuell kein Job.\n")
            return

        for job_id, process in list(self.running_processes.items()):
            if process.poll() is None:
                process.terminate()
                self._append_log(
                    f"[{self._timestamp()}] Stopp angefordert für Job {job_id}\n"
                )

    def save_profile(self) -> None:
        raw_name = self.profile_name_var.get().strip()
        profile_name = self._sanitize_profile_name(raw_name)
        if not profile_name:
            messagebox.showerror("Profilname fehlt", "Bitte einen gültigen Profilnamen eingeben.")
            return
        path = self._profile_path_by_name(profile_name)

        if self._save_profile_to_path(Path(path), silent=False):
            self.profile_select_var.set(profile_name)
            self.refresh_profile_dropdown()
            # Manuelles Speichern aktualisiert auch das Default-Profil.
            self._save_profile_to_path(self.default_profile_path, silent=True)

    def load_profile(self) -> None:
        profile_name = self.profile_select_var.get().strip()
        if not profile_name:
            messagebox.showinfo("Hinweis", "Bitte zuerst ein Profil im Dropdown auswählen.")
            return
        path = self._profile_path_by_name(profile_name)
        if not path.exists():
            messagebox.showerror("Profil nicht gefunden", f"Profildatei fehlt: {path}")
            self.refresh_profile_dropdown()
            return

        if self._load_profile_from_path(Path(path), silent=False):
            self.profile_name_var.set(profile_name)
            # Nach Laden direkt als Default sichern.
            self._save_profile_to_path(self.default_profile_path, silent=True)

    def clear_log(self) -> None:
        self.log.delete("1.0", tk.END)
        self._clear_stats_table()

    def on_close(self) -> None:
        self._save_profile_to_path(self.default_profile_path, silent=True)
        if self.log_file_handle:
            self.log_file_handle.close()
            self.log_file_handle = None
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        self.root.destroy()

    def on_close_request(self) -> None:
        if self.minimize_on_close_to_tray_var.get() and self.tray_available:
            self._hide_to_tray()
            return
        self.on_close()


def main() -> None:
    is_autostart_launch = "--autostart" in {arg.lower() for arg in sys.argv[1:]}
    root = tk.Tk()
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    RobocopyGui(root, is_autostart_launch=is_autostart_launch)
    root.mainloop()


if __name__ == "__main__":
    main()
