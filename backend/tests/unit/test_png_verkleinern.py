"""Generierte PNGs verlustfrei neu packen (0.77, `app/chat/image_store.png_verkleinern`)."""
import io

from PIL import Image

from app.chat.image_store import png_verkleinern


def _png_unkomprimiert(groesse=(120, 80), modus="RGB") -> bytes:
    """Ein PNG wie vom Anbieter: Kompressionsstufe 0, also etwa Rohgröße."""
    bild = Image.new(modus, groesse)
    bild.putdata([((x * 3) % 256, (y * 5) % 256, 120, 200)[: len(modus)] for y in range(groesse[1]) for x in range(groesse[0])])
    aus = io.BytesIO()
    bild.save(aus, "PNG", compress_level=0)
    return aus.getvalue()


def test_kleiner_und_pixelgleich():
    roh = _png_unkomprimiert()
    neu = png_verkleinern(roh)
    assert len(neu) < len(roh) / 2
    with Image.open(io.BytesIO(roh)) as a, Image.open(io.BytesIO(neu)) as b:
        assert b.format == "PNG" and a.size == b.size and a.mode == b.mode
        assert list(a.getdata()) == list(b.getdata())


def test_transparenz_bleibt():
    roh = _png_unkomprimiert(modus="RGBA")
    with Image.open(io.BytesIO(png_verkleinern(roh))) as b:
        assert b.mode == "RGBA"


def test_kein_png_oder_kaputt_bleibt_unveraendert():
    jpeg = io.BytesIO()
    Image.new("RGB", (10, 10)).save(jpeg, "JPEG")
    assert png_verkleinern(jpeg.getvalue()) == jpeg.getvalue()
    assert png_verkleinern(b"kein bild") == b"kein bild"


def test_schon_gut_gepackt_wird_nicht_groesser():
    gut = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(gut, "PNG", optimize=True)
    assert len(png_verkleinern(gut.getvalue())) <= len(gut.getvalue())
