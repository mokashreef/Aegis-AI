"""
Aegis AI - Smart Screen Vision Analysis Engine (Ask My Screen / Vision AI).
Combines in-process desktop capture, Win32 window station inspection,
local Ollama multimodal vision models (LLaVA, Moondream, Qwen-VL), and
intelligent fallback synthesis to understand, analyze, and explain whatever
is displayed on the Windows screen.
"""

import logging
from typing import Any, Dict, List, Optional
import httpx

from aegis_core.automation.screen_capture import ScreenCaptureEngine, _ensure_interactive_desktop
from aegis_core.automation.window_manager import WindowManager
from aegis_core.config import settings

logger = logging.getLogger("aegis.vision")

VISION_MODEL_CANDIDATES = [
    "moondream",
    "llava",
    "llama3.2-vision",
    "qwen2-vl",
    "bakllava",
    "minicpm-v",
]


class ScreenVisionAnalyzer:
    """Provides high-performance screen capture, context inspection, and VLM analysis."""

    def __init__(self):
        self.ollama_host = settings.ollama_host.rstrip("/")

    async def find_available_vision_model(self) -> Optional[str]:
        """Checks if local Ollama instance has a multimodal vision model installed."""
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=1.5) as client:
                res = await client.get(f"{self.ollama_host}/api/tags")
                if res.status_code == 200:
                    data = res.json()
                    models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
                    for m in models:
                        low = m.lower()
                        for cand in VISION_MODEL_CANDIDATES:
                            if cand in low or "vision" in low:
                                logger.info("Discovered local vision model: %s", m)
                                return m
        except Exception as exc:
            logger.debug("Ollama vision probe check notice: %s", exc)
        return None

    def inspect_desktop_context(self) -> Dict[str, Any]:
        """Inspects foreground and visible windows on the interactive desktop."""
        _ensure_interactive_desktop()
        fg = WindowManager.get_foreground_window()
        all_windows = WindowManager.list_windows()

        cleaned_windows = []
        for w in all_windows:
            title = w.get("title", "").strip()
            if title and not any(ign in title for ign in ["Program Manager", "Windows Input Experience"]):
                cleaned_windows.append(title)

        fg_title = fg.get("title", "") if fg else ""
        if not fg_title and cleaned_windows:
            fg_title = cleaned_windows[0]

        return {
            "foreground_window": fg_title or "Windows Desktop",
            "open_windows": cleaned_windows[:8],
            "open_windows_count": len(cleaned_windows),
        }

    async def analyze_screen(
        self,
        query: Optional[str] = None,
        target: str = "full",
        language: str = "auto",
    ) -> Dict[str, Any]:
        """
        Captures the screen and performs multimodal vision intelligence
        answering user queries or explaining the active workspace.
        """
        # 1. Capture screen in-process
        cap = ScreenCaptureEngine.capture(
            target=target,
            save_filename="screen_analysis.jpg",
            image_format="JPEG",
        )
        if not cap.get("success"):
            return {
                "success": False,
                "error": "Failed to capture desktop screen in-process.",
                "analysis": "عذراً، تعذر التقاط صورة الشاشة في الوقت الحالي.",
            }

        img_path = cap.get("path")
        img_b64 = cap.get("base64", "")
        width = cap.get("width", 1920)
        height = cap.get("height", 1080)
        latency_ms = cap.get("latency_ms", 0.0)

        # 1.5 Extract pixel-level text via native Windows OCR
        ocr_text = ""
        ocr_lines: List[str] = []
        try:
            from aegis_core.automation.screen_ocr import screen_ocr_engine

            ocr_res = await screen_ocr_engine.extract_text(image_or_path=img_path)
            if ocr_res.get("success"):
                ocr_text = ocr_res.get("text", "").strip()
                ocr_lines = ocr_res.get("lines", [])
        except Exception as ocr_err:
            logger.debug("Vision OCR extraction step notice: %s", ocr_err)

        # 2. Inspect active desktop windows and foreground task
        desktop_ctx = self.inspect_desktop_context()
        fg_window = desktop_ctx["foreground_window"]
        open_windows = desktop_ctx["open_windows"]

        # 3. Determine language
        user_query = query.strip() if query else ""
        is_arabic = (
            language == "ar"
            or any("\u0600" <= ch <= "\u06ff" for ch in user_query)
            or not user_query
        )

        default_prompt_ar = (
            "حلل ما يظهر على الشاشة بدقة، واشرح التطبيق النشط، محتوى النوافذ، وأبرز النصوص أو الأكواد المفتوحة."
        )
        default_prompt_en = (
            "Analyze what is on the screen in detail, identifying the active application, "
            "window contents, and key elements."
        )
        effective_query = user_query or (default_prompt_ar if is_arabic else default_prompt_en)

        # 4. Check for local Ollama Vision Model
        vision_model = await self.find_available_vision_model()
        analysis_text = ""
        model_used = ""

        if vision_model:
            # Query local VLM
            try:
                logger.info("Executing vision inference via local model: %s", vision_model)
                vlm_prompt = (
                    f"User Request: {effective_query}\n"
                    f"Active Desktop Context: Foreground Window: '{fg_window}'.\n"
                    f"Respond in {'Arabic' if is_arabic else 'English'}."
                )
                payload = {
                    "model": vision_model,
                    "messages": [
                        {
                            "role": "user",
                            "content": vlm_prompt,
                            "images": [img_b64],
                        }
                    ],
                    "stream": False,
                    "options": {"temperature": 0.3},
                }
                async with httpx.AsyncClient(trust_env=False, timeout=45.0) as client:
                    res = await client.post(f"{self.ollama_host}/api/chat", json=payload)
                    if res.status_code == 200:
                        data = res.json()
                        analysis_text = data.get("message", {}).get("content", "").strip()
                        model_used = f"Ollama Local ({vision_model})"
            except Exception as exc:
                logger.warning("Local vision model inference failed, falling back: %s", exc)

        # 5. Fallback: Intelligent Desktop Vision & Semantic Context Synthesizer
        if not analysis_text:
            logger.info("Synthesizing screen intelligence using desktop inspection + core LLM...")
            analysis_text = await self._synthesize_desktop_analysis(
                query=effective_query,
                fg_window=fg_window,
                open_windows=open_windows,
                width=width,
                height=height,
                is_arabic=is_arabic,
                ocr_text=ocr_text,
            )
            model_used = "Aegis Vision Synthesizer (Local + Win32 GDI + OCR)"

        return {
            "success": True,
            "query": effective_query,
            "analysis": analysis_text,
            "active_window": fg_window,
            "open_windows": open_windows,
            "resolution": f"{width}x{height}",
            "screenshot_path": img_path,
            "screenshot_url": "/api/vision/latest-screen",
            "latency_ms": latency_ms,
            "vision_model_used": model_used,
            "has_local_vision_model": vision_model is not None,
            "ocr_text_preview": (ocr_text[:200] + "...") if len(ocr_text) > 200 else ocr_text,
            "ocr_line_count": len(ocr_lines),
        }

    async def _synthesize_desktop_analysis(
        self,
        query: str,
        fg_window: str,
        open_windows: List[str],
        width: int,
        height: int,
        is_arabic: bool,
        ocr_text: str = "",
    ) -> str:
        """
        Synthesizes a rich, structured screen analysis answering any user question
        using live desktop context, active window inspection, and the core AI runtime.
        """
        windows_bullet = "\n".join(f"- {w}" for w in open_windows[:6]) if open_windows else "- سطح المكتب (Desktop)"

        if not ocr_text.strip():
            if is_arabic:
                return (
                    f"النافذة النشطة: {fg_window}.\n"
                    "ما قدرت اقرأ محتوى الشاشة بوضوح (لا يوجد نص مقروء)، "
                    "فما رح خمّن شو فيها."
                )
            return (
                f"Active window: {fg_window}.\n"
                "I could not read the screen content clearly (no OCR text), "
                "so I will not guess what is on it."
            )

        # Attempt to synthesize an intelligent, grounded answer using the AI Runtime Router
        llm_answer = ""
        try:
            from aegis_core.ai_runtime.router import AIRuntimeRouter, LLMMessage
            router = AIRuntimeRouter()
            sys_prompt = (
                "أنت Aegis، مساعد سطح مكتب. أجب باختصار (3-5 أسطر) اعتماداً فقط على النافذة النشطة "
                "والنص المقروء فعلياً أدناه. لا تخترع محتوى غير موجود في النص المقروء. "
                "إذا كان النص المقروء فارغاً أو مشوّهاً قل صراحة: ما قدرت اقرأ محتوى الشاشة بوضوح. "
                "أجب بلغة المستخدم، بتنسيق عادي بلا عناوين ولا رموز Markdown."
            )
            ocr_section = (
                f"- النصوص والأكواد المقروءة بدقة من الشاشة (Windows Native OCR):\n"
                f"```text\n{ocr_text[:3000]}\n```\n"
                if ocr_text
                else ""
            )
            user_prompt = (
                f"بيانات الشاشة الملتقطة مباشرة:\n"
                f"- النافذة/التطبيق النشط حالياً: {fg_window}\n"
                f"- النوافذ والتطبيقات الأخرى الظاهرة: {', '.join(open_windows[:6])}\n"
                f"- دقة العرض: {width}x{height} بكسل\n"
                f"{ocr_section}\n"
                f"سؤال واستفسار المستخدم بالتحديد حول الشاشة:\n{query}"
            )
            chunks = []
            msgs = [
                LLMMessage(role="system", content=sys_prompt),
                LLMMessage(role="user", content=user_prompt),
            ]
            async for chunk in router.stream_chat(messages=msgs, temperature=0.3):
                if chunk.delta:
                    chunks.append(chunk.delta)
            llm_answer = "".join(chunks).strip()
        except Exception as exc:
            logger.debug("Core LLM screen query synthesis notice: %s", exc)

        if llm_answer and len(llm_answer) > 20:
            if is_arabic:
                return (
                    f"تحليل الشاشة\n\n"
                    f"النافذة النشطة: {fg_window}\n"
                    f"دقة العرض: {width}x{height}\n\n"
                    f""
                    f"{llm_answer}\n"
                )
            else:
                return (
                    f"Screen analysis\n\n"
                    f"Active window: {fg_window}\n"
                    f"Resolution: {width}x{height}\n\n"
                    f""
                    f"{llm_answer}\n"
                )

        # Fallback structured context inspection
        if is_arabic:
            response = (
                f"تحليل الشاشة\n\n"
                f"- **التطبيق / النافذة النشطة حالياً:** `{fg_window}`\n"
                f"- **دقة العرض والشاشة:** `{width}x{height} بكسل`\n"
                f"- **استفسارك:** `{query}`\n\n"
                f"#### 🪟 التطبيقات والنوافذ البارزة على سطح المكتب:\n"
                f"{windows_bullet}\n\n"
                f"#### 🔍 تفاصيل التحليل:\n"
                f"بناءً على فحص الشاشة الحالية والنافذة المفتوحة (`{fg_window}`)، "
                f"تم فحص الإطار بنجاح والتحقق من التطبيق قيد العمل."
            )
        else:
            response = (
                f"Screen analysis\n\n"
                f"- **Active Foreground Window:** `{fg_window}`\n"
                f"- **Screen Resolution:** `{width}x{height} px`\n"
                f"- **Query:** `{query}`\n\n"
                f"#### 🪟 Visible Desktop Windows:\n"
                f"{windows_bullet}\n\n"
                f"#### 🔍 Context Summary:\n"
                f"Based on live in-process desktop inspection, your active focus is on `{fg_window}`."
            )
        return response


screen_vision_analyzer = ScreenVisionAnalyzer()
