"""Generate the SYNTHETIC demo documents in /samples.

All vendors, people and numbers are invented. Run:
    .venv/bin/python scripts/make_samples.py
"""
from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent.parent / "samples"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def font(size: int, bold: bool = False, mono: bool = False):
    name = "DejaVuSansMono" if mono else "DejaVuSans"
    name += "-Bold" if bold else ""
    try:
        return ImageFont.truetype(str(FONT_DIR / f"{name}.ttf"), size)
    except OSError:
        return ImageFont.load_default(size=size)


def receipt(lines: list[tuple[str, str]], width=520, title="", blur=0.0, angle=0.0) -> Image.Image:
    """lines: (left, right) pairs; '---' draws a separator."""
    h = 160 + 38 * len(lines)
    paper = Image.new("RGB", (width, h), (252, 250, 244))
    d = ImageDraw.Draw(paper)
    d.text((width // 2, 50), title, font=font(26, bold=True, mono=True), fill=(30, 30, 30), anchor="mm")
    y = 100
    for left, right in lines:
        if left == "---":
            d.line((30, y + 10, width - 30, y + 10), fill=(120, 120, 120), width=1)
        else:
            bold = left.startswith("!")
            left = left.lstrip("!")
            f = font(20, bold=bold, mono=True)
            d.text((30, y), left, font=f, fill=(35, 35, 35))
            if right:
                d.text((width - 30, y), right, font=f, fill=(35, 35, 35), anchor="ra")
        y += 38
    # photo of the receipt on a table
    bg = Image.new("RGB", (width + 160, h + 160), (92, 78, 66))
    noise = Image.effect_noise(bg.size, 18).convert("RGB")
    bg = Image.blend(bg, noise, 0.12)
    rot = paper.rotate(angle, expand=True, fillcolor=(92, 78, 66))
    bg.paste(rot, ((bg.width - rot.width) // 2, (bg.height - rot.height) // 2))
    if blur:
        bg = bg.filter(ImageFilter.GaussianBlur(blur))
    return bg


def ticket_pdf(path: Path, rows: list[tuple[str, str]], header: str) -> None:
    page = Image.new("RGB", (1240, 1754), "white")  # A4 @150dpi
    d = ImageDraw.Draw(page)
    d.rectangle((0, 0, 1240, 170), fill=(18, 64, 120))
    d.text((80, 85), "CentralRail", font=font(54, bold=True), fill="white", anchor="lm")
    d.text((1160, 85), "E-TICKET", font=font(34, bold=True), fill=(190, 215, 255), anchor="rm")
    d.text((80, 240), header, font=font(40, bold=True), fill=(20, 20, 20))
    y = 340
    for k, v in rows:
        d.text((80, y), k, font=font(26), fill=(110, 110, 110))
        d.text((480, y), v, font=font(28, bold=True), fill=(20, 20, 20))
        y += 70
    d.rectangle((80, y + 40, 400, y + 360), outline=(20, 20, 20), width=4)
    rnd = random.Random(header)
    for i in range(16):
        for j in range(16):
            if rnd.random() > 0.5:
                d.rectangle((90 + i * 19, y + 50 + j * 19, 107 + i * 19, y + 67 + j * 19), fill="black")
    d.text((80, 1680), "SYNTHETIC DOCUMENT — generated for a hackathon demo, not a real ticket.",
           font=font(20), fill=(150, 150, 150))
    page.save(path, "PDF", resolution=150)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    ticket_pdf(OUT / "01_train_bratislava_vienna.pdf", [
        ("Passenger", "Lucia Nováková"), ("Train", "REX 2511"), ("From", "Bratislava hl.st."),
        ("Departure", "17.11.2026  07:10"), ("To", "Wien Hbf"), ("Arrival", "17.11.2026  08:16"),
        ("Class", "2"), ("Price paid", "15,90 EUR"), ("Order no.", "CR-88412-SK"),
    ], "Bratislava → Wien")

    receipt([
        ("Mariahilfer Str. 81", ""), ("1060 Wien, AT", ""), ("UID ATU00000000", ""), ("---", ""),
        ("17.11.2026  12:41", "Tisch 7"), ("2x Mittagsmenü", "19,80"), ("2x Mineralwasser", "4,80"), ("---", ""),
        ("!SUMME EUR", "24,60"), ("davon 10% MwSt", "2,24"), ("Karte VISA ****4821", ""), ("Danke!", ""),
    ], title="CAFÉ DONAUBLICK", angle=-2.5).save(OUT / "02_lunch_vienna.png")

    receipt([
        ("DanubeBus s.r.o.", ""), ("Wien Erdberg → Brno ÚAN", ""), ("---", ""),
        ("Abfahrt 17.11.2026", "15:30"), ("Ankunft 17.11.2026", "17:15"), ("Sitz", "14C"),
        ("Passagier", "L. Nováková"), ("---", ""), ("!Preis EUR", "13,99"), ("Buchung", "DB-55102"),
    ], title="BUS TICKET", angle=1.5).save(OUT / "03_bus_vienna_brno.png")

    (OUT / "04_hotel_brno_booking.eml").write_text(
        """From: reservations@hotel-moravia-garden.example
To: lucia.novakova@company.example
Subject: Potvrzení rezervace / Booking confirmation #HMG-20931
Date: Tue, 10 Nov 2026 09:14:02 +0100
Content-Type: text/plain; charset=utf-8

Dobrý den, paní Nováková,

děkujeme za Vaši rezervaci. / Thank you for your reservation.

Hotel Moravia Garden, Údolní 12, 602 00 Brno, Czech Republic
Booking no.: HMG-20931
Check-in:  17.11.2026 (from 14:00)
Check-out: 18.11.2026 (until 11:00)
Room: Single standard, 1 night
Rate: 2 480 CZK incl. VAT — breakfast included (snídaně v ceně)
Payment: paid at check-out by company card ****1190

Invoice will be sent to: Example Tech s.r.o., Bratislava, IČO 00000000

S pozdravem / Kind regards
Hotel Moravia Garden — SYNTHETIC DEMO DOCUMENT
""", encoding="utf-8")

    receipt([
        ("MHD Brno - jízdenka", ""), ("Automat č. 0417, Hlavní nádraží", ""), ("---", ""),
        ("Platnost od 18.11.2026", "08:02"), ("Platnost do 19.11.2026", "08:02"),
        ("Tarif", "24 hodin, zóny 100+101"), ("---", ""), ("!CELKEM CZK", "99,00"), ("Platba kartou", ""),
    ], title="JÍZDENKA 24 h", blur=3.2, angle=4).save(OUT / "05_city_transport_brno_blurry.jpg", quality=70)

    (OUT / "06_note_taxi_brno.txt").write_text(
        """Poznámka (Lucia, 18.11.2026)

Ráno taxi z hotela Moravia Garden do kancelárie klienta (Brno, Technologická 4).
Zaplatené v hotovosti 320 CZK. Bloček som stratila.

Note: taxi hotel -> client office, paid cash 320 CZK, receipt lost.
""", encoding="utf-8")

    ticket_pdf(OUT / "07_train_brno_bratislava.pdf", [
        ("Passenger", "Lucia Nováková"), ("Train", "EC 277"), ("From", "Brno hl.n."),
        ("Departure", "18.11.2026  18:22"), ("To", "Bratislava hl.st."), ("Arrival", "18.11.2026  19:51"),
        ("Class", "2"), ("Price paid", "289,00 CZK"), ("Order no.", "CR-88977-CZ"),
    ], "Brno → Bratislava")
    print("Samples written to", OUT)


if __name__ == "__main__":
    main()
