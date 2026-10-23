import logging

from .artifacts import load_artifact
from .detector import MachineDetector
from .scoring import ScoreConfig

log = logging.getLogger("iot")


class ModelRegistry:
    def __init__(self, settings):
        self.settings = settings
        self._detectors = {}

    def load_all(self):
        folder = self.settings.artifact_dir
        if not folder.exists():
            log.warning("artifact folder %s does not exist, no machines loaded", folder)
            return
        for path in sorted(folder.glob("*.pt")):
            try:
                self.register(self._from_file(path))
            except Exception:
                log.exception("could not load %s, skipping it", path.name)
        log.info("loaded %d machine(s): %s", len(self._detectors), ", ".join(self._detectors) or "-")

    def _from_file(self, path):
        # torch is only needed here, the detector itself doesn't import it
        import torch
        from .model import LSTMAutoencoder, TorchScorer

        torch.set_num_threads(self.settings.torch_threads)
        art = load_artifact(path)
        cfg = art["config"]
        model = LSTMAutoencoder(cfg["seq_len"], cfg["n_features"], cfg["hidden"], layers=cfg.get("layers", 1),
                                bidirectional=cfg.get("bidirectional", False), latent=cfg.get("latent"))
        model.load_state_dict(art["state_dict"])
        tail = ScoreConfig.from_dict(art.get("score")).tail      # must match how the thresholds were calibrated
        return MachineDetector(art, TorchScorer(model, tail=tail), self.settings)

    def register(self, detector):
        self._detectors[detector.machine_id] = detector

    def get(self, machine_id):
        return self._detectors.get(machine_id)

    def list_info(self):
        return [d.info() for d in self._detectors.values()]

    def __len__(self):
        return len(self._detectors)
