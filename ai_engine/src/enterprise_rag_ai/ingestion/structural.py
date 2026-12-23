"""Structural analysis of ingested documents."""

from __future__ import annotations

import re
from typing import Any

from .models import Document, StructuredContent


def analyze_document(document: Document) -> dict[str, Any]:
    text = document.text or ""
    words = re.findall(r"\b[\w'-]+\b", text, re.UNICODE)
    lines = text.splitlines()
    return {
        "character_count": len(text),
        "word_count": len(words),
        "line_count": len(lines),
        "paragraph_count": len([line for line in lines if line.strip()]),
        "table_count": len(document.tables),
        "image_count": len(document.images),
        "audio_count": len(document.audio),
        "video_count": len(document.videos),
        "structured_count": len(document.structured),
        "headings": [line.strip("# ").strip() for line in lines if re.match(r"^#{1,6}\s+\S", line)],
    }


class StructuralAnalyzer:
    def analyze(self, document: Document) -> dict[str, Any]:
        return analyze_document(document)

    def process(self, document: Document) -> Document:
        analysis = analyze_document(document)
        document.structured.append(StructuredContent(data=analysis, section="analysis"))
        document.content.append(document.structured[-1])
        document.metadata.extra["structural_analysis"] = analysis
        return document


def analyze_structure(document: Document) -> Document:
    return StructuralAnalyzer().process(document)


class StructuralAnalysisProcessor(StructuralAnalyzer):
    def process_document(self, document: Document) -> Document:
        return super().process(document)
