import json
import os
import re
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional

from google import genai
from google.genai import types
from google.genai.errors import APIError

import geo_utils  # Sizning mavjud geo_utils.py faylingiz


# =========================================================
# 1. NORMATIV HUJJATLAR BAZASI VA RAG QIDIRUVI (SQLite + FTS5)
# =========================================================
class NormativeRAG:
    """
    Normativ hujjatlar (Yer kodeksi, VMQ, reglamentlar, Lex.uz matnlari)
    uchun kalit so'z (FTS5) + ballash asosidagi RAG qidiruv dvigateli.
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
            conn.commit()

    def add_chunks(self, chunks: List[Dict[str, str]]) -> int:
        """
        Normativ bandlarni bazaga yuklash:
        [{"doc_title": "...", "article_ref": "36-modda", "land_category": "qishloq xo'jaligi", "content": "..."}]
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
                        item.get("doc_title", "Normativ hujjat"),
                        item.get("doc_number", ""),
                        item.get("article_ref", "Band ko'rsatilmagan"),
                        item.get("land_category", "umumiy"),
                        item.get("status", "amaldagi"),
                        item.get("source_url", ""),
                        content,
                    ),
                )
                inserted += 1
            conn.commit()
        return inserted

    @staticmethod
    def _tokenize_uz(text: str) -> List[str]:
        tokens = re.findall(r"[A-Za-z0-9Oʻo‘Gʻg‘ShshChchYoʻyo‘Yaʻya‘’`-]{2,}", text.lower())
        stop = {
            "va", "bilan", "uchun", "ham", "bu", "shu", "da", "ga", "dan",
            "ning", "esa", "yoki", "agar", "qanday", "nima", "bo'yicha", "haqida"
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
                params.append(limit * 3)
                try:
                    rows = conn.execute(sql, params).fetchall()
                except sqlite3.OperationalError:
                    rows = []

            # FTS natija bermasa yoki kam bo'lsa, LIKE fallback
            if not rows:
                sql = "SELECT * FROM normative_docs WHERE status = 'amaldagi'"
                params = []
                if land_category and land_category != "umumiy":
                    sql += " AND (land_category = ? OR land_category = 'umumiy')"
                    params.append(land_category)
                sql += " LIMIT ?"
                params.append(limit * 3)
                rows = conn.execute(sql, params).fetchall()

        scored: List[Dict[str, Any]] = []
        for r in rows:
            text_low = (r["content"] + " " + r["doc_title"] + " " + r["article_ref"]).lower()
            overlap = sum(1 for tok in tokens if tok in text_low)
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
# 2. AGENT VOSITALARI (TOOLS) — geo_utils.py + RAG + PDF/ZONA
# =========================================================
class CadastreToolRegistry:
    """
    Agent chaqiradigan barcha funksiyalar shu yerda jamlanadi.
    geo_utils.py ichidagi mavjud funksiyalar nomlari turlicha bo'lsa ham
    xavfsiz chaqirish uchun adapterlar ishlatiladi.
    """

    def __init__(self, rag: NormativeRAG):
        self.rag = rag

    def search_normative_docs(
        self,
        query: str,
        land_category: str = "umumiy",
        limit: int = 5,
    ) -> Dict[str, Any]:
        """Yer kodeksi, qarorlar va reglamentlardan tegishli modda/bandlarni topadi."""
        results = self.rag.search(query=query, land_category=land_category, limit=min(limit, 8))
        if not results:
            return {
                "found": False,
                "message": "Bazadan mos normativ band topilmadi. Hujjat matnini yuklash yoki aniqroq kalit so'z yozish kerak.",
                "citations": [],
            }
        return {
            "found": True,
            "count": len(results),
            "clauses": results,
        }

    def check_protection_zones(
        self,
        geojson_or_coords: str,
        buffer_meters: float = 50.0,
    ) -> Dict[str, Any]:
        """
        Uchastka yoki nuqtaning muhofaza zonalari (shu jumladan daryo/suv muhofaza
        zonalari) bilan kesishuvini tekshiradi.
        """
        for fn_name in (
            "check_protection_zone",
            "check_protection_zones",
            "check_river_protection_zone",
            "check_zones",
        ):
            fn = getattr(geo_utils, fn_name, None)
            if callable(fn):
                try:
                    res = fn(geojson_or_coords, buffer_meters)
                    return {"tool": fn_name, "result": res}
                except TypeError:
                    try:
                        res = fn(geojson_or_coords)
                        return {"tool": fn_name, "result": res}
                    except Exception as exc:
                        return {"error": f"{fn_name} xatosi: {exc}"}
                except Exception as exc:
                    return {"error": f"{fn_name} xatosi: {exc}"}

        return {
            "warning": "geo_utils.py ichida muhofaza zonasi funksiyasi topilmadi; qo'lda geo-qatlam tekshiruvi tavsiya etiladi.",
            "buffer_meters": buffer_meters,
        }

    def convert_rtk_and_split_polygon(
        self,
        action: str,
        input_path: str,
        parts_count: int = 2,
    ) -> Dict[str, Any]:
        """
        RTK ma'lumotini DXF/Excel ga o'tkazish yoki poligonni teng qismlarga bo'lish.
        action: 'rtk_convert' | 'split_polygon'
        """
        mapping = {
            "rtk_convert": ("rtk_to_dxf_excel", "convert_rtk", "rtk_convert"),
            "split_polygon": ("split_polygon_equal", "split_polygon", "divide_polygon"),
        }
        candidates = mapping.get(action, ())
        for fn_name in candidates:
            fn = getattr(geo_utils, fn_name, None)
            if callable(fn):
                try:
                    out = fn(input_path, parts_count) if action == "split_polygon" else fn(input_path)
                    return {"ok": True, "action": action, "tool": fn_name, "output": out}
                except TypeError:
                    try:
                        out = fn(input_path)
                        return {"ok": True, "action": action, "tool": fn_name, "output": out}
                    except Exception as exc:
                        return {"ok": False, "error": str(exc)}
                except Exception as exc:
                    return {"ok": False, "error": str(exc)}

        return {"ok": False, "error": f"'{action}' uchun geo_utils.py funksiyasi topilmadi."}

    def process_pdf_document(
        self,
        file_paths: List[str],
        operation: str = "merge",
        pages_to_remove: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """
        Kadastr/normativ PDF fayllarni birlashtirish yoki sahifalarni o'chirish (pypdf).
        """
        try:
            from pypdf import PdfReader, PdfWriter
        except ImportError:
            return {"ok": False, "error": "pypdf kutubxonasi o'rnatilmagan (pip install pypdf)."}

        if not file_paths:
            return {"ok": False, "error": "PDF fayl yo'li berilmagan."}

        try:
            writer = PdfWriter()
            removed_set = set(pages_to_remove or [])
            total_pages_added = 0

            for path in file_paths:
                if not os.path.exists(path):
                    return {"ok": False, "error": f"Fayl topilmadi: {path}"}
                reader = PdfReader(path)
                for idx, page in enumerate(reader.pages, start=1):
                    if idx in removed_set:
                        continue
                    writer.add_page(page)
                    total_pages_added += 1

            out_path = os.path.join(os.path.dirname(file_paths[0]) or ".", f"processed_{int(time.time())}.pdf")
            with open(out_path, "wb") as f_out:
                writer.write(f_out)

            return {
                "ok": True,
                "operation": operation,
                "output_path": out_path,
                "pages_count": total_pages_added,
                "removed_pages": sorted(removed_set),
            }
        except Exception as exc:
            return {"ok": False, "error": f"PDF ishlov berish xatosi: {exc}"}

    def to_gemini_declarations(self) -> List[types.FunctionDeclaration]:
        return [
            types.FunctionDeclaration(
                name="search_normative_docs",
                description=(
                    "Kadastr, yer munosabatlari, qurilish, muhofaza zonalari va reglamentlar "
                    "bo'yicha normativ hujjatlar bazasidan tegishli modda va bandlarni qidiradi."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "query": types.Schema(
                            type=types.Type.STRING,
                            description="Qidiruv so'rovi (kalit so'zlar, yer toifasi, huquqiy masala).",
                        ),
                        "land_category": types.Schema(
                            type=types.Type.STRING,
                            description="Yer toifasi: 'qishloq xo'jaligi', 'aholi punkti', 'zaxira', 'suv fondi' yoki 'umumiy'.",
                        ),
                        "limit": types.Schema(
                            type=types.Type.INTEGER,
                            description="Qaytariladigan maksimal bandlar soni (1-8).",
                        ),
                    },
                    required=["query"],
                ),
            ),
            types.FunctionDeclaration(
                name="check_protection_zones",
                description="Berilgan GeoJSON yoki koordinatalarning muhofaza zonalari bilan kesishuvini tekshiradi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "geojson_or_coords": types.Schema(
                            type=types.Type.STRING,
                            description="GeoJSON matni yoki koordinatalar.",
                        ),
                        "buffer_meters": types.Schema(
                            type=types.Type.NUMBER,
                            description="Qo'shimcha bufer masofasi (metrda).",
                        ),
                    },
                    required=["geojson_or_coords"],
                ),
            ),
            types.FunctionDeclaration(
                name="convert_rtk_and_split_polygon",
                description="RTK ma'lumotini DXF/Excel ga konvertatsiya qiladi yoki poligonni teng qismlarga bo'ladi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "action": types.Schema(
                            type=types.Type.STRING,
                            description="'rtk_convert' yoki 'split_polygon'.",
                        ),
                        "input_path": types.Schema(
                            type=types.Type.STRING,
                            description="Kirish fayli yo'li.",
                        ),
                        "parts_count": types.Schema(
                            type=types.Type.INTEGER,
                            description="Poligon bo'linadigan teng qismlar soni.",
                        ),
                    },
                    required=["action", "input_path"],
                ),
            ),
            types.FunctionDeclaration(
                name="process_pdf_document",
                description="PDF fayllarni birlashtiradi yoki ko'rsatilgan sahifalarni o'chirib yangi PDF yaratadi.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "file_paths": types.Schema(
                            type=types.Type.ARRAY,
                            items=types.Schema(type=types.Type.STRING),
                            description="PDF fayllar yo'llari ro'yxati.",
                        ),
                        "operation": types.Schema(
                            type=types.Type.STRING,
                            description="'merge' yoki 'remove_pages'.",
                        ),
                        "pages_to_remove": types.Schema(
                            type=types.Type.ARRAY,
                            items=types.Schema(type=types.Type.INTEGER),
                            description="O'chiriladigan sahifa raqamlari (1-indeksdan).",
                        ),
                    },
                    required=["file_paths", "operation"],
                ),
            ),
        ]

    def execute(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        dispatch: Dict[str, Callable[..., Dict[str, Any]]] = {
            "search_normative_docs": self.search_normative_docs,
            "check_protection_zones": self.check_protection_zones,
            "convert_rtk_and_split_polygon": self.convert_rtk_and_split_polygon,
            "process_pdf_document": self.process_pdf_document,
        }
        handler = dispatch.get(name)
        if not handler:
            return {"error": f"Noma'lum vosita: {name}"}
        return handler(**(args or {}))


# =========================================================
# 3. GEMINI AGENT + 404 / 503 / TIMEOUT RETRY & FALLBACK
# =========================================================
SYSTEM_PROMPT = """
Siz O'zbekiston kadastr, yer munosabatlari va geodeziya/GIS yo'nalishidagi AI Kadastr Ekspertisiz.
Qoidalar:
1. Huquqiy yoki normativ savollarda avval `search_normative_docs` vositasini chaqiring.
2. Bazada aniq modda/band topilmasa, qonun moddasini o'ylab topmang — qaysi band topilmaganini ochiq ayting va qanday ma'lumot kerakligini ko'rsating.
3. Har bir huquqiy xulosa oxirida tayangan hujjat nomi va modda/bandini ko'rsating.
4. Muhofaza zonasi, PDF yoki RTK/poligon amallarida tegishli vositani chaqiring.
5. Javobni aniq, qisqa va tushunarli o'zbek tilida yozing.
"""


class CadastreAIAgent:
    def __init__(
        self,
        rag: NormativeRAG,
        api_key: Optional[str] = None,
        primary_model: str = "gemini-2.5-flash",
        fallback_model: str = "gemini-2.0-flash",
        max_retries: int = 3,
        max_tool_steps: int = 5,
    ):
        key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            raise ValueError("GEMINI_API_KEY yoki GOOGLE_API_KEY muhit o'zgaruvchisi topilmadi.")

        self.client = genai.Client(api_key=key)
        self.models = [primary_model] + ([fallback_model] if fallback_model and fallback_model != primary_model else [])
        self.max_retries = max_retries
        self.max_tool_steps = max_tool_steps
        self.tools = CadastreToolRegistry(rag)
        self.gemini_tools = [types.Tool(function_declarations=self.tools.to_gemini_declarations())]

    @staticmethod
    def _is_retryable_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        code = getattr(exc, "code", None)
        status_code = getattr(exc, "status_code", None)
        if code in (404, 429, 500, 502, 503, 504) or status_code in (404, 429, 500, 502, 503, 504):
            return True
        retry_tokens = ("404", "503", "429", "500", "502", "504", "not_found", "unavailable", "deadline", "timeout", "timed out")
        return any(tok in msg for tok in retry_tokens)

    def _call_model_with_retry(self, contents: List[types.Content]) -> types.GenerateContentResponse:
        last_err: Optional[Exception] = None

        for model_name in self.models:
            for attempt in range(1, self.max_retries + 1):
                try:
                    return self.client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_PROMPT,
                            tools=self.gemini_tools,
                            temperature=0.2,
                        ),
                    )
                except (APIError, TimeoutError, Exception) as exc:
                    last_err = exc
                    if not self._is_retryable_error(exc):
                        raise
                    sleep_sec = min(2 ** (attempt - 1), 6)
                    time.sleep(sleep_sec)

        raise RuntimeError(f"Model so'rovi muvaffaqiyatsiz tugadi (404/503/timeout): {last_err}")

    def run(
        self,
        user_message: str,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """
        history: [{"role": "user" | "assistant", "text": "..."}]
        """
        contents: List[types.Content] = []
        for item in (history or [])[-8:]:
            role = "user" if item.get("role") == "user" else "model"
            txt = (item.get("text") or "").strip()
            if txt:
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=txt)]))

        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_message)]))

        try:
            for _ in range(self.max_tool_steps):
                response = self._call_model_with_retry(contents)
                candidate = response.candidates[0] if response.candidates else None
                if not candidate or not candidate.content or not candidate.content.parts:
                    return "Model bo'sh javob qaytardi. Iltimos, so'rovni qayta yuboring."

                contents.append(candidate.content)

                function_calls = [
                    part.function_call
                    for part in candidate.content.parts
                    if getattr(part, "function_call", None) is not None
                ]

                if not function_calls:
                    return (response.text or "").strip() or "Javob shakllantirilmadi."

                tool_response_parts: List[types.Part] = []
                for fc in function_calls:
                    fc_args = dict(fc.args) if fc.args else {}
                    tool_result = self.tools.execute(fc.name, fc_args)
                    tool_response_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={"result": tool_result},
                        )
                    )

                contents.append(types.Content(role="user", parts=tool_response_parts))

            return "Vazifa qadamlari chegarasiga yetdi. Savolni aniqroq bo'lib yuboring."

        except Exception as exc:
            err_low = str(exc).lower()
            if "404" in err_low or "not_found" in err_low:
                return (
                    "⚠️ AI model manzili (404) vaqtincha topilmadi yoki model nomi eskirgan. "
                    "Admin sozlamalarda model nomini tekshiring; kadastr vositalari va baza odatdagidek ishlaydi."
                )
            if "503" in err_low or "unavailable" in err_low:
                return (
                    "⚠️ AI xizmati hozir yuqori yuklama sabab vaqtincha band (503). "
                    "10–15 soniyadan keyin qaytadan yuboring."
                )
            if "timeout" in err_low or "timed out" in err_low or "deadline" in err_low:
                return (
                    "⚠️ So'rov javob kutish vaqtida to'xtadi (timeout). "
                    "Kichikroq matn yoki aniqroq savol bilan qayta urinib ko'ring."
                )
            return f"⚠️ Xatolik yuz berdi: {exc}"
