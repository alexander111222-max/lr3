"""Генерация векторных иллюстраций номеров и баннера сайта (www/static/img)."""
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "www" / "static" / "img"
CATS = {  # slug: (стена, пол, покрывало, акцент, ширина кровати)
    "standard": ("#e9e2d6", "#b89b77", "#5b7da8", "#d9a441", 1.0),
    "superior": ("#dfe7ea", "#9c8466", "#2f6e73", "#e0b057", 1.15),
    "junior": ("#ece3ef", "#8d6e57", "#7a4f7d", "#c99a3d", 1.25),
    "suite": ("#efe8dc", "#6e5341", "#7c2f3a", "#d4af37", 1.35),
}


def window(x, y, w, h, river=True):
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#bcd9ef" stroke="#fff" stroke-width="8"/>'
    s += f'<rect x="{x}" y="{y + h * .62}" width="{w}" height="{h * .38}" fill="#7fa8c9"/>' if river else ""
    s += (f'<path d="M{x} {y + h * .62} l{w * .15} -{h * .2} l{w * .12} {h * .1} l{w * .2} -{h * .25} l{w * .25} '
          f'{h * .2} l{w * .28} -{h * .08} v{h * .23} z" fill="#d9cfbf"/>')
    s += f'<line x1="{x + w / 2}" y1="{y}" x2="{x + w / 2}" y2="{y + h}" stroke="#fff" stroke-width="5"/>'
    return s


def bedroom(wall, floor, cover, accent, k):
    bw = 300 * k
    bx = 400 - bw / 2
    return (f'<rect width="800" height="500" fill="{wall}"/>'
            f'<rect y="360" width="800" height="140" fill="{floor}"/>'
            + window(560, 70, 170, 200) +
            f'<rect x="{bx - 10}" y="190" width="{bw + 20}" height="120" rx="12" fill="{accent}" opacity=".85"/>'
            f'<rect x="{bx}" y="280" width="{bw}" height="90" rx="10" fill="#fff"/>'
            f'<rect x="{bx}" y="305" width="{bw}" height="75" rx="10" fill="{cover}"/>'
            f'<rect x="{bx + 20}" y="262" width="{bw * .38}" height="34" rx="14" fill="#fbfbfb"/>'
            f'<rect x="{bx + bw * .58}" y="262" width="{bw * .38}" height="34" rx="14" fill="#fbfbfb"/>'
            f'<rect x="{bx - 80}" y="300" width="60" height="70" rx="6" fill="{floor}" stroke="#00000022"/>'
            f'<circle cx="{bx - 50}" cy="250" r="26" fill="#fff6d8"/><rect x="{bx - 53}" y="270" width="6" height="30" fill="#555"/>'
            f'<rect x="80" y="110" width="150" height="100" fill="#fff" stroke="{accent}" stroke-width="6"/>'
            f'<path d="M95 195 l40 -50 l30 30 l25 -20 l25 40 z" fill="{cover}" opacity=".6"/>')


def lounge(wall, floor, cover, accent, k):
    return (f'<rect width="800" height="500" fill="{wall}"/>'
            f'<rect y="370" width="800" height="130" fill="{floor}"/>'
            + window(70, 60, 220, 230) +
            f'<rect x="380" y="250" width="{280 * k}" height="110" rx="20" fill="{cover}"/>'
            f'<rect x="380" y="220" width="{280 * k}" height="60" rx="20" fill="{cover}" opacity=".8"/>'
            f'<rect x="400" y="330" width="{240 * k}" height="20" fill="#00000018"/>'
            f'<ellipse cx="{430 + 120 * k}" cy="420" rx="110" ry="18" fill="{accent}" opacity=".7"/>'
            f'<rect x="{410 + 120 * k}" y="380" width="40" height="40" fill="{accent}"/>'
            f'<rect x="680" y="160" width="8" height="200" fill="#444"/><path d="M650 160 h68 l-12 -45 h-44 z" fill="#fff3c9"/>'
            f'<rect x="420" y="90" width="200" height="110" fill="#fff" stroke="{accent}" stroke-width="6"/>'
            f'<circle cx="520" cy="145" r="30" fill="{accent}" opacity=".5"/>')


def main():
    (OUT / "rooms").mkdir(parents=True, exist_ok=True)
    for slug, (wall, floor, cover, accent, k) in CATS.items():
        for n, fn in ((1, bedroom), (2, lounge)):
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" role="img">'
                   f'<title>{slug}</title>{fn(wall, floor, cover, accent, k)}</svg>')
            (OUT / "rooms" / f"{slug}-{n}.svg").write_text(svg, encoding="utf-8")
    hero = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 700" preserveAspectRatio="xMidYMid slice">'
            '<defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#22385a"/>'
            '<stop offset=".6" stop-color="#d98f6a"/><stop offset="1" stop-color="#f2c68c"/></linearGradient></defs>'
            '<rect width="1600" height="700" fill="url(#s)"/><circle cx="1180" cy="430" r="90" fill="#ffd99a" opacity=".9"/>'
            '<path d="M0 470 h120 v-120 h60 v-60 h40 v60 h80 v-90 l40 -40 l40 40 v90 h90 v-150 h30 v-40 h30 v40 h30 v150 '
            'h120 v-80 h160 v80 h90 v-200 l50 -70 l50 70 v200 h140 v-110 h120 v110 h200 v-60 h90 v240 H0z" fill="#16243b"/>'
            '<g fill="#ffd27a" opacity=".85">' + "".join(
                f'<rect x="{x}" y="{y}" width="10" height="14"/>' for x in range(150, 1550, 47) for y in (400, 430)
                if (x * y) % 3) + '</g>'
            '<rect y="540" width="1600" height="160" fill="#2b4a6e"/>'
            '<g stroke="#f2c68c" stroke-width="3" opacity=".5">' + "".join(
                f'<line x1="{x}" y1="{y}" x2="{x + 60}" y2="{y}"/>' for x in range(40, 1600, 140) for y in (575, 615, 655)) +
            '</g></svg>')
    (OUT / "hero.svg").write_text(hero, encoding="utf-8")
    print("ok")


if __name__ == "__main__":
    main()
