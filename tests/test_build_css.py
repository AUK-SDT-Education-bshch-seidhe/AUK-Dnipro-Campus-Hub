from app.build_css import CSS_DIR, build
from app.templating import CSS_MODULES


def test_every_css_file_is_linked():
    # a new module that is not in CSS_MODULES would silently never load
    on_disk = {p.relative_to(CSS_DIR).with_suffix("").as_posix() for p in CSS_DIR.rglob("*.css")}
    on_disk.discard("bundle")
    assert on_disk == set(CSS_MODULES)


def test_bundle_keeps_module_order():
    bundle = build()
    positions = [bundle.index((CSS_DIR / f"{m}.css").read_text().strip()) for m in CSS_MODULES]
    assert positions == sorted(positions)
