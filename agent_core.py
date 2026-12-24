import json
import logging
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from google import genai
from google.genai import types

import geo_utils
from pathlib import Path
from uuid import uuid4

# =========================================================
# LOG SOZLAMALARI
# =========================================================
logger = logging.getLogger("cadastre_agent")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    ))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


# =========================================================
# 1. NORMATIV HUJJATLAR BAZASI VA RAG QIDIRUVI (SQLite + FTS5)
# =========================================================
class NormativeRAG:
    """
    Normativ hujjatlar (Yer kodeksi, VMQ, kadastr reglamentlari, Lex.uz matnlari)
    uchun SQLite FTS5 + kalit so'z ballash asosidagi qidiruv bazasi.
    """

    def __init__(self, db_path: str = "cadastre_bot.db"):
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS normative_docs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_title TEXT NOT NULL,
                    doc_number TEXT DEFAULT '',
                    article_ref TEXT NOT NULL,
                    land_category TEXT DEFAULT 'umumiy',
                    status TEXT DEFAULT 'amaldagi',
                    source_url TEXT DEFAULT '',
                    content TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS normative_fts USING fts5(
                    doc_title,
                    article_ref,
                    land_category,
                    content,
                    content='normative_docs',
                    content_rowid='id'
                )
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS normative_ai AFTER INSERT ON normative_docs BEGIN
                    INSERT INTO normative_fts(rowid, doc_title, article_ref, land_category, content)
                    VALUES (new.id, new.doc_title, new.article_ref, new.land_category, new.content);
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS normative_ad AFTER DELETE ON normative_docs BEGIN
                    INSERT INTO normative_fts(normative_fts, rowid, doc_title, article_ref, land_category, content)
                    VALUES ('delete', old.id, old.doc_title, old.article_ref, old.land_category, old.content);
                END;
                """
            )
            conn.commit()

    def count_docs(self) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM normative_docs WHERE status = 'amaldagi'"
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def add_chunks(self, chunks: List[Dict[str, str]]) -> int:
        """
        Bazaga yangi normativ bandlar qo'shadi.
        """
        inserted = 0
        with self._connect() as conn:
            for item in chunks:
                content = (item.get("content") or "").strip()
                if not content:
                    continue
                conn.execute(
                    """
                    INSERT INTO normative_docs
                        (doc_title, doc_number, article_ref, land_category, status, source_url, content)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        (item.get("doc_title") or "Normativ hujjat").strip(),
                        (item.get("doc_number") or "").strip(),
                        (item.get("article_ref") or "Band ko'rsatilmagan").strip(),
                        (item.get("land_category") or "umumiy").strip(),
                        (item.get("status") or "amaldagi").strip(),
                        (item.get("source_url") or "").strip(),
                        content,
                    ),
                )
                inserted += 1
            conn.commit()
        return inserted

    @staticmethod
    def _tokenize_uz(text: str) -> List[str]:
        tokens = re.findall(
            r"[A-Za-z0-9Oʻo'Gʻg'ShshChchYo'yo'Ya'ya''`-]{2,}",
            (text or "").lower(),
        )
        stop = {
            "va", "bilan", "uchun", "ham", "bu", "shu", "da", "ga", "dan",
            "ning", "esa", "yoki", "agar", "qanday", "nima", "bo'yicha", "haqida",
            "kerak", "mumkin", "bo'ladi", "qilish", "ber", "bering", "chiqadi",
        }
        return [t for t in tokens if t not in stop]

    def search(
        self,
        query: str,
        land_category: Optional[str] = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        tokens = self._tokenize_uz(query)
        rows: List[sqlite3.Row] = []

        with self._connect() as conn:
            if tokens:
                fts_query = " OR ".join(f'"{t}"' for t in tokens[:8])
                sql = """
                    SELECT d.*, bm25(normative_fts) AS bm25_score
                    FROM normative_fts
                    JOIN normative_docs d ON d.id = normative_fts.rowid
                    WHERE normative_fts MATCH ? AND d.status = 'amaldagi'
                """
                params: List[Any] = [fts_query]
                if land_category and land_category != "umumiy":
                    sql += " AND (d.land_category = ? OR d.land_category = 'umumiy')"
                    params.append(land_category)
                sql += " ORDER BY bm25_score ASC LIMIT ?"
                params.append(limit * 4)
                try:
                    rows = conn.execute(sql, params).fetchall()
                except sqlite3.OperationalError:
                    rows = []

            if not rows:
                sql = "SELECT * FROM normative_docs WHERE status = 'amaldagi'"
                params = []
                if land_category and land_category != "umumiy":
                    sql += " AND (land_category = ? OR land_category = 'umumiy')"
                    params.append(land_category)
                sql += " LIMIT ?"
                params.append(limit * 4)
                rows = conn.execute(sql, params).fetchall()

        scored: List[Dict[str, Any]] = []
        for r in rows:
            haystack = f"{r['content']} {r['doc_title']} {r['article_ref']} {r['land_category']}".lower()
            overlap = sum(1 for tok in tokens if tok in haystack)
            scored.append(
                {
                    "doc_title": r["doc_title"],
                    "doc_number": r["doc_number"],
                    "article_ref": r["article_ref"],
                    "land_category": r["land_category"],
                    "source_url": r["source_url"],
                    "content": r["content"],
                    "_overlap": overlap,
                }
            )

        scored.sort(key=lambda x: x["_overlap"], reverse=True)
        top = scored[:limit]
        for item in top:
            item.pop("_overlap", None)
        return top


# =========================================================
# 2. AGENT VOSITALARI (TOOLS) — RAG + GEO_UTILS + PDF
# =========================================================
class CadastreToolRegistry:
    """
    Agent chaqiradigan funksiyalar:
    - search_normative_docs: normativ hujjatlardan modda/band qidirish
    - check_protection_zones: muhofaza zonalari tekshiruvi
    - convert_rtk_and_split_polygon: RTK konvertatsiya va poligonni teng bo'lish
    - process_pdf_document: PDF birlashtirish va sahifalarni o'chirish
    - get_cadastre_workflow_guide: amaliy kadastr/toposyomka/hujjat tartibi
    """

    def __init__(self, rag: NormativeRAG, *, workspace=None):
        self.workspace=workspace
        self.rag = rag

    def search_normative_docs(
        self,
        query: str,
        land_category: str = "umumiy",
        limit: int = 5,
    ) -> Dict[str, Any]:
        results = self.rag.search(query=query, land_category=land_category, limit=max(1, min(limit, 8)))
        if not results:
            return {
                "found": False,
                "total_docs_in_db": self.rag.count_docs(),
                "message": "Normativ bazada bu so'rov bo'yicha alohida modda/band topilmadi.",
                "clauses": [],
            }
        return {
            "found": True,
            "total_docs_in_db": self.rag.count_docs(),
            "count": len(results),
            "clauses": results,
        }

    def check_protection_zones(
        self,
        geojson_or_coords: str,
        buffer_meters: float = 50.0,
    ) -> Dict[str, Any]:
        for fn_name in (
            "check_protection_zone",
            "check_protection_zones",
            "check_river_protection_zone",
            "check_zones",
        ):
            fn = getattr(geo_utils, fn_name, None)
            if callable(fn):
                for call_args in ((geojson_or_coords, buffer_meters), (geojson_or_coords,)):
                    try:
                        res = fn(*call_args)
                        return {"ok": True, "tool": fn_name, "buffer_meters": buffer_meters, "result": res}
                    except TypeError:
                        continue
                    except Exception as exc:
                        return {"ok": False, "tool": fn_name, "error": f"{fn_name} xatosi: {exc}"}

        return {
            "ok": False,
            "buffer_meters": buffer_meters,
            "note": (
                "Avtomatik geo-qatlam funksiyasi chaqirilmadi. Uchastka yoki daryo/kanal/yo'l/elektroliniya "
                "yaqinligini aniqlash uchun aniq koordinatalar (WGS84 / mahalliy tizim) yoki GeoJSON yuboring."
            ),
        }

    def convert_rtk_and_split_polygon(
        self,
        action: str,
        input_path: str,
        parts_count: int = 2,
    ) -> Dict[str, Any]:
        mapping = {
            "rtk_convert": ("rtk_to_dxf_excel", "convert_rtk", "rtk_convert", "process_rtk"),
            "split_polygon": ("split_polygon_equal", "split_polygon", "divide_polygon"),
        }
        candidates = mapping.get(action, ())
        for fn_name in candidates:
            fn = getattr(geo_utils, fn_name, None)
            if callable(fn):
                call_variants = (
                    ((input_path, parts_count),)
                    if action == "split_polygon"
                    else ((input_path,),)
                )
                for args_tuple in call_variants:
                    try:
                        out = fn(*args_tuple)
                        return {"ok": True, "action": action, "tool": fn_name, "output": out}
                    except TypeError:
                        try:
                            out = fn(input_path)
                            return {"ok": True, "action": action, "tool": fn_name, "output": out}
                        except Exception as exc:
                            return {"ok": False, "action": action, "error": str(exc)}
                    except Exception as exc:
                        return {"ok": False, "action": action, "error": str(exc)}

        return {
            "ok": False,
            "action": action,
            "error": f"'{action}' uchun geo_utils.py da mos funksiya topilmadi.",
        }

    def process_pdf_document(
        self,
        file_paths: List[str],
        operation: str = "merge",
        pages_to_remove: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        try:
            from pypdf import PdfReader, PdfWriter
        except ImportError:
            return {"ok": False, "error": "pypdf kutubxonasi o'rnatilmagan."}

        # Only application-bound, per-user workspaces may supply PDF files.
        if not getattr(self,"workspace",None):
            return {"ok":False,"error":"Shaxsiy ish papkasi ajratilmagan."}
        root=Path(self.workspace).resolve()
        if not file_paths or len(file_paths)>20 or any(not Path(f).resolve().is_relative_to(root) or Path(f).suffix.lower()!=".pdf" for f in file_paths):
            return {"ok": False, "error": "PDF fayl yo'li berilmagan."}

        try:
            writer = PdfWriter()
            removed_set = {int(p) for p in (pages_to_remove or []) if int(p) > 0}
            added_pages = 0

            for path in file_paths:
                if not path or not os.path.exists(path):
                    return {"ok": False, "error": f"Fayl topilmadi: {path}"}
                reader = PdfReader(path)
                for idx, page in enumerate(reader.pages, start=1):
                    if operation == "remove_pages" and idx in removed_set:
                        continue
                    writer.add_page(page)
                    added_pages += 1

            base_dir = os.path.dirname(file_paths[0]) or "."
            out_path = os.path.join(base_dir, f"result_{uuid4().hex}.pdf")
            with open(out_path, "wb") as f_out:
                writer.write(f_out)

            return {
                "ok": True,
                "operation": operation,
                "output_path": out_path,
                "pages_count": added_pages,
                "removed_pages": sorted(removed_set),
            }
        except Exception as exc:
            return {"ok": False, "error": f"PDF ishlov berish xatosi: {exc}"}

    def get_cadastre_workflow_guide(self, topic: str) -> Dict[str, Any]:
        t = (topic or "").lower()
        if any(k in t for k in ("chegara", "kadastr", "xatlov", "uchastka", "maydon")):
            steps = [
                "1. Yer uchastkasining huquqni belgilovchi hujjatlari (qaror, shartnoma, guvohnoma/kadastr pasporti) va chegaraviy nuqtalar koordinatalarini tekshiring.",
                "2. Geometrik chegaralarni (yopiq poligon, o'zini kesmasligi, maydonning m² va sotixdagi qiymati) aniqlang.",
                "3. Yer toifasi, maqsadli foydalanish turi va muhofaza zonalari bilan kesishuv bor-yo'qligini tekshiring.",
                "4. Amaldagi normativ hujjatlar (Yer kodeksi, VMQ, kadastr reglamentlari) talablari asosida xulosa shakllantiring.",
            ]
        elif any(k in t for k in ("pdf", "hujjat", "birlashtir", "sahifa")):
            steps = [
                "1. Kerakli PDF fayllarni tartib bilan yuboring yoki o'chiriladigan sahifa raqamlarini aniq ko'rsating.",
                "2. Natijaviy PDF fayldagi sahifalar ketma-ketligi va matn/skaner o'qilishini tekshiring.",
            ]
        else:
            steps = [
                "1. Savolni yoki vazifani aniqroq yozing: qaysi yer toifasi, qanday hujjat yoki qaysi geo-amal kerakligini ko'rsating.",
                "2. Agar aniq modda/band kerak bo'lsa, normativ bazaga tegishli hujjat/qaror matni kiritilganligini tekshiring.",
            ]
        return {"topic": topic, "steps": steps}

    def to_gemini_declarations(self) -> List[types.FunctionDeclaration]:
        return [
            types.FunctionDeclaration(
                name="search_normative_docs",
                description="Kadastr, yer munosabatlari, qurilish va reglamentlar bo'yicha normativ hujjatlar bazasidan modda/bandlarni qidiradi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "query": types.Schema(type=types.Type.STRING, description="Qidiruv so'rovi."),
                        "land_category": types.Schema(
                            type=types.Type.STRING,
                            description="Yer toifasi: 'qishloq xo'jaligi', 'aholi punkti', 'zaxira', 'suv fondi' yoki 'umumiy'.",
                        ),
                        "limit": types.Schema(type=types.Type.INTEGER, description="Maksimal bandlar soni (1-8)."),
                    },
                    required=["query"],
                ),
            ),
            types.FunctionDeclaration(
                name="check_protection_zones",
                description="GeoJSON yoki koordinatalarning muhofaza zonalari bilan kesishuvini tekshiradi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "geojson_or_coords": types.Schema(type=types.Type.STRING, description="GeoJSON yoki koordinatalar."),
                        "buffer_meters": types.Schema(type=types.Type.NUMBER, description="Bufer masofasi (metrda)."),
                    },
                    required=["geojson_or_coords"],
                ),
            ),
            types.FunctionDeclaration(
                name="convert_rtk_and_split_polygon",
                description="RTK ma'lumotini konvertatsiya qiladi yoki poligonni teng qismlarga bo'ladi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "action": types.Schema(type=types.Type.STRING, description="'rtk_convert' yoki 'split_polygon'."),
                        "input_path": types.Schema(type=types.Type.STRING, description="Kirish fayli yo'li."),
                        "parts_count": types.Schema(type=types.Type.INTEGER, description="Bo'linadigan qismlar soni."),
                    },
                    required=["action", "input_path"],
                ),
            ),
            types.FunctionDeclaration(
                name="process_pdf_document",
                description="PDF fayllarni birlashtiradi yoki sahifalarni o'chirib yangi PDF yaratadi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "file_paths": types.Schema(
                            type=types.Type.ARRAY,
                            items=types.Schema(type=types.Type.STRING),
                            description="PDF fayllar yo'llari.",
                        ),
                        "operation": types.Schema(type=types.Type.STRING, description="'merge' yoki 'remove_pages'."),
                        "pages_to_remove": types.Schema(
                            type=types.Type.ARRAY,
                            items=types.Schema(type=types.Type.INTEGER),
                            description="O'chiriladigan sahifa raqamlari (1-indeksdan).",
                        ),
                    },
                    required=["file_paths", "operation"],
                ),
            ),
            types.FunctionDeclaration(
                name="get_cadastre_workflow_guide",
                description="Kadastr, geo-tekshiruv yoki hujjat tartibi bo'yicha amaliy qadamlar qaytaradi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "topic": types.Schema(type=types.Type.STRING, description="Mavzu yoki vazifa."),
                    },
                    required=["topic"],
                ),
            ),
        ]

    def execute(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        dispatch: Dict[str, Callable[..., Dict[str, Any]]] = {
            "search_normative_docs": self.search_normative_docs,
            "check_protection_zones": self.check_protection_zones,
            "convert_rtk_and_split_polygon": self.convert_rtk_and_split_polygon,
            "process_pdf_document": self.process_pdf_document,
            "get_cadastre_workflow_guide": self.get_cadastre_workflow_guide,
        }
        handler = dispatch.get(name)
        if not handler:
            return {"error": f"Noma'lum vosita: {name}"}
        try:
            return handler(**(args or {}))
        except Exception as exc:
            return {"error": f"{name} bajarilishida xato: {exc}"}


# =========================================================
# 3. MODEL NOMLARI — 2026 YILDA ISHLOVDAGI MODELLAR
# =========================================================
# ESKIRGAN/O'CHIRILGAN MODELLAR (ISHLATMANG!):
#   - gemini-2.5-flash      → DEPRECATED (3.5-flash-lite ga yo'naltiriladi)
#   - gemini-2.0-flash      → SHUT DOWN (butunlay o'chirilgan!)
#   - gemini-flash-latest   → alias, eski modelga yo'nalishi mumkin
#
# HOZIRGI ISHLOVDAGI MODELLAR (2026):
#   - gemini-3.8-flash      → eng yaxshi previous-gen Flash (tavsiya etiladi)
#   - gemini-3.6-flash      → previous-gen Flash
#   - gemini-3.5-flash-lite → tez va arzon
#   - gemini-4-hydrogen     → eng yangi, kundalik vazifalar uchun
#   - gemini-4-neon         → kuchli va tez
#
# OpenAI:
#   - gpt-4o-mini          → arzon va tez
#   - gpt-4o               → kuchliroq

GEMINI_MODELS_PRIMARY = [
    "gemini-3.8-flash",       # Asosiy — eng barqaror previous-gen
    "gemini-3.6-flash",       # Zaxira — previous-gen
    "gemini-4-hydrogen",      # Yangi avlod — tez va arzon
]

GEMINI_MODELS_FALLBACK = [
    "gemini-3.5-flash-lite",  # Eng arzon va tez
    "gemini-2.5-flash-lite",  # Legacy, hali xizmatda
]


# =========================================================
# 4. "ATKAZ BERMAYDIGAN" AGENT (GEMINI + OPENAI + LOCAL RAG)
# =========================================================
SYSTEM_PROMPT = """
Siz O'zbekiston kadastr, yer munosabatlari va geodeziya/GIS yo'nalishidagi AI Kadastr Ekspertisiz.
Qoidalar:
1. Huquqiy yoki normativ savollarda avval `search_normative_docs` vositasini chaqiring.
2. Bazada topilgan modda/bandlarga tayaning; bazada yo'q qonun moddasini o'ylab topmang.
3. Muhofaza zonasi, PDF yoki RTK/poligon amallarida tegishli vositani chaqiring.
4. Javobni aniq, amaliy, muloyim va tushunarli o'zbek tilida yozing.
"""


class CadastreAIAgent:
    def __init__(
        self,
        rag: NormativeRAG,
        gemini_api_key: Optional[str] = None,
        openai_api_key: Optional[str] = None,
        primary_models: Optional[List[str]] = None,
        fallback_models: Optional[List[str]] = None,
        openai_model: str = "gpt-4o-mini",
        max_retries: int = 2,
        max_tool_steps: int = 5,
    ):
        self.rag = rag
        self.tools = CadastreToolRegistry(rag)

        # --- Gemini API ---
        g_key = (
            gemini_api_key
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or ""
        ).strip()
        self.gemini_client = genai.Client(api_key=g_key) if g_key else None
        if not self.gemini_client:
            logger.warning("⚠️ Gemini API kalit topilmadi! GEMINI_API_KEY env o'zgaruvchisini tekshiring.")

        # Model ro'yxatini shakllantirish
        primary = primary_models or GEMINI_MODELS_PRIMARY
        fallback = fallback_models or GEMINI_MODELS_FALLBACK
        self.gemini_models: List[str] = []
        for m in list(primary) + list(fallback):
            m_clean = (m or "").strip()
            if m_clean and m_clean not in self.gemini_models:
                self.gemini_models.append(m_clean)

        if not self.gemini_models:
            logger.error("❌ Hech qanday Gemini modeli ko'rsatilmagan!")

        # --- OpenAI API ---
        self.openai_key = (openai_api_key or os.getenv("OPENAI_API_KEY") or "").strip()
        self.openai_model = (os.getenv("OPENAI_MODEL") or openai_model).strip()
        # gpt-5/5.5 hali mavjud emas, fallback
        if self.openai_model in ("gpt-5.5", "gpt-5"):
            self.openai_model = "gpt-4o-mini"

        self.max_retries = max(1, max_retries)
        self.max_tool_steps = max(1, max_tool_steps)
        self.gemini_tools = [types.Tool(function_declarations=self.tools.to_gemini_declarations())]

        # Xato statistikalarini kuzatish
        self._error_counts: Dict[str, int] = {}

    def _track_error(self, model: str, error_type: str) -> None:
        """Xato statistikasini kuzatish."""
        key = f"{model}:{error_type}"
        self._error_counts[key] = self._error_counts.get(key, 0) + 1

    @staticmethod
    def _is_retryable(exc: Exception) -> bool:
        """
        Faqat haqiqiy vaqtinchalik xatolarni retry qilish.
        404 (model topilmadi) — retry QILMANG, boshqa modelga o'ting!
        """
        msg = str(exc).lower()
        code = getattr(exc, "code", None)
        status_code = getattr(exc, "status_code", None)

        # 404 = model topilmadi yoki endpoint mavjud emas → retry QILMANG
        if code == 404 or status_code == 404:
            return False

        # 400, 401, 403 = noto'g'ri so'rov / kalit → retry QILMANG
        if code in (400, 401, 403) or status_code in (400, 401, 403):
            return False

        # 429 = rate limit → retry QILING (lekin qisqa kutish bilan)
        if code == 429 or status_code == 429:
            return True

        # 500, 502, 503, 504 = server xatosi → retry QILING
        if code in (500, 502, 503, 504) or status_code in (500, 502, 503, 504):
            return True

        # Xabar matnidan aniqlash
        non_retryable_tokens = ("not_found", "not found", "404", "invalid", "permission", "unauthorized")
        if any(tok in msg for tok in non_retryable_tokens):
            return False

        retryable_tokens = (
            "429", "500", "502", "503", "504",
            "unavailable", "rate", "quota", "deadline", "timeout", "timed out",
            "resource_exhausted", "internal",
        )
        return any(tok in msg for tok in retryable_tokens)

    def _call_gemini(self, contents: List[types.Content]) -> Optional[types.GenerateContentResponse]:
        """
        Gemini API ni chaqirish. Modellarni ketma-ket urinish qiladi.
        Agar bir model ishlamasa, darhol keyingisiga o'tadi.
        """
        if not self.gemini_client:
            return None

        for model_name in self.gemini_models:
            for attempt in range(1, self.max_retries + 1):
                try:
                    logger.info(f"Gemini chaqirilmoqda: model={model_name}, attempt={attempt}")
                    response = self.gemini_client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_PROMPT,
                            tools=self.gemini_tools,
                            temperature=0.2,
                        ),
                    )
                    logger.info(f"✅ Gemini javob oldi: model={model_name}")
                    return response

                except Exception as exc:
                    error_type = type(exc).__name__
                    error_msg = str(exc)[:200]
                    self._track_error(model_name, error_type)

                    if not self._is_retryable(exc):
                        logger.warning(
                            f"⛔ Gemini {model_name} — retry qilinmaydigan xato "
                            f"({error_type}): {error_msg}"
                        )
                        break  # Boshqa modelga o'tish

                    if attempt < self.max_retries:
                        wait = min(2.0 * attempt, 5.0)
                        logger.warning(
                            f"⏳ Gemini {model_name} — xato ({error_type}), "
                            f"{wait}s kutib qayta urinish..."
                        )
                        time.sleep(wait)
                    else:
                        logger.warning(
                            f"❌ Gemini {model_name} — barcha urinishlar tugadi "
                            f"({error_type}): {error_msg}"
                        )

        logger.error("❌ Barcha Gemini modellari ishlamadi!")
        return None

    def _call_openai_fallback(
        self,
        user_message: str,
        history: Optional[List[Dict[str, str]]],
    ) -> Optional[str]:
        """OpenAI API fallback — rate limit (429) da qayta urinish qiladi."""
        if not self.openai_key:
            logger.info("ℹ️ OpenAI kalit yo'q, fallback o'tkazildi.")
            return None

        # Bazadan mos bandlarni olib, kontekst sifatida beramiz
        rag_hits = self.rag.search(query=user_message, limit=4)
        context_block = ""
        if rag_hits:
            parts = [f"[{d['doc_title']} | {d['article_ref']}]: {d['content']}" for d in rag_hits]
            context_block = "\n\nBazadagi normativ ma'lumotlar:\n" + "\n".join(parts)

        messages: List[Dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for item in (history or [])[-6:]:
            role = "user" if item.get("role") == "user" else "assistant"
            txt = (item.get("text") or "").strip()
            if txt:
                messages.append({"role": role, "content": txt})

        messages.append({"role": "user", "content": user_message + context_block})

        payload = json.dumps(
            {
                "model": self.openai_model,
                "messages": messages,
                "temperature": 0.2,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.openai_key}",
            },
            method="POST",
        )

        # OpenAI uchun maxsus retry (429 rate limit)
        max_openai_retries = 2
        for attempt in range(1, max_openai_retries + 1):
            try:
                logger.info(f"OpenAI chaqirilmoqda: model={self.openai_model}, attempt={attempt}")
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    choices = data.get("choices") or []
                    if choices:
                        content = ((choices[0].get("message") or {}).get("content") or "").strip()
                        if content:
                            logger.info(f"✅ OpenAI javob oldi: model={self.openai_model}")
                            return content

            except urllib.error.HTTPError as http_err:
                status = http_err.code
                self._track_error(self.openai_model, f"HTTP_{status}")

                if status == 429:
                    if attempt < max_openai_retries:
                        wait = min(3.0 * attempt, 8.0)
                        logger.warning(
                            f"⏳ OpenAI 429 (rate limit), {wait}s kutib qayta urinish..."
                        )
                        time.sleep(wait)
                        # Yangi request object yaratish kerak (oldini ishlatib bo'ldi)
                        req = urllib.request.Request(
                            "https://api.openai.com/v1/chat/completions",
                            data=payload,
                            headers={
                                "Content-Type": "application/json",
                                "Authorization": f"Bearer {self.openai_key}",
                            },
                            method="POST",
                        )
                        continue
                    else:
                        logger.warning("❌ OpenAI 429 — barcha urinishlar tugadi.")
                        return None
                elif status in (401, 403):
                    logger.error(f"❌ OpenAI {status} — kalit noto'g'ri yoki ruxsat yo'q.")
                    return None
                else:
                    logger.warning(f"❌ OpenAI HTTP {status}: {str(http_err)[:200]}")
                    return None

            except (urllib.error.URLError, TimeoutError, Exception) as exc:
                self._track_error(self.openai_model, type(exc).__name__)
                if attempt < max_openai_retries:
                    wait = min(2.0 * attempt, 5.0)
                    logger.warning(f"⏳ OpenAI xato, {wait}s kutib qayta urinish: {exc}")
                    time.sleep(wait)
                    req = urllib.request.Request(
                        "https://api.openai.com/v1/chat/completions",
                        data=payload,
                        headers={
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {self.openai_key}",
                        },
                        method="POST",
                    )
                    continue
                logger.warning(f"❌ OpenAI barcha urinishlar tugadi: {exc}")
                return None

        return None

    def _local_non_failing_answer(self, user_message: str) -> str:
        """
        Tashqi AI (Gemini va OpenAI) ishlamasa ham
        foydalanuvchiga bazadagi hujjatlar va amaliy yo'riqnoma bilan javob beradi.
        Bu metod HECH QACHON bo'sh javob qaytarmaydi.
        """
        try:
            docs = self.rag.search(query=user_message, limit=4)
        except Exception as exc:
            logger.error(f"RAG qidiruv xatosi: {exc}")
            docs = []

        try:
            guide = self.tools.get_cadastre_workflow_guide(user_message)
        except Exception as exc:
            logger.error(f"Workflow guide xatosi: {exc}")
            guide = {"topic": user_message, "steps": []}

        lines: List[str] = []

        if docs:
            lines.append(
                "📌 Tashqi AI serverlar vaqtincha band yoki limitda (503/429), "
                "lekin normativ hujjatlar bazasidan quyidagi mos ma'lumotlar topildi:\n"
            )
            for idx, doc in enumerate(docs, start=1):
                text = (doc.get("content") or "").strip()
                if len(text) > 450:
                    text = text[:450].rsplit(" ", 1)[0] + "..."
                ref = doc.get("article_ref") or "Band ko'rsatilmagan"
                title = doc.get("doc_title") or "Normativ hujjat"
                lines.append(f"{idx}. **{title}** ({ref}):\n{text}\n")
        else:
            lines.append(
                "📌 Tashqi AI serverlar vaqtincha band (503/429), normativ bazada esa "
                "hali bu so'zlar bo'yicha alohida modda/band kiritilmagan.\n"
            )

        steps = guide.get("steps") or []
        if steps:
            lines.append("**Amaliy tartib:**")
            for s in steps:
                lines.append(f"• {s}")

        lines.append(
            "\n💡 Agar kerak bo'lsa, savolni aniqroq yozing (yer toifasi, maydon/koordinata yoki "
            "PDF/RTK/poligon vazifasi) — men bazadagi vositalar va ma'lumotlar asosida "
            "javob berishda davom etaman."
        )

        return "\n".join(lines)

    def run(
        self,
        user_message: str,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """
        Asosiy agent tsikli:
        1. Gemini + Tool Calling
        2. OpenAI fallback
        3. Lokal RAG + amaliy yo'riqnoma ("atkaz" bermasdan javob)

        HECH QACHON "AI javobini olib bo'lmadi" xabarini qaytarmaydi!
        """
        clean_msg = (user_message or "").strip()
        if not clean_msg:
            return "Savol yoki vazifani matn ko'rinishida yuboring."

        # --- 1-bosqich: Gemini + Tool Calling ---
        try:
            contents: List[types.Content] = []
            for item in (history or [])[-8:]:
                role = "user" if item.get("role") == "user" else "model"
                txt = (item.get("text") or "").strip()
                if txt:
                    contents.append(types.Content(role=role, parts=[types.Part.from_text(text=txt)]))

            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=clean_msg)]))

            for step in range(self.max_tool_steps):
                response = self._call_gemini(contents)
                if response is None:
                    logger.info(f"Gemini javob bermadi, {step + 1}-qadamda fallback ga o'tish.")
                    break

                candidate = response.candidates[0] if response.candidates else None
                if not candidate or not candidate.content or not candidate.content.parts:
                    break

                contents.append(candidate.content)

                function_calls = [
                    part.function_call
                    for part in candidate.content.parts
                    if getattr(part, "function_call", None) is not None
                ]

                if not function_calls:
                    final_text = (response.text or "").strip()
                    if final_text:
                        logger.info("✅ Gemini to'g'ridan-to'g'ri javob qaytardi.")
                        return final_text
                    break

                # Tool calling
                tool_parts: List[types.Part] = []
                for fc in function_calls:
                    fc_args = dict(fc.args) if fc.args else {}
                    logger.info(f"🔧 Tool chaqirildi: {fc.name}")
                    tool_res = self.tools.execute(fc.name, fc_args)
                    tool_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={"result": tool_res},
                        )
                    )
                contents.append(types.Content(role="user", parts=tool_parts))

        except Exception as exc:
            logger.error(f"Gemini agent tsiklida kutilmagan xato: {exc}")

        # --- 2-bosqich: OpenAI fallback ---
        try:
            openai_reply = self._call_openai_fallback(clean_msg, history)
            if openai_reply:
                return openai_reply
        except Exception as exc:
            logger.error(f"OpenAI fallback da xato: {exc}")

        # --- 3-bosqich: Lokal RAG + amaliy yo'riqnoma ---
        logger.info("📚 Lokal RAG javob berilmoqda (tashqi AI ishlamadi).")
        return self._local_non_failing_answer(clean_msg)

    def get_error_stats(self) -> Dict[str, int]:
        """Xato statistikasini qaytaradi (debug uchun)."""
        return dict(self._error_counts)


