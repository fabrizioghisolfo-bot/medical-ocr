"""Rilevamento della griglia di una tabella in un'immagine e mappatura delle parole."""

from __future__ import annotations

import bisect
from dataclasses import dataclass

import cv2
import numpy as np

from ..models import WordToken
from .table_extractor import TableRow, _clean, _word_height, group_words_into_lines


@dataclass(frozen=True)
class TableGrid:
    xs: tuple[float, ...]  # linee verticali, ordinate, estremi inclusi
    ys: tuple[float, ...]  # linee orizzontali, ordinate, estremi inclusi

    @property
    def cols(self) -> int:
        return len(self.xs) - 1

    @property
    def rows(self) -> int:
        return len(self.ys) - 1


def _cluster_centers(indices: np.ndarray, max_gap: int = 8) -> list[float]:
    if indices.size == 0:
        return []
    groups: list[list[int]] = [[int(indices[0])]]
    for value in indices[1:]:
        if int(value) - groups[-1][-1] <= max_gap:
            groups[-1].append(int(value))
        else:
            groups.append([int(value)])
    return [sum(group) / len(group) for group in groups]


def detect_table_grid(gray: np.ndarray) -> TableGrid | None:
    """Individua una griglia completa (righe e colonne) con morfologia OpenCV."""

    if gray is None or gray.size == 0:
        return None
    if gray.ndim == 3:
        gray = cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape[:2]
    if height < 300 or width < 300:
        return None

    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    binary = cv2.adaptiveThreshold(
        blurred,
        255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY_INV,
        35,
        15,
    )
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(50, width // 25), 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(50, height // 30)))
    h_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel, iterations=1)
    v_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, v_kernel, iterations=1)
    h_lines = cv2.dilate(h_lines, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1)))
    v_lines = cv2.dilate(v_lines, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 5)))

    h_projection = (h_lines > 0).sum(axis=1)
    v_projection = (v_lines > 0).sum(axis=0)
    y_indices = np.where(h_projection >= max(60, int(width * 0.18)))[0]
    x_indices = np.where(v_projection >= max(45, int(height * 0.035)))[0]
    ys = _cluster_centers(y_indices)
    xs = _cluster_centers(x_indices)
    if len(xs) < 2 or len(ys) < 2:
        return None

    # Eventuali linee isolate lontane dalla griglia principale vengono scartate
    # cercando il blocco di linee con il maggior numero di intersezioni.
    xs, ys = _largest_grid_block(xs, ys, h_lines, v_lines)
    if len(xs) < 2 or len(ys) < 2:
        return None
    if len(xs) - 1 > 12 or len(ys) - 1 > 80:
        return None

    xs = _merge_close(xs, min_gap=max(12.0, width * 0.006))
    ys = _merge_close(ys, min_gap=max(10.0, height * 0.003))
    if len(xs) < 2 or len(ys) < 2:
        return None
    table_width = xs[-1] - xs[0]
    table_height = ys[-1] - ys[0]
    if table_width < width * 0.25 or table_height < max(50.0, height * 0.035):
        return None
    if table_height > height * 0.9:
        return None
    row_gaps = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
    col_gaps = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
    if min(row_gaps) < 12 or max(row_gaps) > height * 0.35:
        return None
    if min(col_gaps) < 30:
        return None
    return TableGrid(xs=tuple(xs), ys=tuple(ys))


def _merge_close(values: list[float], min_gap: float) -> list[float]:
    merged: list[float] = []
    for value in values:
        if merged and value - merged[-1] < min_gap:
            merged[-1] = (merged[-1] + value) / 2.0
        else:
            merged.append(value)
    return merged


def _largest_grid_block(
    xs: list[float],
    ys: list[float],
    h_lines: np.ndarray,
    v_lines: np.ndarray,
) -> tuple[list[float], list[float]]:
    """Limita la griglia alle linee che si intersecano realmente tra loro.

    Evita che un separatore di pagina o una riga di intestazione molto larga
    vengano scambiati per il bordo di una tabella.
    """

    if len(xs) < 2 or len(ys) < 2:
        return [], []
    h, w = h_lines.shape[:2]

    def crossing(x: float, y: float) -> bool:
        xi, yi = int(round(x)), int(round(y))
        if not (0 <= xi < w and 0 <= yi < h):
            return False
        patch_h = h_lines[max(0, yi - 5) : min(h, yi + 6), max(0, xi - 5) : min(w, xi + 6)]
        patch_v = v_lines[max(0, yi - 5) : min(h, yi + 6), max(0, xi - 5) : min(w, xi + 6)]
        return bool(patch_h.any() and patch_v.any())

    x_score = [sum(1 for y in ys if crossing(x, y)) for x in xs]
    y_score = [sum(1 for x in xs if crossing(x, y)) for y in ys]
    good_x = [x for x, score in zip(xs, x_score) if score >= 2]
    good_y = [y for y, score in zip(ys, y_score) if score >= 2]
    if len(good_x) < 2 or len(good_y) < 2:
        # Griglia con linee parziali: si conserva la coppia di estremi con più
        # intersezioni, se esiste.
        return [], []
    return good_x, good_y


def rows_from_grid(grid: TableGrid, words: list[WordToken]) -> list[TableRow]:
    """Assegna ogni parola OCR alla cella della griglia che contiene il suo centro."""

    col_count = grid.cols
    row_count = grid.rows
    if col_count < 1 or row_count < 1:
        return []
    buckets: list[list[list[WordToken]]] = [[[] for _ in range(col_count)] for _ in range(row_count)]
    for word in words:
        if not word.text.strip():
            continue
        col = bisect.bisect_right(grid.xs, word.cx) - 1
        row = bisect.bisect_right(grid.ys, word.cy) - 1
        if 0 <= col < col_count and 0 <= row < row_count:
            buckets[row][col].append(word)

    rows: list[TableRow] = []
    for row_buckets in buckets:
        cells: list[str] = []
        row_words: list[WordToken] = []
        for bucket in row_buckets:
            row_words.extend(bucket)
            if not bucket:
                cells.append("")
                continue
            lines = group_words_into_lines(bucket)
            cells.append(_clean(" ".join(line.text for line in lines)))
        if not any(cells):
            continue
        confs = [w.conf for w in row_words if w.conf is not None]
        confidence = sum(confs) / len(confs) if confs else None
        rows.append(
            TableRow(cells=cells, confidenza=confidence, raw_text=" | ".join(cells))
        )
    return rows

