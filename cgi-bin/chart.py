#!/usr/bin/env python3
"""Мультимедийный ресурс: диаграмма загрузки номерного фонда по дням.
CGI-сценарий формирует изображение (Content-Type: image/svg+xml), а не HTML."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, forms
from app.cgi_io import Response
from app.html import esc
from app.web import run

def handler(ctx):
    d1, d2, v = forms.report_period(ctx.req)
    v.done()
    rconn = db.connect("report")
    try:
        data = db.rows(rconn, "SELECT * FROM fn_report_daily(%s, %s)", (d1, d2))
    finally:
        rconn.close()

    w, h, pad_l, pad_b, pad_t = 820, 260, 40, 40, 16
    n = max(len(data), 1)
    step = (w - pad_l - 10) / n
    bar = max(step * 0.7, 1)
    plot_h = h - pad_b - pad_t
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
             f'font-family="sans-serif" font-size="11" role="img">',
             f'<title>Загрузка номерного фонда, % ({d1:%d.%m.%Y}–{d2:%d.%m.%Y})</title>']
    for pct in (0, 25, 50, 75, 100):
        y = pad_t + plot_h * (1 - pct / 100)
        parts.append(f'<line x1="{pad_l}" x2="{w - 5}" y1="{y:.1f}" y2="{y:.1f}" stroke="#ddd"/>'
                     f'<text x="{pad_l - 6}" y="{y + 4:.1f}" text-anchor="end" fill="#666">{pct}%</text>')
    label_every = max(1, n // 12)
    for i, r in enumerate(data):
        pct = float(r["occupancy_pct"] or 0)
        bh = plot_h * min(pct, 100) / 100
        x = pad_l + i * step + (step - bar) / 2
        y = pad_t + plot_h - bh
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar:.1f}" height="{bh:.1f}" fill="#3b7dd8">'
                     f'<title>{r["day"]:%d.%m.%Y}: {pct:.1f}% ({r["rooms_sold"]} ном.)</title></rect>')
        if i % label_every == 0:
            parts.append(f'<text x="{x + bar / 2:.1f}" y="{h - pad_b + 16}" text-anchor="middle" fill="#333">'
                         f'{esc(r["day"].strftime("%d.%m"))}</text>')
    parts.append("</svg>")
    return Response("".join(parts), content_type="image/svg+xml; charset=utf-8")


run(handler, roles=("manager", "sysadmin"))