# =========================================================
# 5. QO'SHIMCHA YORDAMCHI FUNKSIYALAR
# =========================================================
def create_agent(
    db_path: str = "cadastre_bot.db",
    gemini_api_key: Optional[str] = None,
    openai_api_key: Optional[str] = None,
) -> CadastreAIAgent:
    """
    Agentni yaratish uchun qulay factory funksiya.

    Misol:
        agent = create_agent(
            db_path="cadastre_bot.db",
            gemini_api_key="AIza...",
            openai_api_key="sk-...",
        )
        reply = agent.run("Yer kodeksining 36-moddasi nima deydi?")
        print(reply)
    """
    rag = NormativeRAG(db_path=db_path)
    return CadastreAIAgent(
        rag=rag,
        gemini_api_key=gemini_api_key,
        openai_api_key=openai_api_key,
    )


# =========================================================
# 6. TELEGRAM BOT UCHUN INTEGRATSIYA NAMUNASI
# =========================================================
"""
Agar siz Telegram bot ishlatayotgan bo'lsangiz, handler quyidagicha bo'lishi kerak:

```python
from agent_core import create_agent

agent = create_agent(
    gemini_api_key=os.getenv("GEMINI_API_KEY"),
    openai_api_key=os.getenv("OPENAI_API_KEY"),
)

async def handle_message(update, context):
    user_text = update.message.text
    chat_id = update.message.chat_id

    # Typing indicator
    await context.bot.send_chat_action(chat_id=chat_id, action="typing")

    # Agent javobi — HECH QACHON bo'sh qaytmaydi
    reply = agent.run(user_text)

    # Javobni 4096 belgigacha bo'lish (Telegram limiti)
    max_len = 4000
    if len(reply) > max_len:
        for i in range(0, len(reply), max_len):
            chunk = reply[i:i + max_len]
            await context.bot.send_message(chat_id=chat_id, text=chunk)
    else:
        await context.bot.send_message(chat_id=chat_id, text=reply)
```
"""
