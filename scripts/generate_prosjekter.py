#!/usr/bin/env python3
"""Bygger arbeidslista på forsiden fra mappene i prosjekter/.

Hver stein har sin egen mappe, for eksempel prosjekter/2026_Bue/, med bildene
og en info.json. Skriptet oppdaterer tre steder ut fra mappene:

  1. <section class="project">-linjene i index.html (bildestrømmen)
  2. lista over bilder i JSON-LD-blokken i index.html (for Google)
  3. bildelista i sitemap.xml

Alt annet i filene står urørt. Filene skrives bare hvis noe faktisk er endret.

Felt i info.json:
  tittel          navnet på steinen, for eksempel "Bue"
  kategori        materialet, for eksempel "Rød granitt"
  år              årstall
  rekkefølge      plass i bildestrømmen (1, 2, 3 ...). Uten tall havner steinen sist.
  bilder_first    bildet som vises. Er det ikke WebP, lages en WebP-versjon ved siden av.
  alt             alt-tekst (valgfri). Standard: "Gravstein <tittel> i <kategori>. WH FORM"
  beskrivelse     beskrivelse for Google (valgfri). Standard: "Gravstein «<tittel>» i <kategori>"
  skjult          true skjuler steinen fra siden uten å slette mappen
"""
import json
import os
import re
import sys
from urllib.parse import quote

from PIL import Image, ImageOps

PROSJEKTER = "prosjekter"
SITE = "https://wh-form.com/"
IMAGE_EXTS = (".webp", ".jpg", ".jpeg", ".png")


def attr(value):
    return (str(value).replace("&", "&amp;").replace('"', "&quot;")
            .replace("<", "&lt;").replace(">", "&gt;"))


def in_text(material):
    """«Rød granitt» blir «rød granitt» midt i en setning. Navn som «Azul Ciel» og «Hermelin» står som de er."""
    words = material.split()
    if len(words) > 1 and words[-1].islower():
        return material[:1].lower() + material[1:]
    return material


def ensure_webp(folder, name):
    """Returnerer navnet på WebP-bildet, og lager det hvis det mangler."""
    stem, ext = os.path.splitext(name)
    if ext.lower() == ".webp":
        return name
    webp = stem + ".webp"
    target = os.path.join(folder, webp)
    if not os.path.exists(target):
        with Image.open(os.path.join(folder, name)) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((2400, 2400))
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGB")
            im.save(target, "WEBP", quality=85)
        print(f"Laget {target}")
    return webp


def load_items():
    items = []
    if not os.path.isdir(PROSJEKTER):
        return items
    for folder_name in sorted(os.listdir(PROSJEKTER)):
        folder = os.path.join(PROSJEKTER, folder_name)
        info_path = os.path.join(folder, "info.json")
        if not os.path.isdir(folder) or not os.path.exists(info_path):
            continue
        try:
            with open(info_path, encoding="utf-8") as f:
                info = json.load(f)
        except json.JSONDecodeError as e:
            print(f"Hopper over {folder_name}: info.json er ugyldig ({e})")
            continue
        if info.get("skjult"):
            continue
        images = sorted(n for n in os.listdir(folder) if n.lower().endswith(IMAGE_EXTS))
        if not images:
            print(f"Hopper over {folder_name}: ingen bilder")
            continue
        first = info.get("bilder_first")
        if first not in images:
            first = images[0]
        webp = ensure_webp(folder, first)
        with Image.open(os.path.join(folder, webp)) as im:
            width, height = im.size
        order = info.get("rekkefølge")
        items.append({
            "order": order if isinstance(order, (int, float)) else float("inf"),
            "folder": folder_name,
            "info": info,
            "src": f"{PROSJEKTER}/{quote(folder_name)}/{quote(webp)}",
            "width": width,
            "height": height,
        })
    items.sort(key=lambda x: (x["order"], x["folder"]))
    return items


def section_lines(items):
    lines = []
    for i, it in enumerate(items):
        info = it["info"]
        title = info.get("tittel") or it["folder"]
        material = info.get("kategori", "")
        alt = info.get("alt") or f"Gravstein {title} i {in_text(material)}. WH FORM"
        loading = 'fetchpriority="high"' if i == 0 else 'loading="lazy"'
        lines.append(
            f'    <section class="project" data-index="{i + 1:02d}" data-title="{attr(title)}" '
            f'data-material="{attr(material)}" data-year="{attr(info.get("år", ""))}">'
            f'<img src="{it["src"]}" alt="{attr(alt)}" width="{it["width"]}" height="{it["height"]}" '
            f'{loading} decoding="async"></section>'
        )
    return lines


def update_index(items):
    with open("index.html", encoding="utf-8") as f:
        html = f.read()
    original = html

    # 1. Bildestrømmen
    stream = re.compile(r'(<main class="stream">\n)(.*?)(\n  </main>)', re.S)
    if not stream.search(html):
        sys.exit('Fant ikke <main class="stream"> i index.html')
    html = stream.sub(lambda m: m.group(1) + "\n".join(section_lines(items)) + m.group(3), html, count=1)

    # 2. JSON-LD
    ld_re = re.compile(r'(<script type="application/ld\+json">\n)(.*?)(\n</script>)', re.S)
    m = ld_re.search(html)
    if m:
        data = json.loads(m.group(2))
        for node in data.get("@graph", []):
            if node.get("@type") == "CollectionPage":
                parts = []
                for it in items:
                    info = it["info"]
                    title = info.get("tittel") or it["folder"]
                    material = info.get("kategori", "")
                    parts.append({
                        "@type": "ImageObject",
                        "contentUrl": SITE + it["src"],
                        "name": f"Gravstein {title}",
                        "description": info.get("beskrivelse") or f"Gravstein «{title}» i {in_text(material)}",
                    })
                node["hasPart"] = parts
        dumped = json.dumps(data, ensure_ascii=False, indent=1)
        html = html[:m.start(2)] + dumped + html[m.end(2):]

    if html != original:
        with open("index.html", "w", encoding="utf-8") as f:
            f.write(html)
        print("Oppdaterte index.html")


def update_sitemap(items):
    if not os.path.exists("sitemap.xml"):
        return
    with open("sitemap.xml", encoding="utf-8") as f:
        xml = f.read()
    block = re.compile(r'((?:    <image:image><image:loc>[^<]*</image:loc></image:image>\n)+)')
    new = "".join(f"    <image:image><image:loc>{SITE}{it['src']}</image:loc></image:image>\n" for it in items)
    if block.search(xml):
        updated = block.sub(lambda m: new, xml, count=1)
        if updated != xml:
            with open("sitemap.xml", "w", encoding="utf-8") as f:
                f.write(updated)
            print("Oppdaterte sitemap.xml")


def main():
    items = load_items()
    if not items:
        sys.exit("Fant ingen steiner i prosjekter/. Lar index.html være som den er.")
    update_index(items)
    update_sitemap(items)


if __name__ == "__main__":
    main()
