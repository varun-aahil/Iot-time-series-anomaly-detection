import os
import tempfile
from pathlib import Path

from app.config import Settings, load_env_file


def test_env_file_is_read_and_real_env_wins():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / ".env"
        f.write_text("# comment\nTHRESHOLD_MODE=static\nADMIN_USERNAME=\"boss\"\nTOKEN_TTL_MINUTES=5\n\nbroken line\n")
        os.environ.pop("THRESHOLD_MODE", None)
        os.environ.pop("ADMIN_USERNAME", None)
        os.environ["TOKEN_TTL_MINUTES"] = "99"
        try:
            s = Settings.from_env(str(f))
            assert s.threshold_mode == "static" and s.admin_username == "boss"
            assert s.token_ttl_minutes == 99            # the environment beats the file
        finally:
            for k in ("THRESHOLD_MODE", "ADMIN_USERNAME", "TOKEN_TTL_MINUTES"):
                os.environ.pop(k, None)


def test_missing_env_file_is_fine():
    load_env_file("does-not-exist.env")
