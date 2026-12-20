from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import customtkinter as ctk

from config import CONFIG

# Único ponto em que o tradutor usa o app: esta janela antiga baixa o capítulo pelo
# downloader do MangaDex, que mora em app/. O pipeline de tradução em si não depende do app.
sys.path.append(str(Path(__file__).resolve().parent.parent / "app"))
from mangadex_dl import MangaDexDownloader, MangaDexError  # noqa: E402

ctk.set_appearance_mode("dark")

TRANSLATE_WORKERS = 2


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


class MangaApp(ctk.CTk):

    def __init__(self):
        super().__init__()
        self.title("MangaDex Downloader & Gemini Translator")
        self.geometry("700x600")
        self.configure(fg_color="#0d0d0d")

        self.downloader = MangaDexDownloader()
        self.last_output_folder: Path = CONFIG.output_dir
        self._busy = False
        self._translator = None
        self._translator_keys: list[str] | None = None

        self.ui_queue: queue.Queue = queue.Queue()

        self._build_ui()
        self._load_saved_keys()
        self._poll_queue()

    # ---------- Interface ----------

    def _build_ui(self):
        ctk.CTkLabel(
            self,
            text="MANGADEX + GEMINI TRANSLATOR",
            font=("Consolas", 20, "bold"),
            text_color="#ffffff",
        ).pack(pady=(18, 10))

        url_frame = ctk.CTkFrame(
            self, fg_color="#1a1a1a", border_color="#ffffff", border_width=1
        )
        url_frame.pack(fill="x", padx=20, pady=8)

        ctk.CTkLabel(
            url_frame,
            text="URL ou ID do Capítulo (MangaDex):",
            font=("Consolas", 13),
            text_color="#ffffff",
        ).pack(anchor="w", padx=12, pady=(8, 2))

        self.url_entry = ctk.CTkEntry(
            url_frame,
            fg_color="#0d0d0d",
            text_color="#ffffff",
            border_color="#555555",
        )
        self.url_entry.pack(fill="x", padx=12, pady=(0, 6))
        self.url_entry.insert(
            0, "https://mangadex.org/chapter/0533897f-9dea-4129-bac0-b2bbf6c96f84/31"
        )

        self.data_saver_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            url_frame,
            text="Data saver (imagens menores, download mais leve)",
            variable=self.data_saver_var,
            font=("Consolas", 12),
            text_color="#ffffff",
            fg_color="#ffffff",
            hover_color="#cccccc",
            checkmark_color="#000000",
        ).pack(anchor="w", padx=12, pady=(0, 10))

        keys_frame = ctk.CTkFrame(
            self, fg_color="#1a1a1a", border_color="#ffffff", border_width=1
        )
        keys_frame.pack(fill="x", padx=20, pady=8)

        ctk.CTkLabel(
            keys_frame,
            text="Chaves da API Gemini (1 por linha para rotação automática):",
            font=("Consolas", 13),
            text_color="#ffffff",
        ).pack(anchor="w", padx=12, pady=(8, 2))

        self.keys_textbox = ctk.CTkTextbox(
            keys_frame,
            height=90,
            fg_color="#0d0d0d",
            text_color="#ffffff",
            border_color="#555555",
            border_width=1,
        )
        self.keys_textbox.pack(fill="x", padx=12, pady=(0, 10))

        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", padx=20, pady=10)

        self.btn_dl_only = ctk.CTkButton(
            btn_frame,
            text="Apenas Baixar",
            fg_color="#ffffff",
            text_color="#000000",
            hover_color="#cccccc",
            font=("Consolas", 13, "bold"),
            command=lambda: self.start_task(translate=False),
        )
        self.btn_dl_only.pack(side="left", expand=True, fill="x", padx=(0, 6))

        self.btn_dl_trans = ctk.CTkButton(
            btn_frame,
            text="Baixar + Traduzir (LaMa + Gemini)",
            fg_color="#ffffff",
            text_color="#000000",
            hover_color="#cccccc",
            font=("Consolas", 13, "bold"),
            command=lambda: self.start_task(translate=True),
        )
        self.btn_dl_trans.pack(side="left", expand=True, fill="x", padx=(6, 6))

        self.btn_open_dir = ctk.CTkButton(
            btn_frame,
            text="Abrir Pasta",
            fg_color="#262626",
            text_color="#ffffff",
            border_color="#ffffff",
            border_width=1,
            hover_color="#404040",
            font=("Consolas", 13),
            command=self.open_output_folder,
        )
        self.btn_open_dir.pack(side="left", padx=(6, 0))

        self._action_buttons = [self.btn_dl_only, self.btn_dl_trans]

        self.progress = ctk.CTkProgressBar(
            self, fg_color="#262626", progress_color="#ffffff"
        )
        self.progress.pack(fill="x", padx=20, pady=(10, 6))
        self.progress.set(0)

        self.log_box = ctk.CTkTextbox(
            self,
            height=140,
            fg_color="#080808",
            text_color="#e0e0e0",
            border_color="#444444",
            border_width=1,
            font=("Consolas", 12),
        )
        self.log_box.pack(fill="both", expand=True, padx=20, pady=(4, 16))

    # ---------- Thread-safety ----------

    def ui(self, fn, *args):
        """Pode ser chamado de qualquer thread."""
        self.ui_queue.put((fn, args))

    def _poll_queue(self):
        while True:
            try:
                fn, args = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn(*args)
            except Exception:
                traceback.print_exc()
        self.after(100, self._poll_queue)

    def log(self, message: str):
        self.log_box.insert("end", f"> {message}\n")
        self.log_box.see("end")

    def _set_busy(self, busy: bool):
        state = "disabled" if busy else "normal"
        for btn in self._action_buttons:
            btn.configure(state=state)

    def _set_progress(self, done: int, total: int):
        self.progress.set(min(done / total, 1.0))

    # ---------- Chaves ----------

    def _load_saved_keys(self):
        raw = os.environ.get("GEMINI_API_KEYS", "")
        if not raw and CONFIG.keys_file.exists():
            raw = CONFIG.keys_file.read_text(encoding="utf-8")
        if raw:
            keys = [k for k in re.split(r"[\s,;]+", raw) if k]
            self.keys_textbox.insert("1.0", "\n".join(keys))

    def _save_keys(self, keys: list[str]):
        CONFIG.keys_file.write_text("\n".join(keys), encoding="utf-8")

    # ---------- Ações ----------

    def open_output_folder(self):
        open_folder(self.last_output_folder)

    def start_task(self, translate: bool):
        if self._busy:
            return

        url = self.url_entry.get().strip()
        keys = [k.strip() for k in self.keys_textbox.get("1.0", "end").splitlines() if k.strip()]

        if not url:
            self.log("ERRO: Informe a URL ou o ID do capítulo.")
            return
        if translate and not keys:
            self.log("ERRO: Insira pelo menos 1 chave da API Gemini para traduzir.")
            return

        if keys:
            self._save_keys(keys)

        self._busy = True
        self._set_busy(True)
        self.progress.set(0)

        threading.Thread(
            target=self._worker,
            args=(url, keys, translate, self.data_saver_var.get()),
            daemon=True,
        ).start()

    def _get_translator(self, keys: list[str]):
        # Só a thread de trabalho chama isto. O import pesado fica aqui.
        from translator import MangaTranslator
        if self._translator is None or self._translator_keys != keys:
            self.ui(self.log, "Carregando LaMa e tradutor Gemini...")
            self._translator = MangaTranslator(api_keys=keys)
            self._translator_keys = keys
        return self._translator

    def _translate_one(self, translator, path: Path, out_file: Path,
                       idx: int, total: int) -> tuple[int, bool]:
        """Roda em um dos workers. Devolve (índice, sucesso)."""
        try:
            n = translator.translate_page(path, out_file)
            self.ui(self.log, f"Página {idx}/{total}: {n} balão(ões) traduzido(s).")
            return idx, True
        except Exception as e:
            self.ui(self.log, f"Página {idx} falhou, salvando original: {e}")
            out_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, out_file)
            return idx, False

    def _worker(self, url: str, keys: list[str], translate: bool, data_saver: bool):
        ui = self.ui
        try:
            ui(self.log, "Conectando à API do MangaDex...")
            chapter_id = self.downloader.extract_chapter_id(url)
            info = self.downloader.get_chapter_info(chapter_id)
            chap_dir = self.downloader.chapter_dir(info)
            self.last_output_folder = chap_dir
            trans_dir = chap_dir / CONFIG.translated_subdir

            numero = info.number or "sem número"
            ui(self.log, f"{info.manga_title} — capítulo {numero}")
            ui(self.log, f"Pasta: {chap_dir}")

            # 1) Baixa tudo primeiro.
            pages = list(self.downloader.iter_pages(
                chapter_id, data_saver, chap_dir / "originais"
            ))
            total = len(pages)
            if total == 0:
                ui(self.log, "Nenhuma página encontrada.")
                return
            ui(self.log, f"Download concluído ({total} páginas).")

            if not translate:
                ui(self._set_progress, total, total)
                return

            # 2) Traduz com até TRANSLATE_WORKERS páginas em paralelo.
            translator = self._get_translator(keys)
            trans_dir.mkdir(parents=True, exist_ok=True)
            failed: list[int] = []
            done = 0

            with ThreadPoolExecutor(max_workers=TRANSLATE_WORKERS) as pool:
                futures = [
                    pool.submit(self._translate_one, translator, path,
                                trans_dir / path.name, idx, total)
                    for idx, _, path in pages
                ]
                for fut in as_completed(futures):
                    idx, ok = fut.result()
                    if not ok:
                        failed.append(idx)
                    done += 1
                    ui(self._set_progress, done, total)

            ok_count = total - len(failed)
            ui(self.log, f"Tradução finalizada: {ok_count}/{total} páginas ok. Pasta: {trans_dir}")
            if failed:
                ui(self.log, "Páginas com erro (cópia original): "
                             + ", ".join(map(str, sorted(failed))))
            ui(self.progress.set, 1.0)

        except MangaDexError as e:
            ui(self.log, f"ERRO: {e}")
        except Exception as e:
            traceback.print_exc()
            ui(self.log, f"ERRO inesperado: {e}")
        finally:
            ui(self._finish_task)

    def _finish_task(self):
        self._busy = False
        self._set_busy(False)


if __name__ == "__main__":
    app = MangaApp()
    app.mainloop()