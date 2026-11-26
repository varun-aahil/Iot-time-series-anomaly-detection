import logging
import time

from .artifacts import load_artifact
from .detector import MachineDetector
from .scoring import ScoreConfig

log = logging.getLogger("iot")


class ModelRegistry:
    def __init__(self, settings):
        self.settings = settings
        self._detectors = {}
        self.load_failures = []

    def load_all(self):
        self.load_failures = []
        folder = self.settings.artifact_dir
        if not folder.exists():
            log.warning("artifact folder %s does not exist, no machines loaded", folder)
            return
        paths = sorted(folder.glob("*.pt")) + sorted((folder / "omnianomaly").glob("*.pt"))
        for path in paths:
            try:
                self.register(self._from_file(path))
            except Exception:
                self.load_failures.append(path.name)
                log.exception("could not load %s, skipping it", path.name)
        machine_ids = sorted({machine_id for machine_id, _ in self._detectors})
        log.info("loaded %d machine(s): %s", len(machine_ids), ", ".join(machine_ids) or "-")

    def _from_file(self, path):
        # torch is only needed here, the detector itself doesn't import it
        import torch
        torch.set_num_threads(self.settings.torch_threads)
        art = load_artifact(path)
        cfg = art["config"]
        model_type = art.get("model_type", "omnianomaly" if path.parent.name == "omnianomaly" else "lstm_autoencoder")
        if model_type == "omnianomaly":
            from .omnianomaly import OmniAnomaly, OmniScorer

            model = OmniAnomaly(
                cfg["seq_len"], cfg["n_features"], cfg["hidden"],
                latent_dim=cfg.get("latent_dim", 8), flow_steps=cfg.get("flow_steps", 4),
                dropout=cfg.get("dropout", 0.1),
            )
            scorer_type = OmniScorer
        elif model_type == "lstm_autoencoder":
            from .model import LSTMAutoencoder, TorchScorer

            model = LSTMAutoencoder(cfg["seq_len"], cfg["n_features"], cfg["hidden"], layers=cfg.get("layers", 1),
                                    bidirectional=cfg.get("bidirectional", False), latent=cfg.get("latent"))
            scorer_type = TorchScorer
        else:
            raise ValueError(f"unsupported model type: {model_type}")
        model.load_state_dict(art["state_dict"])
        tail = ScoreConfig.from_dict(art.get("score")).tail      # must match how the thresholds were calibrated
        art["model_type"] = model_type
        return MachineDetector(art, scorer_type(model, tail=tail), self.settings)

    def register(self, detector):
        self._detectors[(detector.machine_id, detector.model_type)] = detector

    def get(self, machine_id, model_type="lstm_autoencoder"):
        return self._detectors.get((machine_id, model_type))

    def list_info(self, preferred_model_type="lstm_autoencoder"):
        machine_ids = sorted({machine_id for machine_id, _ in self._detectors})
        out = []
        for machine_id in machine_ids:
            detector = self.get(machine_id, preferred_model_type) or self.get(machine_id) or next(
                value for (key, _), value in self._detectors.items() if key == machine_id
            )
            info = detector.info()
            loaded = {model_type for key, model_type in self._detectors if key == machine_id}
            info["available_models"] = [
                {
                    "model_type": model_type,
                    "label": label,
                    "available": model_type in loaded,
                    "reason": None if model_type in loaded else "Train and export this model for the machine first.",
                }
                for model_type, label in (
                    ("lstm_autoencoder", "LSTM Autoencoder"),
                    ("omnianomaly", "OmniAnomaly"),
                )
            ]
            out.append(info)
        return out

    def restore_context(self, db):
        """Restore each stream's rolling window from persisted readings after a restart."""
        restored = 0
        for (machine_id, model_type), detector in self._detectors.items():
            limit = max(detector.seq_len - 1, detector.dyn_window)
            if not limit:
                continue
            rows = db.fetch_readings(machine_id, limit=limit, model_type=model_type)
            if not rows:
                continue
            detector.process([row["values"] for row in rows], reset=True)
            latest_ts = float(rows[-1]["ts"])
            if abs(time.time() - latest_ts) <= max(2 * self.settings.sample_interval_seconds, 60.0):
                detector.last_ts = latest_ts
            else:
                detector.last_ts = None
            detector.rows_seen = db.count_readings(machine_id, model_type=model_type)
            restored += 1
        log.info("restored stream context for %d model(s)", restored)

    def __len__(self):
        return len({machine_id for machine_id, _ in self._detectors})
