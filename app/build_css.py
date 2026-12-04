"""Join the CSS modules into one file for production: python -m app.build_css

Then set CSS_BUNDLE=true in .env, and base.html links css/bundle.css only.
Run it again after any CSS change, or production keeps serving the old styles.
"""
from pathlib import Path

from app.templating import CSS_MODULES

CSS_DIR = Path(__file__).resolve().parent / "static" / "css"
BUNDLE = CSS_DIR / "bundle.css"


def build() -> str:
    return "\n".join(
        f"/* {module} */\n{(CSS_DIR / f'{module}.css').read_text(encoding='utf-8')}" for module in CSS_MODULES
    )


if __name__ == "__main__":
    BUNDLE.write_text(build(), encoding="utf-8")
    print(f"Wrote {BUNDLE.name}: {len(CSS_MODULES)} modules, {BUNDLE.stat().st_size // 1024} KB")
