import json
from pathlib import Path

from app.main import create_app
from app.settings import Settings

if __name__ == "__main__":
    # Always export the development schema, whatever the environment says.
    app = create_app(Settings(app_env="development", database_url=None))
    path = Path(__file__).resolve().parent.parent / "openapi.json"
    path.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n")
