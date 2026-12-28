#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GUI-редактор манифеста фиксов сборок McSkill.

Папка modpacks_fixes содержит manifest.json и подпапки с ID сборок:
    modpacks_fixes/
      manifest.json
      manifest.py
      102/
        config/example.toml

Скрипт сканирует файлы в подпапках сборок, считает SHA-256/размер,
позволяет выбрать статус совместимости, версию фикса и отметить
каждый файл как обязательный или необязательный.
"""

import hashlib
import json
import os
import tkinter as tk
from tkinter import messagebox, ttk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MANIFEST_PATH = os.path.join(BASE_DIR, "manifest.json")

STATUS_CHOICES = [
    ("not_tested", "Не проверено", "#E6B800", "#1a1a1a"),
    ("not_launching", "Не запускается", "#E53935", "#ffffff"),
    ("launching_with_errors", "Запускается с ошибками", "#FB8C00", "#1a1a1a"),
    ("launching", "Запускается", "#29B6F6", "#102027"),
    ("optimized", "Оптимизировано", "#43A047", "#ffffff"),
]
STATUS_LABELS = {code: label for code, label, _, _ in STATUS_CHOICES}
STATUS_COLORS = {code: bg for code, _, bg, _ in STATUS_CHOICES}


def load_manifest():
    result = {"format": 1, "builds": {}}
    if not os.path.exists(MANIFEST_PATH):
        return result
    try:
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            builds = data.get("builds", data)
            if isinstance(builds, dict):
                result["builds"] = builds
            result["format"] = data.get("format", 1)
    except Exception as exc:
        messagebox.showwarning("manifest.json", "Не удалось прочитать манифест: %s" % exc)
    return result


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def normalize_build(build_id, raw):
    raw = raw if isinstance(raw, dict) else {}
    files = []
    seen = set()
    raw_files = raw.get("files")
    if isinstance(raw_files, list):
        for item in raw_files:
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            if not isinstance(path, str) or not path:
                continue
            path = path.replace("\\", "/").lstrip("/")
            key = path.lower()
            if key in seen:
                continue
            seen.add(key)
            files.append({
                "path": path,
                "required": bool(item.get("required", False)),
                "sha256": item.get("sha256", ""),
                "size": int(item.get("size", 0) or 0),
            })
    status = str(raw.get("status", "not_tested"))
    if status not in STATUS_LABELS:
        status = "not_tested"
    return {
        "title": str(raw.get("title", "") or ""),
        "mc_version": str(raw.get("mc_version", raw.get("version", "")) or ""),
        "status": status,
        "fix_version": int(raw.get("fix_version", raw.get("fixVersion", 1)) or 1),
        "files": sorted(files, key=lambda x: x["path"].lower()),
    }


def build_folder(build_id):
    return os.path.join(BASE_DIR, str(build_id))


def scan_build_files(build_id, old_files):
    folder = build_folder(build_id)
    old_required = {}
    for item in old_files or []:
        old_required[item.get("path", "").replace("\\", "/").lower()] = bool(item.get("required", False))
    files = []
    if not os.path.isdir(folder):
        return None
    for root, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for name in names:
            if name in (".DS_Store", "Thumbs.db") or name.endswith(".pyc"):
                continue
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder).replace("\\", "/")
            if rel in ("manifest.json", "manifest.py"):
                continue
            try:
                size = os.path.getsize(full)
                sha = sha256_file(full)
            except OSError:
                continue
            files.append({
                "path": rel,
                "required": old_required.get(rel.lower(), False),
                "sha256": sha,
                "size": size,
            })
    return sorted(files, key=lambda x: x["path"].lower())


class ManifestEditor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("McSkill — редактор manifest.json")
        self.geometry("940x680")
        self.minsize(820, 560)

        self.manifest = load_manifest()
        self.builds = {}
        self.current_build = None
        self.visible_files = []  # list of dicts shown in tree
        self._display_to_id = {}
        self._updating_ui = False

        self._build_ui()
        self.reload_data()

    def _build_ui(self):
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Сборка (ID):").pack(side="left")
        self.build_var = tk.StringVar()
        self.build_combo = ttk.Combobox(top, textvariable=self.build_var, state="readonly", width=42)
        self.build_combo.pack(side="left", padx=(6, 10))
        self.build_combo.bind("<<ComboboxSelected>>", self._on_build_selected)

        ttk.Button(top, text="Пересканировать всё", command=self.reload_data).pack(side="left")
        ttk.Button(top, text="Сохранить manifest.json", command=self.save_manifest).pack(side="right")

        status_frame = ttk.LabelFrame(self, text="Статус совместимости", padding=10)
        status_frame.pack(fill="x", padx=10, pady=(0, 8))
        self.status_var = tk.StringVar(value="not_tested")
        self.status_buttons = {}
        for code, label, bg, fg in STATUS_CHOICES:
            rb = tk.Radiobutton(
                status_frame, text=label, value=code, variable=self.status_var,
                indicatoron=0, width=max(17, len(label)), pady=8, bg=bg, fg=fg,
                activebackground=bg, activeforeground=fg,
                selectcolor=bg, relief="raised", bd=2,
                command=self._on_status_changed,
            )
            rb.pack(side="left", padx=3)
            self.status_buttons[code] = rb

        meta = ttk.Frame(self, padding=(10, 0, 10, 8))
        meta.pack(fill="x")
        ttk.Label(meta, text="Название модпака:").pack(side="left")
        self.title_var = tk.StringVar()
        self.title_entry = ttk.Entry(meta, textvariable=self.title_var, width=28)
        self.title_entry.pack(side="left", padx=(6, 18))
        ttk.Label(meta, text="Версия Minecraft:").pack(side="left")
        self.mc_version_var = tk.StringVar()
        self.mc_version_entry = ttk.Entry(meta, textvariable=self.mc_version_var, width=10)
        self.mc_version_entry.pack(side="left", padx=(6, 0))
        self.title_entry.bind("<FocusOut>", lambda e: self._on_meta_changed())
        self.mc_version_entry.bind("<FocusOut>", lambda e: self._on_meta_changed())

        options = ttk.Frame(self, padding=(10, 0, 10, 8))
        options.pack(fill="x")
        ttk.Label(options, text="Версия фикса:").pack(side="left")
        self.version_var = tk.StringVar(value="1")
        self.version_spin = ttk.Spinbox(options, from_=1, to=999999, width=8, textvariable=self.version_var,
                                        command=self._on_version_changed)
        self.version_spin.pack(side="left", padx=(6, 16))
        self.version_spin.bind("<FocusOut>", lambda e: self._on_version_changed())
        self.version_spin.bind("<Return>", lambda e: self._on_version_changed())

        self.required_var = tk.BooleanVar(value=False)
        self.required_check = ttk.Checkbutton(
            options, text="Обязательный файл (принудительное обновление при изменении)",
            variable=self.required_var, command=self._on_required_toggled,
        )
        self.required_check.pack(side="left")

        ttk.Button(options, text="Пересканировать сборку", command=self._rescan_current).pack(side="right")

        info = ttk.Frame(self, padding=(10, 0, 10, 4))
        info.pack(fill="x")
        self.build_info_var = tk.StringVar(value="")
        ttk.Label(info, textvariable=self.build_info_var).pack(side="left")

        columns = ("path", "required", "size", "sha256")
        tree_frame = ttk.Frame(self, padding=10)
        tree_frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("path", text="Файл (относительно папки сборки)")
        self.tree.heading("required", text="Обязательный")
        self.tree.heading("size", text="Размер")
        self.tree.heading("sha256", text="SHA-256")
        self.tree.column("path", width=360, anchor="w")
        self.tree.column("required", width=100, anchor="center")
        self.tree.column("size", width=90, anchor="e")
        self.tree.column("sha256", width=280, anchor="w")
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_file_selected)
        self.tree.bind("<Double-1>", self._on_file_double_click)
        self.tree.tag_configure("required", background="#3A2F1F")
        self.tree.tag_configure("optional", background="")

        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.pack(fill="x")
        self.path_var = tk.StringVar(value=MANIFEST_PATH)
        ttk.Label(bottom, textvariable=self.path_var, foreground="#777").pack(side="left")

    def _display_for_build(self, bid):
        data = self.builds.get(bid, {})
        title = data.get("title") or "название не указано"
        version = data.get("mc_version") or "?"
        return "%s — %s (%s)" % (bid, title, version)

    def _refresh_build_combo_labels(self):
        values = []
        self._display_to_id = {}
        for bid in sorted(self.builds.keys(), key=lambda x: int(x)):
            label = self._display_for_build(bid)
            values.append(label)
            self._display_to_id[label] = bid
        self.build_combo["values"] = values
        return values

    def _commit_current_fields(self):
        if self._updating_ui:
            return
        if not self.current_build or self.current_build not in self.builds:
            return
        data = self.builds[self.current_build]
        data["status"] = self.status_var.get()
        data["title"] = self.title_var.get().strip()
        data["mc_version"] = self.mc_version_var.get().strip()
        try:
            data["fix_version"] = max(1, int(str(self.version_var.get()).strip() or "1"))
        except ValueError:
            data["fix_version"] = 1
        self.version_var.set(str(data["fix_version"]))

    def _on_meta_changed(self):
        self._commit_current_fields()
        if not self.current_build or self.current_build not in self.builds:
            return
        self._refresh_build_combo_labels()
        self.build_var.set(self._display_for_build(self.current_build))
        data = self.builds[self.current_build]
        self.build_info_var.set("ID %s · %s · Minecraft %s" % (
            self.current_build,
            data.get("title") or "название не указано",
            data.get("mc_version") or "?",
        ))

    def reload_data(self):
        self._commit_current_fields()
        self.manifest = load_manifest()
        old_builds = self.manifest.get("builds", {})
        ids = set()
        for bid in old_builds.keys():
            if str(bid).isdigit():
                ids.add(str(bid))
        try:
            for name in os.listdir(BASE_DIR):
                if name.isdigit() and os.path.isdir(os.path.join(BASE_DIR, name)):
                    ids.add(name)
        except OSError:
            pass
        self.builds = {}
        for bid in sorted(ids, key=lambda x: int(x)):
            raw_old = old_builds.get(bid)
            if raw_old is None:
                raw_old = old_builds.get(int(bid))
            old = normalize_build(bid, raw_old or {})
            if os.path.isdir(build_folder(bid)):
                files = scan_build_files(bid, old.get("files", []))
                old["files"] = files if files is not None else []
            self.builds[bid] = old

        values = self._refresh_build_combo_labels()
        if not values:
            self.current_build = None
            self.build_var.set("")
            self._refresh_tree()
            return
        if self.current_build not in self.builds:
            self.current_build = sorted(self.builds.keys(), key=lambda x: int(x))[0]
        self.build_var.set(self._display_for_build(self.current_build))
        self._load_build_into_ui()

    def _on_build_selected(self, event=None):
        self._commit_current_fields()
        new_id = self._display_to_id.get(self.build_var.get())
        if new_id is None:
            return
        self.current_build = new_id
        self._load_build_into_ui()

    def _load_build_into_ui(self):
        if not self.current_build or self.current_build not in self.builds:
            return
        self._updating_ui = True
        try:
            data = self.builds[self.current_build]
            self.status_var.set(data.get("status", "not_tested"))
            self.version_var.set(str(data.get("fix_version", 1)))
            self.title_var.set(data.get("title", ""))
            self.mc_version_var.set(data.get("mc_version", ""))
            self.build_var.set(self._display_for_build(self.current_build))
            self._refresh_tree()
            folder = build_folder(self.current_build)
            exists = os.path.isdir(folder)
            self.build_info_var.set(
                "ID %s · %s · Minecraft %s · папка: %s%s" % (
                    self.current_build,
                    data.get("title") or "название не указано",
                    data.get("mc_version") or "?",
                    folder,
                    "" if exists else " (папка отсутствует — файлы не сканируются)",
                )
            )
        finally:
            self._updating_ui = False

    def _refresh_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.visible_files = []
        if not self.current_build or self.current_build not in self.builds:
            return
        for f in self.builds[self.current_build].get("files", []):
            self.visible_files.append(f)
            iid = str(len(self.visible_files) - 1)
            req = "Да" if f.get("required") else "Нет"
            self.tree.insert(
                "", "end", iid=iid,
                values=(f.get("path", ""), req, f.get("size", 0), f.get("sha256", "")),
                tags=("required",) if f.get("required") else ("optional",),
            )

    def _selected_file_indices(self):
        return [int(iid) for iid in self.tree.selection() if iid.isdigit()]

    def _on_file_selected(self, event=None):
        idxs = self._selected_file_indices()
        if not idxs:
            return
        self.required_var.set(bool(self.visible_files[idxs[0]].get("required")))

    def _on_file_double_click(self, event=None):
        self._toggle_selected_required()

    def _on_required_toggled(self):
        if not self.current_build:
            return
        idxs = self._selected_file_indices()
        if not idxs:
            return
        value = bool(self.required_var.get())
        for idx in idxs:
            if 0 <= idx < len(self.visible_files):
                self.visible_files[idx]["required"] = value
        self._refresh_tree()
        self.tree.selection_set([str(i) for i in idxs if i < len(self.visible_files)])

    def _toggle_selected_required(self):
        idxs = self._selected_file_indices()
        if not idxs:
            return
        value = not bool(self.visible_files[idxs[0]].get("required"))
        self.required_var.set(value)
        self._on_required_toggled()

    def _on_status_changed(self):
        if self.current_build and self.current_build in self.builds:
            self.builds[self.current_build]["status"] = self.status_var.get()

    def _on_version_changed(self):
        if not self.current_build or self.current_build not in self.builds:
            return
        try:
            value = max(1, int(str(self.version_var.get()).strip() or "1"))
        except ValueError:
            value = 1
        self.builds[self.current_build]["fix_version"] = value
        self.version_var.set(str(value))

    def _rescan_current(self):
        if not self.current_build or self.current_build not in self.builds:
            return
        self._commit_current_fields()
        self._refresh_build_combo_labels()
        self.build_var.set(self._display_for_build(self.current_build))
        old_files = self.builds[self.current_build].get("files", [])
        scanned = scan_build_files(self.current_build, old_files)
        if scanned is None:
            messagebox.showinfo("Сканирование", "Папка сборки %s не найдена:\n%s" % (
                self.current_build, build_folder(self.current_build)))
            return
        self.builds[self.current_build]["files"] = scanned
        self._refresh_tree()
        self.build_info_var.set("Найдено файлов: %d" % len(scanned))

    def save_manifest(self):
        self._commit_current_fields()
        output_builds = {}
        for bid in sorted(self.builds.keys(), key=lambda x: int(x)):
            raw = self.builds[bid]
            output_builds[bid] = {
                "title": raw.get("title", ""),
                "mc_version": raw.get("mc_version", ""),
                "status": raw.get("status", "not_tested"),
                "fix_version": int(raw.get("fix_version", 1) or 1),
                "files": sorted(
                    [
                        {
                            "path": f.get("path", ""),
                            "required": bool(f.get("required", False)),
                            "sha256": f.get("sha256", ""),
                            "size": int(f.get("size", 0) or 0),
                        }
                        for f in raw.get("files", [])
                        if f.get("path")
                    ],
                    key=lambda x: x["path"].lower(),
                ),
            }
        manifest = {"format": 1, "builds": output_builds}
        try:
            with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)
                f.write("\n")
            self.manifest = manifest
            self._refresh_build_combo_labels()
            if self.current_build:
                self.build_var.set(self._display_for_build(self.current_build))
                self._load_build_into_ui()
            messagebox.showinfo("Готово", "Манифест сохранён:\n%s" % MANIFEST_PATH)
        except Exception as exc:
            messagebox.showerror("Ошибка", "Не удалось сохранить манифест:\n%s" % exc)


def main():
    app = ManifestEditor()
    app.mainloop()


if __name__ == "__main__":
    main()
