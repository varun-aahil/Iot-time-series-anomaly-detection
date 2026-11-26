from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    role: str


class UserInfo(BaseModel):
    username: str
    role: str


class SensorContribution(BaseModel):
    sensor_index: int
    sensor_name: str
    error: float
    baseline_error: float
    ratio: float      # error divided by that sensor's normal error, used for ranking
    share: float      # fraction of the window's total error


class PredictRequest(BaseModel):
    machine_id: str
    model_type: Literal["lstm_autoencoder", "omnianomaly"] = "lstm_autoencoder"
    readings: list[list[float]] = Field(min_length=1)
    timestamps: Optional[list[datetime]] = None
    reset: bool = False
    persist: bool = True
    top_k: int = Field(5, ge=1, le=20)


class RowResult(BaseModel):
    index: int
    timestamp: datetime
    status: Literal["warming_up", "normal", "anomaly"]
    raw_error: Optional[float] = None
    score: Optional[float] = None
    threshold_dynamic: Optional[float] = None
    threshold_static: float
    is_anomaly: bool
    root_causes: Optional[list[SensorContribution]] = None


class PredictResponse(BaseModel):
    machine_id: str
    model_type: Literal["lstm_autoencoder", "omnianomaly"]
    n_rows: int
    n_scored: int
    n_warmup: int
    n_anomalies: int
    latency_ms: float
    results: list[RowResult]


class HistoryRow(BaseModel):
    id: int
    model_type: Literal["lstm_autoencoder", "omnianomaly"] = "lstm_autoencoder"
    timestamp: datetime
    values: Optional[list[float]] = None
    raw_error: Optional[float] = None
    score: Optional[float] = None
    threshold_dynamic: Optional[float] = None
    threshold_static: Optional[float] = None
    is_anomaly: bool
    root_causes: Optional[list[SensorContribution]] = None


class IncidentSensor(BaseModel):
    sensor_index: int
    sensor_name: str
    mean_ratio: float
    flagged_rows: int


class Incident(BaseModel):
    id: int
    start: datetime
    end: datetime
    duration_seconds: float
    n_points: int
    peak_score: Optional[float] = None
    peak_time: datetime
    top_sensors: list[IncidentSensor]


class HistoryResponse(BaseModel):
    machine_id: str
    model_type: Literal["lstm_autoencoder", "omnianomaly"]
    count: int
    last_id: Optional[int] = None
    readings: list[HistoryRow]
    incidents: list[Incident]


class MachineInfo(BaseModel):
    machine_id: str
    model_type: Literal["lstm_autoencoder", "omnianomaly"]
    available_models: list[dict]
    n_features: int
    seq_len: int
    feature_names: list[str]
    threshold_static: float
    threshold_mode: str
    ema_alpha: float
    k: float
    dyn_window: int
    rows_seen: int
    score_config: Optional[dict] = None
    warmup_remaining: int = 0
    stream_ready: bool = False


class StreamSourceResponse(BaseModel):
    machine_id: str
    offset: int
    next_offset: int
    total_rows: int
    has_more: bool
    readings: list[list[float]]
